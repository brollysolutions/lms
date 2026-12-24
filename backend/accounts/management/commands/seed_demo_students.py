"""Create (or remove) clearly marked dummy students for demos and testing.

Every dummy student has an email like demo.student001@example.com (example.com is reserved and never
receives mail) and an admission number like DEMO-S001, so they are easy to spot and to remove.

    python manage.py seed_demo_students                      # 100 students, no login
    python manage.py seed_demo_students --count 50 --batch 3 # also enrol them in batch 3 and its course
    python manage.py seed_demo_students --password           # prompts for a shared password so they can sign in
    python manage.py seed_demo_students --remove             # delete them again

Running it again does not create duplicates. No scores, payments or other results are made up.
"""
import random
from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models.deletion import ProtectedError

from accounts.models import User

EMAIL = 'demo.student{:03d}@example.com'
EMAIL_REGEX = r'^demo\.student[0-9]{3}@example\.com$'
ADMISSION = 'DEMO-S{:03d}'
FIRST = ['Aarav', 'Vivaan', 'Aditya', 'Vihaan', 'Arjun', 'Sai', 'Reyansh', 'Krishna', 'Ishaan', 'Rohan',
         'Ananya', 'Diya', 'Saanvi', 'Aadhya', 'Kavya', 'Meera', 'Lakshmi', 'Priya', 'Sneha', 'Divya',
         'Rahul', 'Kiran', 'Manoj', 'Suresh', 'Ravi', 'Harsha', 'Teja', 'Nikhil', 'Varun', 'Pooja']
LAST = ['Reddy', 'Rao', 'Naidu', 'Sharma', 'Varma', 'Kumar', 'Chowdary', 'Gupta', 'Iyer', 'Nair',
        'Patel', 'Singh', 'Das', 'Menon', 'Pillai', 'Shetty', 'Goud', 'Yadav', 'Joshi', 'Mehta']


class Command(BaseCommand):
    help = 'Create or remove clearly marked dummy students (demo.studentNNN@example.com).'

    def add_arguments(self, parser):
        parser.add_argument('--count', type=int, default=100, help='How many dummy students (1-999). Default 100.')
        parser.add_argument('--batch', type=int, help='Also enrol them in this batch ID and its course.')
        parser.add_argument('--branch', type=int, help='Put them at this branch ID.')
        parser.add_argument('--password', action='store_true', help='Prompt for one password so they can sign in.')
        parser.add_argument('--remove', action='store_true', help='Delete the dummy students instead.')

    def handle(self, *args, count, batch, branch, password, remove, **options):
        if remove:
            return self.remove()
        if not 1 <= count <= 999:
            raise CommandError('Use --count between 1 and 999.')
        from courses.models import Batch, BatchMembership, Branch, CourseEnrollment
        batch_obj = branch_obj = None
        if batch is not None:
            batch_obj = Batch.objects.filter(pk=batch, is_active=True).select_related('course').first()
            if batch_obj is None:
                raise CommandError(f'No active batch with ID {batch}.')
        if branch is not None:
            branch_obj = Branch.objects.filter(pk=branch, is_active=True).first()
            if branch_obj is None:
                raise CommandError(f'No active branch with ID {branch}.')
        branch_obj = branch_obj or (batch_obj.branch if batch_obj else None)
        secret = None
        if password:
            secret = getpass('Password for the dummy students: ')
            if secret != getpass('Confirm password: '):
                raise CommandError('Passwords do not match.')
            try:
                validate_password(secret)
            except ValidationError as error:
                raise CommandError(' '.join(error.messages))

        rng = random.Random(2026)  # Same names every run, so re-running does not rename anyone.
        created = existing = 0
        with transaction.atomic():
            for number in range(1, count + 1):
                email, admission = EMAIL.format(number), ADMISSION.format(number)
                student = User.objects.filter(email=email).first()
                name = f'{rng.choice(FIRST)} {rng.choice(LAST)}'
                mode, language = rng.choice(['online', 'classroom']), rng.choice(['en', 'te'])
                if student is None:
                    if User.objects.filter(admission_number=admission).exists():
                        raise CommandError(f'Admission number {admission} already belongs to a real student.')
                    student = User.objects.create_user(email, secret, name=name, role='student', mode=mode,
                                                       language=language, admission_number=admission, branch=branch_obj)
                    created += 1
                else:
                    if student.role != 'student':
                        raise CommandError(f'{email} is a staff account; it was not changed.')
                    existing += 1
                    if secret:
                        student.set_password(secret)
                        student.save(update_fields=['password'])
                if batch_obj:
                    BatchMembership.objects.update_or_create(batch=batch_obj, student=student, defaults={'is_active': True})
                    CourseEnrollment.objects.update_or_create(course=batch_obj.course, student=student,
                                                              defaults={'is_active': True})
        where = f' and enrolled in {batch_obj.title}' if batch_obj else ''
        self.stdout.write(self.style.SUCCESS(
            f'{created} dummy students created, {existing} already existed{where}. '
            f'Emails: {EMAIL.format(1)} to {EMAIL.format(count)}.'))
        if not secret and created:
            self.stdout.write('They cannot sign in yet. Re-run with --password to give them a password.')

    def remove(self):
        students = User.objects.filter(role='student', email__regex=EMAIL_REGEX)
        deleted = deactivated = 0
        for student in students:
            try:
                with transaction.atomic():
                    student.delete()
                deleted += 1
            except ProtectedError:
                # Students with submissions or payments are kept for the records but can no longer sign in.
                student.is_active = False
                student.save(update_fields=['is_active'])
                deactivated += 1
        self.stdout.write(self.style.SUCCESS(
            f'{deleted} dummy students deleted, {deactivated} deactivated because they have submissions or payments.'))
