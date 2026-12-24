"""Create (or remove) a complete, clearly marked demo dataset: branches, Admission Team (sales), trainers,
mentors, courses, batches with fees, and dummy students with fee payments.

Everything is easy to spot and to remove:
- Branch, course and batch names start with "[Demo]".
- Staff emails are demo.sales01@example.com, demo.trainer01@example.com, demo.mentor01@example.com.
- Students are demo.student001@example.com ... with admission numbers DEMO-S001 ...
- Payment references start with DEMO-PAY- and the note says "Dummy data".
example.com is a reserved domain, so no real email is ever sent.

    python manage.py seed_demo_data              # everything, 100 students, nobody can sign in
    python manage.py seed_demo_data --password   # prompts for one password for every demo account
    python manage.py seed_demo_data --remove     # delete all of it again

Running it again does not create duplicates. Real data is never changed.
"""
import random
from datetime import date, timedelta
from decimal import Decimal
from getpass import getpass

from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models.deletion import ProtectedError

from accounts.models import User
from .seed_demo_students import ADMISSION, EMAIL, EMAIL_REGEX, FIRST, LAST

PREFIX = '[Demo] '
BRANCHES = [('Ameerpet', 'Hyderabad'), ('KPHB', 'Hyderabad'), ('Dilsukhnagar', 'Hyderabad'), ('Benz Circle', 'Vijayawada')]
COURSES = [('Python Full Stack', Decimal('35000')), ('Data Science with AI', Decimal('45000')),
           ('Digital Marketing', Decimal('25000')), ('Java Full Stack', Decimal('30000'))]
SLOTS = ['Morning', 'Evening']
STAFF = {'sales': ('demo.sales{:02d}@example.com', 6), 'trainer': ('demo.trainer{:02d}@example.com', 4),
         'mentor': ('demo.mentor{:02d}@example.com', 3)}
STAFF_REGEX = r'^demo\.(sales|trainer|mentor)[0-9]{2}@example\.com$'
REGISTRATION_FEE = Decimal('1000')
PAID_TO = ['Office account', 'Branch counter', 'Razorpay']


