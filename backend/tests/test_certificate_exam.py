from datetime import timedelta

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from assignments.models import Assignment, AssignmentAccess
from certificates.models import Certificate
from courses.models import Batch, BatchMembership, Course, CourseEnrollment

SHEET = ('Type,Question,Option A,Option B,Option C,Option D,Answer,Marks,Explanation\n'
         'mcq,What is 2 + 2?,3,4,5,6,B,1,2 + 2 = 4\n'
         'Multi select,Which are even?,1,2,3,4,"B, D",2,\n'
         'Fill in the blank,The capital of India is ____.,,,,,New Delhi|Delhi,1,\n'
         ',Pick the keyword that defines a function,class,def,,,def,1,\n')


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CertificateExamTests(TestCase):
    def setUp(self):
        cache.clear()
        self.trainer = User.objects.create_user('trainer@test.com', role='trainer', name='Trainer')
        self.student = User.objects.create_user('ada@test.com', name='Ada')
        self.other = User.objects.create_user('grace@test.com', name='Grace')
        self.course = Course.objects.create(trainer=self.trainer, title='Python')
        self.batch = Batch.objects.create(course=self.course, trainer=self.trainer, title='Morning')
        for student in (self.student, self.other):
            BatchMembership.objects.create(batch=self.batch, student=student)
            CourseEnrollment.objects.create(course=self.course, student=student)
        self.api = APIClient()

    def sheet(self, content=SHEET, name='questions.csv'):
        self.api.force_authenticate(self.trainer)
        return self.api.post('/api/assignments/question-sheet/', {'file': SimpleUploadedFile(name, content.encode())},
                             format='multipart')

    def test_sheet_becomes_questions(self):
        response = self.sheet()
        self.assertEqual(response.status_code, 200, response.data)
        questions = response.data['questions']
        self.assertEqual([q['type'] for q in questions], ['mcq', 'multiple_select', 'fill_blank', 'mcq'])
        self.assertEqual(questions[0]['correct_answer'], ['4'])
        self.assertEqual(questions[1]['correct_answer'], ['2', '4'])
        self.assertEqual(questions[2]['correct_answer'], ['New Delhi', 'Delhi'])
        self.assertEqual(questions[3]['correct_answer'], ['def'])  # Option text works as the answer too.
        self.assertEqual(questions[1]['marks'], '2')

    def test_sheet_errors_list_every_bad_row(self):
        response = self.sheet('Question,Option A,Option B,Answer\nQ1,yes,no,C\nQ2,only,,A\nQ3,a,b,A\n')
        self.assertEqual(response.status_code, 400)
        errors = response.data['errors']
        self.assertEqual(len(errors), 2)
        self.assertTrue(errors[0].startswith('Row 2'))
        self.assertTrue(errors[1].startswith('Row 3'))
        self.assertEqual(self.sheet('Question,Answer\nQ,A\n').status_code, 400)  # MCQ without options.
        self.assertEqual(self.sheet('Question,Correct\nQ,A\n').status_code, 400)  # Unknown column.

    def create_exam(self, questions, **extra):
        body = {'title': 'Final exam', 'course': self.course.pk, 'batch': self.batch.pk, 'certificate_exam': True,
                'passing_percentage': 60, 'deadline': (timezone.now() + timedelta(days=1)).isoformat(),
                'questions': questions, **extra}
        return self.api.post('/api/assignments/', body, format='json')

    def test_passing_a_certificate_exam_issues_the_certificate_at_once(self):
        questions = self.sheet().data['questions']
        created = self.create_exam(questions)
        self.assertEqual(created.status_code, 201, created.data)
        exam = Assignment.objects.get(pk=created.data['id'])
        self.assertEqual(exam.total_marks, 5)
        self.assertEqual(self.api.post(f'/api/assignments/{exam.pk}/publish/').status_code, 200)
        ids = {q.title: str(q.pk) for q in exam.questions.all()}

        # Ada scores 4/5 = 80%: passes, sees the score and gets the certificate without any release.
        self.api.force_authenticate(self.student)
        sid = self.api.post(f'/api/assignments/{exam.pk}/start/').data['id']
        answers = {ids['Question 1']: '4', ids['Question 2']: ['2', '4'], ids['Question 3']: 'new delhi',
                   ids['Question 4']: 'class'}
        submitted = self.api.post(f'/api/submissions/{sid}/submit/', {'answers': answers}, format='json')
        self.assertEqual(submitted.status_code, 200, submitted.data)
        self.assertEqual(float(submitted.data['percentage']), 80.0)
        self.assertTrue(submitted.data['certificate_exam'])
        self.assertTrue(all('explanation' not in r and 'score' not in r for r in submitted.data['responses']))
        certificate = Certificate.objects.get(student=self.student, course=self.course)
        self.assertEqual((certificate.issue_type, certificate.exam_id), ('exam', exam.pk))
        self.assertEqual(self.api.get(f'/api/assignments/{exam.pk}/').data['student_status'], 'evaluated')
        # The certificates page shows it as issued.
        eligibility = self.api.get('/api/certificates/eligibility/').data
        self.assertTrue(eligibility[0]['certificate'])

        # Grace scores 1/5: fails, no certificate; other students can still take the exam.
        self.api.force_authenticate(self.other)
        sid = self.api.post(f'/api/assignments/{exam.pk}/start/').data['id']
        failed = self.api.post(f'/api/submissions/{sid}/submit/', {'answers': {ids['Question 1']: '4'}}, format='json')
        self.assertEqual(float(failed.data['percentage']), 20.0)
        self.assertFalse(Certificate.objects.filter(student=self.other).exists())

    def test_certificate_exam_only_allows_automatically_marked_questions(self):
        self.api.force_authenticate(self.trainer)
        written = {'type': 'descriptive', 'title': 'Explain', 'prompt': 'Explain loops', 'marks': '5', 'rubric': 'Clear'}
        response = self.create_exam([written])
        self.assertEqual(response.status_code, 400)
        self.assertIn('certificate exam', str(response.data).lower())
        self.assertEqual(self.create_exam([written], certificate_exam=False).status_code, 201)

    def test_up_to_100_auto_marked_questions_but_10_otherwise(self):
        rows = ''.join(f'Question {n},yes,no,A\n' for n in range(1, 61))
        questions = self.sheet('Question,Option A,Option B,Answer\n' + rows).data['questions']
        self.assertEqual(len(questions), 60)
        self.assertEqual(self.create_exam(questions).status_code, 201)
        written = {'type': 'descriptive', 'title': 'Explain', 'prompt': 'Explain loops', 'marks': '5', 'rubric': 'Clear'}
        response = self.create_exam(questions[:10] + [written], certificate_exam=False)
        self.assertEqual(response.status_code, 400)

    def test_ordinary_assignment_keeps_scores_hidden_until_release(self):
        questions = self.sheet().data['questions']
        exam = self.create_exam(questions, certificate_exam=False).data
        self.api.post(f'/api/assignments/{exam["id"]}/publish/')
        self.api.force_authenticate(self.student)
        sid = self.api.post(f'/api/assignments/{exam["id"]}/start/').data['id']
        first = Assignment.objects.get(pk=exam['id']).questions.first()
        submitted = self.api.post(f'/api/submissions/{sid}/submit/', {'answers': {str(first.pk): '4'}}, format='json')
        self.assertIsNone(submitted.data['percentage'])
        self.assertFalse(Certificate.objects.exists())
        self.assertFalse(AssignmentAccess.objects.filter(student=self.trainer).exists())
