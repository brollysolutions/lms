from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from assignments.models import Assignment, AssignmentAccess
from courses.models import Batch, BatchMembership, Course, CourseEnrollment
from submissions.models import Submission

MCQ = {'type': 'mcq', 'title': 'Q1', 'prompt': '2 + 2?', 'marks': '1', 'options': ['3', '4'], 'correct_answer': ['4']}


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ManagerAssignmentTests(TestCase):
    """Admin and the course's Admission Team give assignments; the batch trainer owns and grades them."""

    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_user('admin@test.com', role='admin', name='Admin')
        self.sales = User.objects.create_user('sales@test.com', role='sales', name='Sales')
        self.trainer = User.objects.create_user('trainer@test.com', role='trainer', name='Trainer')
        self.student = User.objects.create_user('ada@test.com', name='Ada')
        self.course = Course.objects.create(trainer=self.trainer, title='Python')
        self.course.admission_team.add(self.sales)
        self.batch = Batch.objects.create(course=self.course, trainer=self.trainer, title='Morning')
        BatchMembership.objects.create(batch=self.batch, student=self.student)
        CourseEnrollment.objects.create(course=self.course, student=self.student)
        self.other_course = Course.objects.create(trainer=self.trainer, title='Java')
        self.other_batch = Batch.objects.create(course=self.other_course, trainer=self.trainer, title='Evening')
        self.api = APIClient()

    def give(self, user, batch=None, course=None):
        self.api.force_authenticate(user)
        body = {'title': f'Quiz by {user.role}', 'course': (course or self.course).pk, 'batch': (batch or self.batch).pk,
                'deadline': (timezone.now() + timedelta(days=1)).isoformat(), 'questions': [MCQ]}
        return self.api.post('/api/assignments/', body, format='json')

    def test_admin_and_sales_give_batch_assignments_owned_by_the_batch_trainer(self):
        for user in (self.admin, self.sales):
            created = self.give(user)
            self.assertEqual(created.status_code, 201, created.data)
            assignment = Assignment.objects.get(pk=created.data['id'])
            self.assertEqual(assignment.trainer, self.trainer)
            published = self.api.post(f'/api/assignments/{assignment.pk}/publish/')
            self.assertEqual(published.status_code, 200, published.data)
            self.assertTrue(AssignmentAccess.objects.filter(assignment=assignment, student=self.student).exists())
            # The batch trainer sees it and can grade its submissions.
            self.api.force_authenticate(self.trainer)
            self.assertEqual(self.api.get(f'/api/assignments/{assignment.pk}/').status_code, 200)

    def test_sales_only_gives_assignments_in_their_courses(self):
        response = self.give(self.sales, batch=self.other_batch, course=self.other_course)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.give(self.admin, batch=self.other_batch, course=self.other_course).status_code, 201)

    def test_trainer_still_limited_to_own_batches(self):
        other = User.objects.create_user('other@test.com', role='trainer', name='Other')
        self.assertEqual(self.give(other).status_code, 400)

    def test_sales_sees_only_submissions_of_their_courses(self):
        mine = Assignment.objects.create(trainer=self.trainer, course=self.course, title='Mine', status='published')
        theirs = Assignment.objects.create(trainer=self.trainer, course=self.other_course, title='Theirs', status='published')
        expires = timezone.now() + timedelta(hours=1)
        for assignment in (mine, theirs):
            Submission.objects.create(assignment=assignment, student=self.student, attempt=1, expires_at=expires)
        self.api.force_authenticate(self.sales)
        data = self.api.get('/api/submissions/').data
        rows = data['results'] if isinstance(data, dict) else data
        self.assertEqual([row['assignment_title'] for row in rows], ['Mine'])

    def test_assignment_without_batch_belongs_to_the_course_trainer(self):
        self.api.force_authenticate(self.admin)
        body = {'title': 'Open quiz', 'course': self.course.pk, 'questions': [MCQ]}
        created = self.api.post('/api/assignments/', body, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(Assignment.objects.get(pk=created.data['id']).trainer, self.trainer)

    def test_students_cannot_give_assignments(self):
        self.api.force_authenticate(self.student)
        self.assertEqual(self.api.post('/api/assignments/', {}).status_code, 403)
