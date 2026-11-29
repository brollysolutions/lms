from django.core import mail
from django.core.cache import cache
from datetime import timedelta
from django.utils import timezone
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from accounts.models import User


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class DirectStudentAccessTests(TestCase):
    def setUp(self):
        cache.clear()
        self.sales = User.objects.create_user('trainer@access.test', name='Trainer', role='sales')
        self.api = APIClient()
        self.api.force_authenticate(self.sales)

    def grant(self):
        response = self.api.post('/api/admin/students/', {'name':'Student','email':'LEARNER@ACCESS.TEST','role':'trainer','password':'initial-test-pass!55'})
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_direct_access_sends_no_mail_and_requires_password_login(self):
        data = self.grant()
        user = User.objects.get(pk=data['student']['id'])
        self.assertEqual(user.email, 'learner@access.test')
        self.assertEqual(user.role, 'student')
        self.assertTrue(user.has_usable_password())
        self.assertNotIn('initial_password', data)
        self.assertEqual(len(mail.outbox), 0)
        self.api.force_authenticate(None)
        self.assertEqual(self.api.post('/api/auth/login/', {'email':'LEARNER@ACCESS.TEST'}).status_code, 400)
        login = self.api.post('/api/auth/login/', {'email':'LEARNER@ACCESS.TEST','password':'initial-test-pass!55'})
        self.assertEqual(login.status_code, 200, login.data)
        self.api.credentials(HTTP_AUTHORIZATION='Bearer '+login.data['access'])
        self.assertEqual(self.api.get('/api/student/dashboard/').status_code, 200)

    def test_duplicate_email_does_not_change_account(self):
        data = self.grant()
        response = self.api.post('/api/admin/students/', {'name':'Imposter','email':'learner@access.test'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(User.objects.get(pk=data['student']['id']).name, 'Student')

    def test_student_and_anonymous_cannot_grant_access(self):
        student = User.objects.create_user('student@access.test', name='Student', trainer=self.sales)
        self.api.force_authenticate(student)
        self.assertEqual(self.api.post('/api/admin/students/', {'name':'Other','email':'other@access.test'}).status_code, 403)
        self.api.force_authenticate(None)
        self.assertEqual(self.api.post('/api/admin/students/', {'name':'Other','email':'other@access.test'}).status_code, 401)

    def test_deactivation_revokes_old_sessions_even_after_reactivation(self):
        data = self.grant()
        self.api.force_authenticate(None)
        old = self.api.post('/api/auth/login/', {'email':data['student']['email'],'password':'initial-test-pass!55'}).data
        self.api.force_authenticate(self.sales)
        url = f"/api/admin/students/{data['student']['id']}/"
        self.assertEqual(self.api.patch(url, {'is_active':False}).status_code, 200)
        self.api.force_authenticate(None)
        self.assertEqual(self.api.post('/api/auth/login/', {'email':data['student']['email'],'password':'initial-test-pass!55'}).status_code, 401)
        self.api.force_authenticate(self.sales)
        self.api.patch(url, {'is_active':True})
        self.api.force_authenticate(None)
        self.api.credentials(HTTP_AUTHORIZATION='Bearer '+old['access'])
        self.assertEqual(self.api.get('/api/auth/profile/').status_code, 401)
        self.api.credentials()
        self.assertEqual(self.api.post('/api/auth/token/refresh/', {'refresh':old['refresh']}).status_code, 401)

    def test_unknown_email_rejected_and_legacy_mail_endpoints_removed(self):
        self.api.force_authenticate(None)
        self.assertEqual(self.api.post('/api/auth/login/', {'email':'unknown@access.test','password':'initial-test-pass!55'}).status_code, 401)
        for path in ['password-reset/', 'password-reset/confirm/', 'invitations/accept/']:
            self.assertEqual(self.api.post('/api/auth/'+path, {}).status_code, 404)
        self.assertEqual(self.api.post('/api/auth/change-password/', {}).status_code, 401)
        self.assertEqual(len(mail.outbox), 0)

    def test_initial_password_can_be_replaced_and_old_sessions_are_revoked(self):
        temporary = 'initial-test-pass!55'
        personal = 'fresh-personal-pass!77'
        student = self.grant()['student']
        self.api.force_authenticate(None)
        credentials = {'email': student['email']}
        self.assertEqual(self.api.post('/api/auth/login/', credentials).status_code, 400)
        login = self.api.post('/api/auth/login/', {**credentials, 'password': temporary})
        self.assertEqual(login.status_code, 200)
        self.assertTrue(login.data['user']['can_change_password'])
        self.api.credentials(HTTP_AUTHORIZATION='Bearer ' + login.data['access'])
        self.assertEqual(self.api.post('/api/auth/change-password/', {
            'current_password': 'incorrect', 'password': personal,
        }).status_code, 400)
        self.assertEqual(self.api.post('/api/auth/change-password/', {
            'current_password': temporary, 'password': personal,
        }).status_code, 204)
        self.assertEqual(self.api.get('/api/auth/profile/').status_code, 401)
        self.api.credentials()
        self.assertEqual(self.api.post('/api/auth/login/', {**credentials, 'password': temporary}).status_code, 401)
        self.assertEqual(self.api.post('/api/auth/login/', {**credentials, 'password': personal}).status_code, 200)

    def test_account_lockout_and_expiry_for_students_and_staff(self):
        for role in ('student', 'trainer', 'sales', 'admin'):
            cache.clear()
            password = 'valid-password!55'
            user = User.objects.create_user(f'lockout-{role}@access.test', password, role=role)
            self.api.force_authenticate(None)
            for _ in range(5):
                self.assertEqual(self.api.post('/api/auth/login/', {
                    'email': user.email, 'password': 'incorrect',
                }).status_code, 401)
            self.assertEqual(self.api.post('/api/auth/login/', {
                'email': user.email, 'password': password,
            }).status_code, 401)
            user.refresh_from_db()
            self.assertGreater(user.login_locked_until, timezone.now())
            User.objects.filter(pk=user.pk).update(login_locked_until=timezone.now() - timedelta(seconds=1))
            self.assertEqual(self.api.post('/api/auth/login/', {
                'email': user.email, 'password': password,
            }).status_code, 200)
            user.refresh_from_db()
            self.assertEqual(user.failed_login_attempts, 0)
            self.assertIsNone(user.login_locked_until)
