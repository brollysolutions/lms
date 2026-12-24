from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from assignments.models import Assignment
from courses.models import Batch, BatchMembership, Course, CourseEnrollment
from submissions.models import Submission


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SeedDemoStudentsTests(TestCase):
    def run_command(self, *args):
        out = StringIO()
        call_command('seed_demo_students', *args, stdout=out)
        return out.getvalue()

    def test_creates_100_marked_students_once(self):
        self.run_command()
        demo = User.objects.filter(email__startswith='demo.student', role='student')
        self.assertEqual(demo.count(), 100)
        first = demo.get(email='demo.student001@example.com')
        self.assertEqual(first.admission_number, 'DEMO-S001')
        self.assertFalse(first.has_usable_password())
        self.assertIn('0 dummy students created, 100 already existed', self.run_command())
        self.assertEqual(demo.count(), 100)

    def test_batch_enrolment_and_password(self):
        trainer = User.objects.create_user('t@test.com', role='trainer', name='T')
        course = Course.objects.create(trainer=trainer, title='Python')
        batch = Batch.objects.create(course=course, trainer=trainer, title='Morning')
        with patch('accounts.management.commands.seed_demo_students.getpass', return_value='Demo-Students#2026'):
            self.run_command('--count', '5', '--batch', str(batch.pk), '--password')
        self.assertEqual(BatchMembership.objects.filter(batch=batch).count(), 5)
        self.assertEqual(CourseEnrollment.objects.filter(course=course).count(), 5)
        self.assertTrue(User.objects.get(email='demo.student005@example.com').check_password('Demo-Students#2026'))
        with self.assertRaises(CommandError):
            self.run_command('--batch', '99999')

    def test_remove_deletes_only_dummy_students(self):
        real = User.objects.create_user('real@test.com', name='Real')
        self.run_command('--count', '3')
        trainer = User.objects.create_user('t@test.com', role='trainer', name='T')
        course = Course.objects.create(trainer=trainer, title='Python')
        assignment = Assignment.objects.create(trainer=trainer, course=course, title='Quiz')
        kept = User.objects.get(email='demo.student002@example.com')
        Submission.objects.create(assignment=assignment, student=kept, attempt=1, expires_at=timezone.now())
        self.assertIn('2 dummy students deleted, 1 deactivated', self.run_command('--remove'))
        self.assertTrue(User.objects.filter(pk=real.pk, is_active=True).exists())
        kept.refresh_from_db()
        self.assertFalse(kept.is_active)
        self.assertEqual(User.objects.filter(email__startswith='demo.student').count(), 1)
