"""Bulk add students to a branch, and download the branch's students, column by column.

Upload columns: Name, Email (required); Phone, Admission Number, Course, Batch, Joined On, Mode, Language,
Password (optional). Batch is looked up among the branch's batches; Course alone enrols without a batch.
"""
from django.db import IntegrityError, transaction
from rest_framework import serializers

from accounts.models import User
from accounts.serializers import InviteSerializer, phone_field
from core.access import visible_courses
from core.models import audit
from core.spreadsheets import parse_date, read_table
from .models import BatchMembership, CourseEnrollment

REQUIRED = ['name', 'email']
OPTIONAL = ['phone', 'admission_number', 'course', 'batch', 'joined_on', 'mode', 'language', 'password']
TEMPLATE_HEADERS = ['Name', 'Email', 'Phone', 'Admission Number', 'Course', 'Batch', 'Joined On', 'Mode', 'Language']
EXPORT_HEADERS = ['Admission Number', 'Name', 'Email', 'Phone', 'Course', 'Batch', 'Joined On', 'Fee', 'Paid', 'Pending',
                  'Status']


def _lookup(items):
    table = {}
    for item in items:
        table[str(item.pk)] = item
        table.setdefault(item.title.strip().lower(), item)
    return table


def import_branch_students(upload, branch, actor):
    rows = read_table(upload, REQUIRED, OPTIONAL, max_rows=2000)
    batches = _lookup(branch.batches.filter(is_active=True).select_related('course'))
    courses = _lookup(visible_courses(actor).filter(is_active=True))
    emails = {row['email'].strip().lower() for _, row in rows}
    existing = {user.email: user for user in User.objects.filter(email__in=emails)}
    numbers = {row.get('admission_number', '').strip() for _, row in rows} - {''}
    taken = dict(User.objects.filter(admission_number__in=numbers).values_list('admission_number', 'email'))

    errors, prepared, seen = [], [], {}
    for number, row in rows:
        try:
            email = row['email'].strip().lower()
            if email in seen:
                raise serializers.ValidationError(f'{email} is repeated (first on row {seen[email]}).')
            seen[email] = number
            user = existing.get(email)
            if user and user.role != 'student':
                raise serializers.ValidationError(f'{email} belongs to a staff account.')
            if user and actor.role != 'admin' and user.branch_id not in (None, branch.pk):
                raise serializers.ValidationError(f'{email} belongs to another branch. Ask the admin to move the student.')
            profile = None
            if user is None:
                fields = {key: row.get(key, '') for key in ('name', 'phone', 'mode', 'language', 'password')}
                data = InviteSerializer(data={'email': email, **{k: v for k, v in fields.items() if v}})
                if not data.is_valid():
                    raise serializers.ValidationError('; '.join(f'{k}: {" ".join(map(str, v))}' for k, v in data.errors.items()))
                profile = data.validated_data
            phone = row.get('phone', '').strip()
            if phone and user is not None:
                phone = phone_field().run_validation(phone)
            batch = course = None
            if row.get('batch'):
                batch = batches.get(row['batch'].strip().lower())
                if batch is None:
                    raise serializers.ValidationError(f'Batch "{row["batch"]}" is not an active batch of {branch.name}.')
                course = batch.course
            if row.get('course'):
                named = courses.get(row['course'].strip().lower())
                if named is None:
                    raise serializers.ValidationError(f'Course "{row["course"]}" was not found among your courses.')
                if course and named.pk != course.pk:
                    raise serializers.ValidationError(f'Batch {batch.title} belongs to {course.title}, not {named.title}.')
                course = named
            joined = parse_date(row['joined_on']) if row.get('joined_on') else None
            if joined and not batch:
                raise serializers.ValidationError('Joined On needs a Batch.')
            admission = row.get('admission_number', '').strip()[:40]
            if admission and taken.get(admission, email) != email:
                raise serializers.ValidationError(f'Admission Number {admission} already belongs to another student.')
            if admission:
                taken[admission] = email
            prepared.append({'email': email, 'profile': profile, 'phone': phone, 'admission': admission,
                             'batch': batch, 'course': course, 'joined': joined})
        except serializers.ValidationError as error:
            detail = error.detail
            while isinstance(detail, (list, dict)):
                detail = next(iter(detail.values())) if isinstance(detail, dict) else detail[0]
            errors.append(f'Row {number}: {detail}')
    if errors:
        raise serializers.ValidationError({'errors': errors[:50], 'count': len(errors)})

    summary = {'rows': len(prepared), 'created': 0, 'updated': 0, 'enrolled': 0, 'branch': branch.name}
    try:
        with transaction.atomic():
            for item in prepared:
                student = existing.get(item['email'])
                if student is None:
                    student = User.objects.create_user(**item['profile'], role='student', branch=branch,
                                                       admission_number=item['admission'])
                    summary['created'] += 1
                    audit(actor, 'student.imported', student, source='branch_upload', branch=branch.pk)
                else:
                    changed = []
                    if student.branch_id != branch.pk:
                        student.branch, changed = branch, changed + ['branch']
                    if item['phone'] and not student.phone:
                        student.phone, changed = item['phone'], changed + ['phone']
                    if item['admission'] and student.admission_number != item['admission']:
                        student.admission_number, changed = item['admission'], changed + ['admission_number']
                    if changed:
                        student.save(update_fields=changed)
                        summary['updated'] += 1
                if item['course']:
                    CourseEnrollment.objects.update_or_create(course=item['course'], student=student, defaults={'is_active': True})
                if item['batch']:
                    _, created = BatchMembership.objects.update_or_create(
                        batch=item['batch'], student=student,
                        defaults={'is_active': True, **({'joined_on': item['joined']} if item['joined'] else {})})
                    summary['enrolled'] += created
            audit(actor, 'branch.students_uploaded', branch, rows=len(prepared), created=summary['created'])
    except IntegrityError as error:
        raise serializers.ValidationError('An account or admission number changed during the upload. Try again.') from error
    return summary


def branch_student_rows(branch):
    """One row per student and branch batch (students without a batch get one row), with fees."""
    from finance.services import student_ledger
    batches = list(branch.batches.select_related('course', 'trainer', 'branch'))
    ledger, _, _ = student_ledger(batches)
    joined = {(m.batch_id, m.student_id): m.joined_on
              for m in BatchMembership.objects.filter(batch__in=batches, is_active=True)}
    rows, listed = [], set()
    for row in ledger:
        listed.add(row['student'])
        rows.append([row['admission_number'], row['name'], row['email'], row['phone'], row['course_title'],
                     row['batch_title'], joined.get((row['batch'], row['student'])), row['fee'], row['paid'],
                     row['pending'], row['status'].replace('_', ' ').title()])
    others = (User.objects.filter(role='student', is_active=True, branch=branch).exclude(pk__in=listed)
              .prefetch_related('courseenrollment_set__course').order_by('name'))
    for student in others:
        titles = ', '.join(e.course.title for e in student.courseenrollment_set.all() if e.is_active)
        rows.append([student.admission_number, student.name, student.email, student.phone, titles, '', None,
                     None, None, None, 'No batch'])
    return EXPORT_HEADERS, rows
