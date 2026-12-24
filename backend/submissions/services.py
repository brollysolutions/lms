import unicodedata
from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied
from assignments.models import AssignmentAccess
from core.api import Conflict
from core.models import audit
from .models import Submission, QuestionResponse


def require_access(user, assignment):
    if user.role != 'student' or not AssignmentAccess.objects.filter(assignment=assignment, student=user, is_active=True).exists() or not assignment.trainer.is_active:
        raise PermissionDenied('You do not have access to this assignment.')


def require_open(assignment):
    now = timezone.now()
    if assignment.status != 'published' or assignment.results_released:
        raise ValidationError('This assignment is not accepting attempts.')
    if assignment.starts_at and assignment.starts_at > now:
        raise ValidationError('This assignment has not started yet.')
    if assignment.deadline and assignment.deadline <= now:
        raise ValidationError('The assignment deadline has passed.')


@transaction.atomic
def start_attempt(user, assignment):
    require_access(user, assignment)
    require_open(assignment)
    # Serialize attempt creation per access record on PostgreSQL; SQLite serializes writes.
    access = AssignmentAccess.objects.select_for_update().get(student=user, assignment=assignment)
    AssignmentAccess.objects.filter(pk=access.pk).update(updated_at=timezone.now())
    attempts = Submission.objects.filter(student=user, assignment=assignment)
    current = attempts.filter(status__in=['in_progress', 'grading']).first()
    if current:
        return current
    number = attempts.count() + 1
    if number > assignment.attempts_allowed:
        raise ValidationError('You have used all available attempts.')
    expires = timezone.now() + timedelta(minutes=assignment.duration_minutes)
    if assignment.deadline:
        expires = min(expires, assignment.deadline)
    submission = Submission.objects.create(student=user, assignment=assignment, attempt=number, expires_at=expires)
    QuestionResponse.objects.bulk_create([QuestionResponse(submission=submission, question=q) for q in assignment.questions.all()])
    audit(user, 'attempt.started', submission)
    return submission


def validate_answers(answers, submission):
    if not isinstance(answers, dict) or len(answers) > 50:
        raise ValidationError('Answers must map question IDs to answers.')
    valid_ids = {str(x) for x in submission.assignment.questions.values_list('id', flat=True)}
    if not set(answers).issubset(valid_ids):
        raise ValidationError('An answer references a different assignment.')
    questions = {str(q.pk): q for q in submission.assignment.questions.all()}
    for key, value in answers.items():
        question = questions[key]
        if question.type == 'multiple_select' and value != '' and not isinstance(value, list):
            raise ValidationError('Multiple-select answers must be lists.')
        if question.type != 'multiple_select' and not isinstance(value, str):
            raise ValidationError('This question requires a text answer.')
        if question.type == 'mcq' and value and value not in question.options:
            raise ValidationError('Choose a valid option.')
        if question.type == 'multiple_select' and isinstance(value, list):
            if any(not isinstance(v, str) for v in value) or not set(value).issubset(set(question.options)) or len(value) != len(set(value)):
                raise ValidationError('Choose distinct valid options.')
        if isinstance(value, str) and len(value) <= 50000:
            continue
        if isinstance(value, list) and len(value) <= 20 and all(isinstance(v, str) and len(v) <= 2000 for v in value):
            continue
        raise ValidationError('Answers must be text (50,000 characters maximum) or selected options.')
    return answers


@transaction.atomic
def save_answers(user, submission, answers):
    require_access(user, submission.assignment)
    if submission.student_id != user.pk:
        raise PermissionDenied('This attempt belongs to another student.')
    require_open(submission.assignment)
    locked = Submission.objects.select_for_update().get(pk=submission.pk)
    if locked.status != 'in_progress' or locked.expires_at <= timezone.now():
        raise ValidationError('This attempt is no longer editable. Submit your saved answers.')
    # A conditional write also guards SQLite against concurrent finalization.
    if not Submission.objects.filter(pk=locked.pk, status='in_progress').update(updated_at=timezone.now()):
        raise Conflict('This attempt is being submitted.')
    for qid, answer in validate_answers(answers, locked).items():
        response = QuestionResponse.objects.get(submission=locked, question_id=qid)
        if response.answer != answer:
            # A successful check applies only to the exact code that was checked.
            response.answer = answer
            response.status = 'pending'
            response.score = Decimal('0')
            response.execution = {}
            response.feedback = ''
            response.ai_suggestion = {}
            response.save(update_fields=['answer', 'status', 'score', 'execution', 'feedback', 'ai_suggestion'])
    update_totals(locked)
    locked.save(update_fields=['score', 'percentage'])


def normalized(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value)).casefold().split())


