from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings

from accounts.models import User
from courses.models import Batch, BatchMembership, Branch, Course
from finance.models import FeePayment, StudentFee


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SeedDemoDataTests(TestCase):
    def run_command(self, *args):
        out = StringIO()
        call_command('seed_demo_data', *args, stdout=out)
        return out.getvalue()

    def test_full_dataset_once(self):
        self.run_command()
        self.assertEqual(Branch.objects.filter(name__startswith='[Demo]').count(), 4)
        self.assertEqual(User.objects.filter(role='sales', email__startswith='demo.sales').count(), 6)
        self.assertEqual(Course.objects.filter(title__startswith='[Demo]').count(), 4)
        self.assertEqual(Batch.objects.filter(title__startswith='[Demo]').count(), 8)
        self.assertEqual(BatchMembership.objects.count(), 100)
        self.assertEqual(StudentFee.objects.count(), 100)
        self.assertTrue(all(branch.head and branch.head.role == 'sales' for branch in Branch.objects.all()))
        self.assertTrue(all(course.admission_team.count() == 2 for course in Course.objects.all()))
        payments = FeePayment.objects.count()
        self.assertGreater(payments, 50)
        self.assertIn('0 students and 0 payments new', self.run_command())
        self.assertEqual(FeePayment.objects.count(), payments)
        self.assertEqual(User.objects.filter(role='student').count(), 100)

    def test_password_and_remove_leave_real_data(self):
        real_trainer = User.objects.create_user('real@test.com', role='trainer', name='Real')
        real_course = Course.objects.create(trainer=real_trainer, title='Real course')
        with patch('accounts.management.commands.seed_demo_data.getpass', return_value='Demo-Data#2026'):
            self.run_command('--students', '10', '--password')
        self.assertTrue(User.objects.get(email='demo.sales01@example.com').check_password('Demo-Data#2026'))
        self.assertIn('Deleted', self.run_command('--remove'))
        self.assertEqual(list(User.objects.values_list('email', flat=True)), ['real@test.com'])
        self.assertEqual(list(Course.objects.all()), [real_course])
        self.assertFalse(Branch.objects.exists() or Batch.objects.exists() or FeePayment.objects.exists())