class Command(BaseCommand):
    help = 'Create or remove a full, clearly marked demo dataset (branches, sales, trainers, courses, batches, students, payments).'

    def add_arguments(self, parser):
        parser.add_argument('--students', type=int, default=100, help='How many dummy students (1-999). Default 100.')
        parser.add_argument('--password', action='store_true', help='Prompt for one password for every demo account.')
        parser.add_argument('--no-payments', action='store_true', help='Do not create fees and payments.')
        parser.add_argument('--remove', action='store_true', help='Delete all demo data instead.')

    def handle(self, *args, students, password, no_payments, remove, **options):
        if remove:
            return self.remove()
        if not 1 <= students <= 999:
            raise CommandError('Use --students between 1 and 999.')
        secret = self.ask_password() if password else None
        self.stdout.write('Creating demo data...')
        self.stdout.flush()
        rng = random.Random(2026)  # Same data every run.
        with transaction.atomic():
            counts = self.seed(rng, students, secret, not no_payments)
        self.stdout.write(self.style.SUCCESS(
            'Demo data ready: {branches} branches, {sales} Admission Team, {trainers} trainers, {mentors} mentors, '
            '{courses} courses, {batches} batches, {students} students, {payments} payments '
            '({new_students} students and {new_payments} payments new this run).'.format(**counts)))
        self.stdout.write('Staff: demo.sales01@example.com, demo.trainer01@example.com, demo.mentor01@example.com '
                          '(and the following numbers). Students: demo.student001@example.com onwards.')
        if not secret:
            self.stdout.write('Nobody can sign in yet. Re-run with --password to give every demo account a password.')

    def ask_password(self):
        secret = getpass('Password for all demo accounts: ')
        if secret != getpass('Confirm password: '):
            raise CommandError('Passwords do not match.')
        try:
            validate_password(secret)
        except ValidationError as error:
            raise CommandError(' '.join(error.messages))
        # Hash once and reuse it: hashing separately for every account takes minutes on a small server.
        return make_password(secret)

    def account(self, email, name, role, secret, **fields):
        user = User.objects.filter(email=email).first()
        if user is None:
            if fields.get('admission_number') and User.objects.filter(admission_number=fields['admission_number']).exists():
                raise CommandError(f'Admission number {fields["admission_number"]} already belongs to a real student.')
            user, created = User.objects.create_user(email, None, name=name, role=role, **fields), True
        elif user.role != role:
            raise CommandError(f'{email} already exists with role {user.role}; it was not changed.')
        else:
            created = False
        if secret:
            user.password = secret  # Already hashed by ask_password.
            user.save(update_fields=['password'])
        return user, created

    def seed(self, rng, student_count, secret, payments):
        from courses.models import Batch, BatchMembership, Branch, Course, CourseEnrollment
        from finance.models import BatchFee, FeePayment, StudentFee

        branches = []
        for name, city in BRANCHES:
            branch, _ = Branch.objects.get_or_create(name=f'{PREFIX}{name}', defaults={'city': city})
            branches.append(branch)

        staff = {}
        for role, (pattern, count) in STAFF.items():
            staff[role] = []
            for number in range(1, count + 1):
                name = f'{rng.choice(FIRST)} {rng.choice(LAST)}'
                branch = branches[(number - 1) % len(branches)]
                user, _ = self.account(pattern.format(number), name, role, secret, branch=branch)
                staff[role].append(user)
        # The first Admission Team member at each branch heads it.
        for index, branch in enumerate(branches):
            if branch.head_id is None:
                branch.head = staff['sales'][index % len(staff['sales'])]
                branch.save(update_fields=['head'])

        courses, batches, today = [], [], date.today()
        for index, (title, fee) in enumerate(COURSES):
            trainer = staff['trainer'][index % len(staff['trainer'])]
            course = Course.objects.filter(title=f'{PREFIX}{title}').first()
            if course is None:
                course = Course.objects.create(title=f'{PREFIX}{title}', trainer=trainer,
                                               description='Dummy course for demos. Safe to delete.')
            # Two Admission Team members per course.
            course.admission_team.add(staff['sales'][index % 6], staff['sales'][(index + 3) % 6])
            courses.append(course)
            for slot_index, slot in enumerate(SLOTS):
                branch = branches[(index + slot_index) % len(branches)]
                batch_title = f'{PREFIX}{title} - {slot} ({branch.name.removeprefix(PREFIX)})'
                batch = Batch.objects.filter(title=batch_title, course=course).first()
                if batch is None:
                    starts = today - timedelta(days=30 * (slot_index + 1))
                    batch = Batch.objects.create(course=course, trainer=course.trainer, branch=branch, title=batch_title,
                                                 starts_at=starts, ends_at=starts + timedelta(days=120))
                batch.mentors.add(staff['mentor'][(index + slot_index) % len(staff['mentor'])])
                BatchFee.objects.get_or_create(batch=batch, defaults={'amount': fee})
                batches.append(batch)

        new_students = new_payments = 0
        for number in range(1, student_count + 1):
            name = f'{rng.choice(FIRST)} {rng.choice(LAST)}'
            mode, language = rng.choice(['online', 'classroom']), rng.choice(['en', 'te'])
            batch = batches[(number - 1) % len(batches)]
            # Payment plan, drawn every run so later students keep the same values.
            discount = rng.choice([Decimal('0'), Decimal('0'), Decimal('2000'), Decimal('5000')])
            share = rng.choice([Decimal('1'), Decimal('1'), Decimal('0.5'), Decimal('0.3'), Decimal('0')])
            method, paid_to = rng.choice(['upi', 'upi', 'bank', 'cash', 'card', 'razorpay']), rng.choice(PAID_TO)
            days_ago = rng.randint(1, 60)
            student, created = self.account(EMAIL.format(number), name, 'student', secret, mode=mode, language=language,
                                            admission_number=ADMISSION.format(number), branch=batch.branch)
            new_students += created
            if number % 25 == 0:
                self.stdout.write(f'  {number} students done')
                self.stdout.flush()
            joined = batch.starts_at or today
            BatchMembership.objects.get_or_create(batch=batch, student=student,
                                                  defaults={'is_active': True, 'joined_on': joined})
            CourseEnrollment.objects.get_or_create(course=batch.course, student=student, defaults={'is_active': True})
            if not payments:
                continue
            total = batch.fee.amount - discount + REGISTRATION_FEE
            StudentFee.objects.get_or_create(batch=batch, student=student,
                                             defaults={'amount': total, 'registration_fee': REGISTRATION_FEE})
            if share:
                reference = f'DEMO-PAY-{number:03d}'
                _, made = FeePayment.objects.get_or_create(
                    batch=batch, reference=reference,
                    defaults={'student': student, 'amount': (total * share).quantize(Decimal('1')),
                              'paid_on': today - timedelta(days=days_ago), 'method': method, 'paid_to': paid_to,
                              'note': 'Dummy data', 'recorded_by': staff['sales'][0]})
                new_payments += made

        return {'branches': len(branches), 'sales': len(staff['sales']), 'trainers': len(staff['trainer']),
                'mentors': len(staff['mentor']), 'courses': len(courses), 'batches': len(batches),
                'students': student_count, 'new_students': new_students, 'new_payments': new_payments,
                'payments': FeePayment.objects.filter(reference__startswith='DEMO-PAY-').count()}

    def remove(self):
        from courses.models import Batch, Branch, Course
        from finance.models import FeePayment

        deleted, kept = {}, {}

        def drop(label, queryset):
            for item in queryset:
                try:
                    with transaction.atomic():
                        item.delete()
                    deleted[label] = deleted.get(label, 0) + 1
                except ProtectedError:
                    # Linked to real records (submissions, real payments...): kept, but switched off.
                    if getattr(item, 'is_active', False):
                        item.is_active = False
                        item.save(update_fields=['is_active'])
                    kept[label] = kept.get(label, 0) + 1

        students = User.objects.filter(role='student', email__regex=EMAIL_REGEX)
        staff = User.objects.filter(role__in=['sales', 'trainer', 'mentor'], email__regex=STAFF_REGEX)
        drop('payments', FeePayment.objects.filter(reference__startswith='DEMO-PAY-', student__in=students))
        drop('students', students)
        drop('batches', Batch.objects.filter(title__startswith=PREFIX))
        drop('courses', Course.objects.filter(title__startswith=PREFIX))
        drop('staff', staff)
        drop('branches', Branch.objects.filter(name__startswith=PREFIX))
        summary = ', '.join(f'{count} {label}' for label, count in deleted.items()) or 'nothing'
        self.stdout.write(self.style.SUCCESS(f'Deleted {summary}.'))
        if kept:
            self.stdout.write('Kept but deactivated because real records use them: ' +
                              ', '.join(f'{count} {label}' for label, count in kept.items()) + '.')
