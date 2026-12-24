from datetime import timedelta
from unittest.mock import patch
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import User
from courses.models import Course, Batch, BatchMembership, CourseEnrollment
from assignments.models import Assignment, AssignmentAccess


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TeamBatchTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_user('admin@test.com', role='admin', name='Admin')
        self.sales = User.objects.create_user('sales@test.com', role='sales', name='Sales')
        self.trainer = User.objects.create_user('trainer@test.com', role='trainer', name='Trainer')
        self.other = User.objects.create_user('other@test.com', role='trainer', name='Other')
        self.student = User.objects.create_user('learner@test.com', name='Learner')
        self.course = Course.objects.create(trainer=self.other, title='Python')
        self.batch = Batch.objects.create(course=self.course, trainer=self.trainer, title='Morning')
        self.course.admission_team.add(self.sales)
        self.api = APIClient()

    def as_user(self, user):
        self.api.force_authenticate(user)

    def test_student_import_profile_documents_and_password_setup(self):
        path = '/api/admin/students/import-csv/'
        self.as_user(self.student)
        self.assertEqual(self.api.post(path).status_code, 403)
        self.as_user(self.sales)
        csv = SimpleUploadedFile('students.csv', b'name,email,phone,mode,language\nNew student,NEW@test.com,+919876543210,online,te\n')
        response = self.api.post(path, {'file': csv}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        student = User.objects.get(email='new@test.com')
        self.assertEqual((student.phone, student.mode, student.language), ('+919876543210', 'online', 'te'))
        self.assertFalse(student.has_usable_password())

        url = f'/api/admin/students/{student.pk}/'
        payload = {'password': 'Initial-student-password-42'}
        self.assertEqual(self.api.post(url + 'set-password/', payload, format='json').status_code, 204)
        self.assertEqual(self.api.post(url + 'set-password/', payload, format='json').status_code, 400)
        document = self.api.post(url + 'documents/', {'file': SimpleUploadedFile('admission.txt', b'private content')}, format='multipart')
        self.assertEqual(document.status_code, 201, document.data)
        document_url = url + f'documents/{document.data["id"]}/'
        self.assertEqual(b''.join(self.api.get(document_url).streaming_content), b'private content')
        other_document_url = f'/api/admin/students/{self.student.pk}/documents/{document.data["id"]}/'
        self.assertEqual(self.api.get(other_document_url).status_code, 404)

        BatchMembership.objects.create(batch=self.batch, student=student)
        self.as_user(self.trainer)
        self.assertTrue(self.api.get(url).data['phone'].endswith('3210'))
        self.assertNotEqual(self.api.get(url).data['phone'], student.phone)
        self.assertEqual(self.api.get(document_url).status_code, 403)
        self.assertEqual(self.api.patch(url, {'phone': '12345678'}, format='json').status_code, 400)

        self.as_user(self.sales)
        invalid = SimpleUploadedFile('students.csv', b'name,email\nValid,valid@test.com\nInvalid,bad-email\n')
        self.assertEqual(self.api.post(path, {'file': invalid}, format='multipart').status_code, 400)
        self.assertFalse(User.objects.filter(email='valid@test.com').exists())

    def draft(self, **changes):
        payload = {'title':'Double the input', 'course':self.course.pk, 'batch':self.batch.pk,
            'deadline':(timezone.now()+timedelta(days=1)).isoformat(),
            'questions':[{'title':'Double', 'type':'coding', 'prompt':'Read a number and print twice its value.',
                'marks':10, 'test_cases':[{'input':'3', 'expected_output':'6', 'is_hidden':False, 'weight':1}]}]}
        payload.update(changes)
        self.as_user(self.trainer)
        return self.api.post('/api/assignments/', payload, format='json')

    def test_admin_and_sales_permissions(self):
        self.as_user(self.admin)
        self.assertEqual(self.api.post('/api/staff/', {'name':'Sales 2','email':'sales2@test.com','role':'sales'}).status_code, 201)
        self.as_user(self.sales)
        self.assertEqual(self.api.post('/api/staff/', {'name':'Trainer 2','email':'trainer2@test.com','role':'trainer'}).status_code, 201)
        for role in ['sales', 'admin', 'student']:
            self.assertEqual(self.api.post('/api/staff/', {'name':'Bad','email':role+'x@test.com','role':role}).status_code, 400)
        self.assertEqual(self.api.patch(f'/api/staff/{self.admin.pk}/', {'is_active':False}).status_code, 404)
        # Admin and Admission Team give assignments too; an empty request is invalid, not forbidden.
        self.assertEqual(self.api.post('/api/assignments/', {}).status_code, 400)
        self.assertEqual(self.api.post('/api/ai/generate-assignment/', {}).status_code, 400)
        self.as_user(self.trainer)
        self.assertEqual(self.api.get('/api/staff/').status_code, 403)
        self.as_user(self.student)
        self.assertEqual(self.api.get('/api/batches/').status_code, 403)
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user('secondadmin@test.com', role='admin')

    def test_sales_places_students_and_trainers_on_course(self):
        self.as_user(self.sales)
        response = self.api.post('/api/courses/', {'title':'New course', 'trainer':self.trainer.pk}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        response = self.api.post('/api/batches/', {'title':'Evening', 'course':response.data['id'], 'trainer':self.trainer.pk}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        response = self.api.post(f'/api/batches/{self.batch.pk}/members/', {'student_ids':[self.student.pk]}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(CourseEnrollment.objects.filter(student=self.student, course=self.course).exists())
        self.as_user(self.trainer)
        self.assertEqual(self.api.get('/api/admin/students/').data['count'], 1)
        self.assertEqual(self.api.get('/api/courses/').data['count'], 2)
        self.as_user(self.other)
        self.assertEqual(self.api.get(f'/api/batches/{self.batch.pk}/').status_code, 404)
        self.assertEqual(self.api.get('/api/admin/students/').data['count'], 0)

    def test_mentor_assignments_and_dashboard_are_scoped(self):
        self.as_user(self.admin)
        response = self.api.post('/api/staff/', {
            'name': 'Mentor One', 'email': 'mentor@test.com', 'role': 'mentor',
            'password': 'A-unique-mentor-password-42',
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        mentor = User.objects.get(pk=response.data['id'])
        other_mentor = User.objects.create_user('other-mentor@test.com', role='mentor', name='Other mentor')
        direct_student = User.objects.create_user('direct@test.com', name='Direct student')
        BatchMembership.objects.create(batch=self.batch, student=self.student)
        Batch.objects.create(course=self.course, trainer=self.trainer, title='Unassigned')

        batch_url = f'/api/batches/{self.batch.pk}/'
        student_url = f'/api/admin/students/{direct_student.pk}/'
        self.as_user(self.trainer)
        self.assertEqual(self.api.patch(batch_url, {'mentors': [mentor.pk]}, format='json').status_code, 400)

        self.as_user(self.sales)
        self.assertEqual(self.api.get('/api/mentors/').status_code, 200)
        self.assertEqual(self.api.patch(batch_url, {'mentors': [mentor.pk, other_mentor.pk]}, format='json').status_code, 200)
        self.assertEqual(self.api.patch(student_url, {'mentor': self.trainer.pk}, format='json').status_code, 400)
        self.assertEqual(self.api.patch(student_url, {'mentor': mentor.pk}, format='json').status_code, 200)

        self.as_user(mentor)
        dashboard = self.api.get('/api/mentor/dashboard/')
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.data['students'], [{'id': direct_student.pk, 'name': direct_student.name}])
        self.assertEqual([batch['id'] for batch in dashboard.data['batches']], [self.batch.pk])
        self.assertEqual(dashboard.data['batches'][0]['students'], [{'id': self.student.pk, 'name': self.student.name}])
        self.assertEqual(self.api.get('/api/admin/students/').status_code, 403)
        self.assertEqual(self.api.get('/api/submissions/').status_code, 403)
        self.assertEqual(self.api.get('/api/analytics/overview/').status_code, 403)

        self.as_user(self.student)
        self.assertEqual(self.api.get('/api/mentor/dashboard/').status_code, 403)
        self.assertEqual(self.api.get('/api/mentors/').status_code, 403)

    @patch('code_execution.service.run_code')
    def test_batch_publish_grade_release_and_scoped_analytics(self, run):
        BatchMembership.objects.create(batch=self.batch, student=self.student)
        outsider = User.objects.create_user('outsider@test.com', name='Outsider')
        response = self.draft()
        self.assertEqual(response.status_code, 201, response.data)
        assignment = response.data['id']
        question = response.data['questions'][0]['id']
        self.assertEqual(self.api.post(f'/api/assignments/{assignment}/publish/').status_code, 200)
        self.assertTrue(AssignmentAccess.objects.filter(assignment_id=assignment, student=self.student).exists())
        self.assertFalse(AssignmentAccess.objects.filter(assignment_id=assignment, student=outsider).exists())
        self.as_user(self.student)
        response = self.api.post(f'/api/assignments/{assignment}/start/')
        self.assertEqual(response.status_code, 201, response.data)
        submission = response.data['id']
        run.return_value = {'accepted':False, 'status':'Wrong Answer', 'stdout':'5', 'stderr':''}
        response = self.api.post(f'/api/submissions/{submission}/submit/', {'answers':{str(question):'print(5)'}}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data['score'])
        self.as_user(self.sales)
        self.assertEqual(self.api.post(f'/api/submissions/{submission}/review/', {}).status_code, 403)
        data = self.api.get(f'/api/analytics/overview/?batch={self.batch.pk}').data
        self.assertEqual(data['metrics']['coding_tests_total'], 1)
        self.assertEqual(data['metrics']['coding_tests_passed'], 0)
        self.assertEqual(data['student_summary'][0]['id'], self.student.pk)
        self.as_user(self.other)
        self.assertEqual(self.api.get(f'/api/submissions/{submission}/').status_code, 404)
        self.as_user(self.trainer)
        self.api.post(f'/api/assignments/{assignment}/close/')
        self.assertEqual(self.api.post(f'/api/assignments/{assignment}/release-results/').status_code, 200)
        self.as_user(self.student)
        response = self.api.get(f'/api/submissions/{submission}/')
        sample = response.data['responses'][0]['execution']['samples'][0]
        self.assertEqual(sample['expected_output'], '6')
        self.assertEqual(sample['stdout'], '5')
        self.assertFalse(sample['accepted'])
        self.assertEqual(self.api.get('/api/student/dashboard/').data['metrics']['coding_tests_total'], 1)
        self.assertEqual(self.api.get('/api/student/learning-path/').status_code, 200)
        self.assertEqual(self.api.get('/api/leaderboard/').status_code, 200)

    def test_deadline_and_batch_isolation_and_question_limit(self):
        self.assertEqual(self.draft(deadline=None).status_code, 400)
        foreign = Batch.objects.create(course=self.course, trainer=self.other, title='Other batch')
        self.assertEqual(self.draft(batch=foreign.pk).status_code, 400)
        response = self.draft(deadline=(timezone.now()-timedelta(days=1)).isoformat())
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.api.post(f"/api/assignments/{response.data['id']}/publish/").status_code, 400)
        q = {'title':'One', 'prompt':'Write a response.', 'marks':10, 'type':'short_answer', 'rubric':'Clear response'}
        self.assertEqual(self.draft(questions=[q, {**q,'title':'Two'}]).status_code, 201)
        self.assertEqual(self.draft(questions=[{**q, 'title':f'Question {i}'} for i in range(11)]).status_code, 400)
        self.assertEqual(self.api.post('/api/ai/generate-assignment/', {'number_of_questions':2}, format='json').status_code, 400)

    def test_upload_imports_one_question_and_rejects_bad_files(self):
        self.as_user(self.trainer)
        response = self.api.post('/api/assignments/import-question/', {'file':SimpleUploadedFile('task.txt', b'Double the input.')})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['prompt'], 'Double the input.')
        response = self.api.post('/api/assignments/import-question/', {'file':SimpleUploadedFile('task.exe', b'bad')})
        self.assertEqual(response.status_code, 400)
        self.as_user(self.sales)
        self.assertEqual(self.api.post('/api/assignments/import-question/', {}).status_code, 400)
        self.as_user(self.student)
        self.assertEqual(self.api.post('/api/assignments/import-question/', {}).status_code, 403)

    def test_course_enrollment_rejects_malformed_ids_without_server_errors(self):
        self.as_user(self.sales)
        for ids in [['not-an-id'], [{}], [None], [True], [1.5]]:
            with self.subTest(ids=ids):
                response = self.api.post(f'/api/courses/{self.course.pk}/enrollments/',
                                         {'student_ids': ids}, format='json')
                self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(CourseEnrollment.objects.exists())

    def test_output_prediction_compares_case_and_internal_spacing(self):
        from assignments.models import Question
        from submissions.models import Submission, QuestionResponse
        from submissions.services import evaluate_response
        assignment = Assignment.objects.create(trainer=self.trainer, course=self.course, title='Predict output')
        question = Question.objects.create(assignment=assignment, type='output_prediction', title='Output',
            prompt='Predict the output.', marks=10, correct_answer=['Hello  World'])
        submission = Submission.objects.create(assignment=assignment, student=self.student, attempt=1,
            expires_at=timezone.now()+timedelta(hours=1))
        response = QuestionResponse(submission=submission, question=question, answer='hello world')
        evaluate_response(response)
        self.assertEqual(response.score, 0)
        self.assertFalse(response.execution['samples'][0]['accepted'])
        response.answer = 'Hello  World\n'
        evaluate_response(response)
        self.assertEqual(response.score, 10)
        self.assertTrue(response.execution['samples'][0]['accepted'])

    def test_student_course_outline_uses_enrollment_without_batch(self):
        other_course = Course.objects.create(trainer=self.other, title='Private course')
        CourseEnrollment.objects.create(student=self.student, course=self.course)
        CourseEnrollment.objects.create(student=self.student, course=other_course, is_active=False)
        self.course.topics.create(title='Course topic')
        self.as_user(self.student)
        self.assertEqual(self.api.get('/api/lms/classroom/').data, [])
        outline = self.api.get('/api/lms/classroom/courses/')
        self.assertEqual(outline.status_code, 200)
        self.assertEqual([course['id'] for course in outline.data], [self.course.id])
        self.assertEqual(outline.data[0]['topics'][0]['title'], 'Course topic')

    def test_admin_settings_and_manager_batch_operations(self):
        self.as_user(self.trainer)
        self.assertEqual(self.api.get('/api/settings/').status_code, 403)
        self.assertEqual(self.api.post('/api/batches/', {}).status_code, 403)
        self.assertEqual(self.api.post(f'/api/batches/{self.batch.pk}/members/', {
            'student_ids': [self.student.pk],
        }).status_code, 403)
        self.as_user(self.sales)
        self.assertEqual(self.api.post(f'/api/batches/{self.batch.pk}/members/', {
            'student_ids': [self.student.pk],
        }, format='json').status_code, 200)
        self.as_user(self.admin)
        settings = self.api.get('/api/settings/')
        self.assertEqual(settings.status_code, 200)
        self.assertEqual(settings.data['organization_name'], 'Digital Brolly')


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class BatchSheetUploadTests(TestCase):
    """The batch Enroll dialog uploads a CSV/XLSX with the template's column names."""

    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_user('admin@test.com', role='admin', name='Admin')
        trainer = User.objects.create_user('trainer@test.com', role='trainer', name='Trainer')
        self.course = Course.objects.create(trainer=trainer, title='Python')
        self.batch = Batch.objects.create(course=self.course, trainer=trainer, title='Morning')
        self.existing = User.objects.create_user('old@test.com', name='Old')
        self.api = APIClient()
        self.api.force_authenticate(self.admin)
        self.path = f'/api/courses/{self.course.pk}/bulk-enroll/'

    def test_template_headers_with_admission_numbers_in_csv_and_xlsx(self):
        from io import BytesIO
        from openpyxl import Workbook
        csv = SimpleUploadedFile('s.csv', ('Name,Email,Phone,Admission Number,Mode,Language,Joined On\n'
                                           'Asha Rao,asha@test.com,+919876543210,DB-001,online,en,2026-08-15\n'
                                           'Old,old@test.com,,DB-002,,,\n').encode())
        response = self.api.post(self.path, {'file': csv, 'batch': self.batch.pk}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual((response.data['created'], response.data['existing']), (1, 1))
        asha = User.objects.get(email='asha@test.com')
        self.assertEqual(asha.admission_number, 'DB-001')
        self.existing.refresh_from_db()
        self.assertEqual(self.existing.admission_number, 'DB-002')
        self.assertEqual(BatchMembership.objects.filter(batch=self.batch, is_active=True).count(), 2)
        self.assertTrue(CourseEnrollment.objects.filter(course=self.course, student=asha).exists())

        book = Workbook()
        book.active.append(['Name', 'Email', 'Admission Number'])
        book.active.append(['Ravi', 'ravi@test.com', 'DB-003'])
        buffer = BytesIO()
        book.save(buffer)
        xlsx = SimpleUploadedFile('s.xlsx', buffer.getvalue())
        response = self.api.post(self.path, {'file': xlsx, 'batch': self.batch.pk}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(BatchMembership.objects.filter(batch=self.batch, student__admission_number='DB-003').exists())

    def test_admission_number_of_another_student_is_rejected(self):
        self.existing.admission_number = 'DB-009'
        self.existing.save()
        csv = SimpleUploadedFile('s.csv', b'name,email,admission_number\nNew,new@test.com,DB-009\n')
        response = self.api.post(self.path, {'file': csv, 'batch': self.batch.pk}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertIn('DB-009', str(response.data))
        self.assertFalse(User.objects.filter(email='new@test.com').exists())

    def admissions(self, content, name='s.csv'):
        upload = SimpleUploadedFile(name, content)
        return self.api.post('/api/finance/admissions/upload/', {'file': upload, 'batch': self.batch.pk, 'batch_only': '1'},
                             format='multipart')

    def test_batch_admissions_sheet_needs_only_name_and_email(self):
        from finance.models import FeePayment, StudentFee
        header = ('Name,Email,Phone,Month,Batch,Reg Fee,Total Amount,Paid,Pending,Payment Date,Payment Mode,Paid to,'
                  'Payment Screenshots,Admission Number\n')
        sheet = (header + 'Asha Rao,asha@test.com,+919876543210,Jan 2027,Morning,5000,35000,15000,25000,2027-01-10,GPay,HDFC,,DB-001\n'
                 'Ravi,ravi@test.com,,,,,,,,,,,,\n').encode()
        response = self.admissions(sheet)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual((response.data['students_created'], response.data['payments']), (2, 1))
        self.assertEqual(BatchMembership.objects.filter(batch=self.batch, is_active=True).count(), 2)
        asha = User.objects.get(email='asha@test.com')
        self.assertEqual(asha.admission_number, 'DB-001')
        self.assertEqual(StudentFee.objects.get(student=asha).amount, 40000)
        self.assertFalse(StudentFee.objects.filter(student__email='ravi@test.com').exists())
        self.assertFalse(FeePayment.objects.filter(student__email='ravi@test.com').exists())
        # Re-uploading the same sheet records nothing new.
        self.assertEqual(self.admissions(sheet).data['payments'], 0)
        self.assertEqual(FeePayment.objects.filter(student=asha).count(), 1)

        minimal = self.admissions(b'Name,Email\nNew,new@test.com\n')
        self.assertEqual(minimal.status_code, 201, minimal.data)

    def test_batch_admissions_sheet_rejects_another_batch(self):
        Batch.objects.create(course=self.course, trainer=self.batch.trainer, title='Evening')
        response = self.admissions(b'Name,Email,Batch\nNew,new@test.com,Evening\n')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Row 2', str(response.data))
        self.assertFalse(User.objects.filter(email='new@test.com').exists())
        response = self.admissions(b'Name,Email,Reg Fee\nNew,new@test.com,5000\n')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Total Amount', str(response.data))