def evaluate_response(response):
    q, answer = response.question, response.answer
    response.score = Decimal('0')
    response.status = 'evaluated'
    if answer in ['', [], None]:
        response.feedback = 'No answer submitted.'
    elif q.type == 'mcq':
        response.score = q.marks if answer == q.correct_answer[0] else Decimal('0')
    elif q.type == 'multiple_select':
        chosen = set(answer) if isinstance(answer, list) else set()
        correct = set(q.correct_answer)
        if chosen == correct:
            response.score = q.marks
        elif q.marking_policy == 'partial':
            response.score = q.marks * Decimal(max(0, len(chosen & correct) - len(chosen - correct))) / Decimal(len(correct))
    elif q.type == 'fill_blank':
        response.score = q.marks if normalized(answer) in {normalized(v) for v in q.correct_answer} else Decimal('0')
    elif q.type == 'output_prediction':
        matched = any(answer.rstrip() == expected.rstrip() for expected in q.correct_answer)
        response.score = q.marks if matched else Decimal('0')
        response.execution = {'passed': int(matched), 'total': 1, 'samples': [{
            'accepted': matched, 'status': 'Accepted' if matched else 'Wrong Answer',
            'expected_output': q.correct_answer[0], 'stdout': answer, 'stderr': ''}]}
    elif q.type in ['coding', 'debugging']:
        if not isinstance(answer, str):
            raise ValidationError('Code must be text.')
        from code_execution.service import evaluate_code
        response.execution = evaluate_code(answer, q)
        response.score = q.marks * Decimal(response.execution['passed_weight']) / Decimal(response.execution['weight'])
    else:
        response.status = 'pending_review'
        response.feedback = 'Awaiting trainer review.'
    response.score = Decimal(str(response.score)).quantize(Decimal('0.01'))
    return response


def update_totals(submission):
    # Do not use a possibly prefetched relation from the read-only API queryset.
    responses = list(QuestionResponse.objects.filter(submission_id=submission.pk))
    submission.score = sum((r.score for r in responses), Decimal('0'))
    submission.percentage = (submission.score * 100 / submission.assignment.total_marks).quantize(Decimal('0.01')) if submission.assignment.total_marks else Decimal('0')
    return responses


def recalculate(submission):
    responses = update_totals(submission)
    submission.status = 'submitted' if any(r.status == 'pending_review' for r in responses) else 'evaluated'
    submission.save(update_fields=['score', 'percentage', 'status', 'updated_at'])


def finish_evaluation(user, submission):
    submission.submitted_at = timezone.now()
    submission.duration_seconds = max(0, int((min(submission.submitted_at, submission.expires_at) - submission.started_at).total_seconds()))
    submission.save(update_fields=['submitted_at', 'duration_seconds'])
    recalculate(submission)
    audit(user, 'attempt.submitted', submission)
    issue_exam_certificate(submission)


def issue_exam_certificate(submission):
    """Issue the course certificate when a certificate exam is passed. Never blocks the submission."""
    assignment = submission.assignment
    if not assignment.certificate_exam or submission.status != 'evaluated' or             submission.percentage < assignment.passing_percentage:
        return None
    from certificates.models import Certificate
    from certificates.views import issue
    if Certificate.objects.filter(student=submission.student, course=assignment.course, revoked_at=None).exists():
        return None
    try:
        return issue(submission.student, assignment.course, submission.student, 'exam', submission)
    except ValidationError:
        return None  # Another request issued it at the same moment.


def check_question(user, submission, question_id=None, answers=None):
    require_access(user, submission.assignment)
    if submission.student_id != user.pk:
        raise PermissionDenied('This attempt belongs to another student.')
    questions = submission.assignment.questions.all()
    if question_id is None:
        if questions.count() != 1:
            raise ValidationError('Select the question to check.')
        question_id = questions.first().pk
    question = get_object_or_404(questions, pk=question_id)
    if question.type not in ['coding', 'debugging']:
        raise ValidationError('Output checks are available for Python questions.')

    with transaction.atomic():
        locked = Submission.objects.select_for_update().get(pk=submission.pk)
        if locked.status in ['submitted', 'evaluated']:
            response = locked.responses.select_related('question').get(question=question)
            return locked, response  # Retry after a successful final check.
        if locked.status != 'in_progress':
            raise Conflict('This attempt is already being processed.')
        require_open(submission.assignment)
        if locked.expires_at <= timezone.now():
            raise ValidationError('Your time has ended. Submit your saved answers.')
        if answers is not None:
            save_answers(user, locked, answers)
        if not Submission.objects.filter(pk=locked.pk, status='in_progress').update(status='grading', updated_at=timezone.now()):
            raise Conflict('This attempt is already being processed.')

    try:
        response = QuestionResponse.objects.select_related('question').prefetch_related('question__test_cases').get(submission=locked, question=question)
        if not response.question_completed:
            response = evaluate_response(response)
        with transaction.atomic():
            response.save(update_fields=['score', 'status', 'feedback', 'execution'])
            responses = list(locked.responses.select_related('question'))
            if responses and all(r.question_completed for r in responses):
                finish_evaluation(user, locked)
            else:
                locked.status = 'in_progress'
                update_totals(locked)
                locked.save(update_fields=['status', 'score', 'percentage', 'updated_at'])
    except Exception:
        Submission.objects.filter(pk=locked.pk, status='grading').update(status='in_progress')
        raise
    return locked, response


def finalize(user, submission, answers=None):
    require_access(user, submission.assignment)
    if submission.student_id != user.pk:
        raise PermissionDenied('This attempt belongs to another student.')
    if submission.status in ['submitted', 'evaluated']:
        return submission  # Retry-safe; no second execution or duplicate attempt.
    if answers is not None:
        save_answers(user, submission, answers)
    if not Submission.objects.filter(pk=submission.pk, student=user, status='in_progress').update(status='grading', updated_at=timezone.now()):
        raise Conflict('This attempt is already being processed.')
    try:
        responses = [r if r.question_completed else evaluate_response(r)
                     for r in submission.responses.select_related('question').prefetch_related('question__test_cases')]
        with transaction.atomic():
            QuestionResponse.objects.bulk_update(responses, ['score', 'status', 'feedback', 'execution'])
            finish_evaluation(user, submission)
    except Exception:
        Submission.objects.filter(pk=submission.pk, status='grading').update(status='in_progress')
        raise
    return submission
