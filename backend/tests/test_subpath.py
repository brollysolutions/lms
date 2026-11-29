from django.core import mail
from django.test import TestCase, override_settings
from django.urls import set_script_prefix
from rest_framework.test import APIClient
from accounts.models import User
from courses.models import Course


@override_settings(FORCE_SCRIPT_NAME='/skillforge',
                   FRONTEND_URL='https://brollysolutions.in/skillforge',
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SubpathDeploymentTests(TestCase):
    def setUp(self):
        # Django's test Client bypasses the WSGI entry point that sets this prefix.
        set_script_prefix('/skillforge/')
        self.trainer = User.objects.create_user('trainer@subpath.test', 'Password!123', role='trainer')
        self.api = APIClient()

    def tearDown(self):
        set_script_prefix('/')

    def test_paginated_links_keep_external_prefix(self):
        Course.objects.create(title='Python', trainer=self.trainer)
        Course.objects.create(title='GenAI', trainer=self.trainer)
        self.api.force_authenticate(self.trainer)
        response = self.api.get('/api/courses/?page_size=1', secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['next'].startswith('https://testserver/skillforge/api/courses/'), response.data)

    def test_admin_redirect_keeps_prefix(self):
        response = self.api.get('/django-admin/', secure=True)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith('/skillforge/django-admin/login/'), response['Location'])

    def test_password_login_under_deployed_path_sends_no_mail(self):
        self.api.force_authenticate(User.objects.create_user('sales@subpath.test', role='sales'))
        response = self.api.post('/api/admin/students/', {'name':'Student', 'email':'learner@subpath.test', 'password':'initial-test-pass!55'})
        self.assertEqual(response.status_code, 201)
        self.api.force_authenticate(None)
        response = self.api.post('/api/auth/login/', {'email':'learner@subpath.test', 'password':'initial-test-pass!55'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_api_health_under_proxy_stripped_path(self):
        response = self.api.get('/api/health/', secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['service'], 'SkillForge AI')
        self.assertEqual(self.api.get('/api/not-an-endpoint/', secure=True).status_code, 404)
