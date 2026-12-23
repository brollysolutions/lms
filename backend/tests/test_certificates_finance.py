import io
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient

from accounts.models import User
from assignments.models import Assignment
from certificates.models import Certificate
from courses.models import Batch, BatchMembership, Course, CourseEnrollment
from django.db.models import Sum
from finance.models import BatchFee, FeePayment
from submissions.models import Submission


def xlsx(rows, name='upload.xlsx'):
    book = Workbook()
    for row in rows:
        book.active.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return SimpleUploadedFile(name, buffer.getvalue())


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
                   FRONTEND_URL='https://student.digitalbrolly.com')
class BaseCase(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_user('admin@test.com', role='admin', name='Admin')
        self.sales = User.objects.create_user('sales@test.com', role='sales', name='Sales')
        self.trainer = User.objects.create_user('trainer@test.com', role='trainer', name='Trainer')
        self.student = User.objects.create_user('learner@test.com', name='Asha Rao')
        self.course = Course.objects.create(trainer=self.trainer, title='Digital Marketing')
        self.batch = Batch.objects.create(course=self.course, trainer=self.trainer, title='DM Jan 2027')
        self.course.admission_team.add(self.sales)
        CourseEnrollment.objects.create(course=self.course, student=self.student)
        BatchMembership.objects.create(batch=self.batch, student=self.student)
        self.api = APIClient()

    def as_user(self, user):
        self.api.force_authenticate(user)

    def exam_result(self, percentage, released=True):
        exam = Assignment.objects.create(trainer=self.trainer, course=self.course, batch=self.batch, title='Final exam',
                                         status='published', passing_percentage=60, results_released=released)
        return Submission.objects.create(assignment=exam, student=self.student, attempt=1, status='evaluated',
                                         expires_at=timezone.now() + timedelta(hours=1), submitted_at=timezone.now(),
                                         percentage=percentage, score=percentage)


class BulkEnrollTests(BaseCase):
    def test_bulk_enroll_creates_and_enrolls_from_csv_and_xlsx(self):
        path = f'/api/courses/{self.course.pk}/bulk-enroll/'
        self.as_user(self.trainer)
        self.assertEqual(self.api.post(path, {}, format='multipart').status_code, 403)
        self.as_user(self.sales)
        upload = SimpleUploadedFile('s.csv', b'Name,Email,Phone\nNew One,NEW1@test.com,+919876543210\nAsha Rao,learner@test.com,\n')
        response = self.api.post(path, {'file': upload, 'batch': self.batch.pk}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual((response.data['created'], response.data['existing']), (1, 1))
        new = User.objects.get(email='new1@test.com')
        self.assertTrue(CourseEnrollment.objects.filter(course=self.course, student=new, is_active=True).exists())
        self.assertTrue(BatchMembership.objects.filter(batch=self.batch, student=new).exists())

        response = self.api.post(path, {'file': xlsx([['name', 'email'], ['Excel Person', 'excel@test.com']])}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(CourseEnrollment.objects.filter(course=self.course, student__email='excel@test.com').exists())

    def test_bulk_enroll_rejects_staff_emails_and_bad_headers(self):
        self.as_user(self.admin)
        path = f'/api/courses/{self.course.pk}/bulk-enroll/'
        upload = SimpleUploadedFile('s.csv', b'name,email\nTrainer,trainer@test.com\n')
        self.assertEqual(self.api.post(path, {'file': upload}, format='multipart').status_code, 400)
        upload = SimpleUploadedFile('s.csv', b'full_name,email\nX,x@test.com\n')
        self.assertEqual(self.api.post(path, {'file': upload}, format='multipart').status_code, 400)
        self.assertFalse(User.objects.filter(email='x@test.com').exists())


class CertificateTests(BaseCase):
    def test_student_needs_a_released_pass_to_claim(self):
        self.as_user(self.student)
        claim = lambda: self.api.post('/api/certificates/claim/', {'course': self.course.pk}, format='json')
        self.assertEqual(claim().status_code, 400)
        self.exam_result(80, released=False)
        self.assertEqual(claim().status_code, 400)
        self.exam_result(55)
        self.assertEqual(claim().status_code, 400)
        self.assertFalse(self.api.get('/api/certificates/eligibility/').data[0]['eligible'])
        self.exam_result(72)
        self.assertTrue(self.api.get('/api/certificates/eligibility/').data[0]['eligible'])
        response = claim()
        self.assertEqual(response.status_code, 201, response.data)
        number = response.data['number']
        self.assertEqual(response.data['public_url'], f'https://student.digitalbrolly.com/certificates/{number}')
        self.assertEqual(claim().status_code, 400)  # one active certificate per course

        self.api.force_authenticate(None)
        public = self.api.get(f'/api/public/certificates/{number.lower()}/')
        self.assertEqual(public.status_code, 200)
        self.assertEqual(public.data['student_name'], 'Asha Rao')
        self.assertNotIn('score', public.data)
        pdf = self.api.get(f'/api/public/certificates/{number}/pdf/')
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(b''.join(pdf.streaming_content).startswith(b'%PDF'))
        self.assertEqual(self.api.get('/api/public/certificates/DB2026-NOTREAL/').status_code, 404)

    def test_staff_can_issue_without_exam_and_admin_can_revoke(self):
        self.as_user(self.trainer)
        self.assertEqual(self.api.post('/api/certificates/', {'student': self.student.pk, 'course': self.course.pk}, format='json').status_code, 403)
        self.as_user(self.sales)
        response = self.api.post('/api/certificates/', {'student': self.student.pk, 'course': self.course.pk, 'note': 'Approved'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['issue_type'], 'manual')
        self.assertEqual(self.api.post(f"/api/certificates/{response.data['id']}/revoke/", {'reason': 'x'}, format='json').status_code, 403)
        self.as_user(self.admin)
        self.assertEqual(self.api.post(f"/api/certificates/{response.data['id']}/revoke/", {'reason': 'Issued in error'}, format='json').status_code, 200)
        self.api.force_authenticate(None)
        self.assertFalse(self.api.get(f"/api/public/certificates/{response.data['number']}/").data['is_valid'])
        # A new certificate can be issued after revocation.
        self.as_user(self.admin)
        self.assertEqual(self.api.post('/api/certificates/', {'student': self.student.pk, 'course': self.course.pk}, format='json').status_code, 201)
        self.as_user(self.student)
        self.assertEqual(len(self.api.get('/api/certificates/').data), 2)

    def test_staff_cannot_issue_for_unenrolled_student(self):
        other = Course.objects.create(trainer=self.trainer, title='Other')
        self.as_user(self.admin)
        self.assertEqual(self.api.post('/api/certificates/', {'student': self.student.pk, 'course': other.pk}, format='json').status_code, 400)


class FinanceTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.second = User.objects.create_user('ravi@test.com', name='Ravi Kumar')
        BatchMembership.objects.create(batch=self.batch, student=self.second)
        BatchFee.objects.create(batch=self.batch, amount=Decimal('30000'))

    def test_permissions(self):
        for user in (self.student, self.trainer):
            self.as_user(user)
            self.assertEqual(self.api.get('/api/finance/dashboard/').status_code, 403)
            self.assertEqual(self.api.get('/api/finance/reports/batch-summary/').status_code, 403)

    def test_upload_updates_dashboard_and_skips_duplicate_references(self):
        self.as_user(self.sales)
        csv = (b'email,amount,paid_on,method,reference\n'
               b'learner@test.com,"10,000",23-12-2026,UPI,UTR1\n'
               b'ravi@test.com,30000,2026-12-20,NEFT,UTR2\n')
        response = self.api.post('/api/finance/payments/upload/', {'file': SimpleUploadedFile('p.csv', csv)}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['created'], 2)
        again = self.api.post('/api/finance/payments/upload/',
                              {'file': xlsx([['Email', 'Amount', 'Date', 'Mode', 'UTR'], ['learner@test.com', 5000, '2026-12-24', 'cash', 'UTR1'],
                                             ['learner@test.com', 5000, '2026-12-24', 'cash', 'UTR3']])}, format='multipart')
        self.assertEqual(again.status_code, 201, again.data)
        self.assertEqual((again.data['created'], again.data['skipped']), (1, 1))
        self.assertEqual(FeePayment.objects.get(reference='UTR2').method, 'bank')

        data = self.api.get('/api/finance/dashboard/').data
        self.assertEqual(data['kpis']['received'], 45000.0)
        self.assertEqual(data['kpis']['billed'], 60000.0)
        self.assertEqual(data['kpis']['pending'], 15000.0)
        row = data['batches'][0]
        self.assertEqual((row['received'], row['pending'], row['collection_rate']), (45000.0, 15000.0, 75.0))

    def test_upload_is_atomic_and_reports_row_errors(self):
        self.as_user(self.admin)
        csv = b'email,amount\nlearner@test.com,100\nnobody@test.com,100\n'
        response = self.api.post('/api/finance/payments/upload/', {'file': SimpleUploadedFile('p.csv', csv)}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Row 3', str(response.data))
        self.assertFalse(FeePayment.objects.exists())

    def test_manual_payment_fee_override_and_reports(self):
        self.as_user(self.admin)
        response = self.api.post('/api/finance/payments/', {'batch': self.batch.pk, 'student': self.student.pk, 'amount': '12000',
                                                            'paid_on': '2026-12-01', 'method': 'card', 'reference': 'R-1'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.api.post(f'/api/finance/batches/{self.batch.pk}/student-fee/',
                                       {'student': self.second.pk, 'fee': '20000'}, format='json').status_code, 204)
        ledger = self.api.get(f'/api/finance/batches/{self.batch.pk}/').data
        dues = {row['email']: row for row in ledger['students']}
        self.assertEqual(dues['learner@test.com']['pending'], 18000.0)
        self.assertEqual(dues['ravi@test.com']['fee'], 20000.0)
        self.assertEqual(ledger['batch']['billed'], 50000.0)

        preview = self.api.get('/api/finance/reports/student-dues/').data
        self.assertEqual(preview['rows'][0][1], 'Ravi Kumar')
        workbook = self.api.get('/api/finance/reports/batch-summary/?format=xlsx')
        sheet = load_workbook(io.BytesIO(workbook.content)).active
        self.assertEqual(sheet['A2'].value, 'DM Jan 2027')
        self.assertEqual(sheet['I2'].value, 12000)
        gst = self.api.get('/api/finance/reports/gst-summary/').data
        self.assertEqual(gst['rows'][0][1:3], [12000.0, 10169.49])
        self.assertEqual(self.api.get('/api/finance/reports/payment-register/?format=pdf')['Content-Type'], 'application/pdf')
        self.assertEqual(self.api.get('/api/finance/reports/payment-register/?format=csv').status_code, 200)

    def test_dashboard_includes_batch_performance(self):
        self.exam_result(80)
        self.as_user(self.admin)
        row = self.api.get('/api/finance/dashboard/', {'batch': self.batch.pk}).data['batches'][0]
        self.assertEqual((row['average_score'], row['pass_rate'], row['assessed_students']), (80.0, 100.0, 1))


def png_bytes(size=(40, 20), mode='RGBA'):
    from PIL import Image
    buffer = io.BytesIO()
    Image.new(mode, size, (200, 30, 30, 255) if mode == 'RGBA' else (200, 30, 30)).save(buffer, 'PNG')
    return buffer.getvalue()


class CertificateTemplateTests(BaseCase):
    def test_per_course_template_with_images_and_reset(self):
        from datetime import date
        from certificates.models import CertificateTemplate
        from certificates.services import certificate_lines
        self.as_user(self.sales)
        self.assertEqual(self.api.get('/api/certificates/templates/default/').status_code, 200)
        self.assertEqual(self.api.put('/api/certificates/templates/default/', {'heading': 'X'}).status_code, 403)
        self.as_user(self.trainer)
        self.assertEqual(self.api.get('/api/certificates/templates/default/').status_code, 403)

        self.as_user(self.admin)
        default = self.api.put('/api/certificates/templates/default/', {
            'signatory': 'Managing Director', 'signature': SimpleUploadedFile('sig.png', png_bytes()),
        }, format='multipart')
        self.assertEqual(default.status_code, 200, default.data)
        self.assertTrue(default.data['has_signature'])
        path = f'/api/certificates/templates/{self.course.pk}/'
        self.assertTrue(self.api.get(path).data['inherited'])
        response = self.api.put(path, {'line1': 'Completed the {course} Internship', 'accent_color': '#1e88e5',
                                       'stamp': SimpleUploadedFile('stamp.png', png_bytes((60, 60)))}, format='multipart')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['accent_color'], '#1E88E5')
        self.assertTrue(response.data['has_signature'])  # copied from the default design
        self.assertEqual(response.data['signatory'], 'Managing Director')
        bad = self.api.put(path, {'logo': SimpleUploadedFile('x.png', b'not an image')}, format='multipart')
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.api.put(path, {'accent_color': 'red'}, format='multipart').status_code, 400)
        preview = self.api.get(path + 'preview/')
        self.assertEqual(preview['Content-Type'], 'image/png')
        self.assertTrue(preview.content.startswith(b'\x89PNG'))

        self.batch.starts_at, self.batch.ends_at = date(2026, 8, 1), date(2026, 11, 15)
        self.batch.save()
        BatchMembership.objects.filter(batch=self.batch, student=self.student).update(joined_on=date(2026, 8, 15))
        certificate = self.api.post('/api/certificates/', {'student': self.student.pk, 'course': self.course.pk}, format='json').data
        record = Certificate.objects.get(pk=certificate['id'])
        line1, line2 = certificate_lines(CertificateTemplate.for_course(self.course), record, 'Digital Brolly')
        self.assertEqual(line1, 'Completed the Digital Marketing Internship')
        self.assertEqual(line2, 'from 15-08-2026 to 15-11-2026 at Digital Brolly')
        self.api.force_authenticate(None)
        image = self.api.get(f"/api/public/certificates/{certificate['number']}/image/")
        self.assertTrue(image.content.startswith(b'\x89PNG'))

        self.as_user(self.admin)
        self.assertEqual(self.api.delete(path).status_code, 204)
        self.assertTrue(self.api.get(path).data['inherited'])

    def test_course_suffix_and_missing_dates(self):
        from certificates.models import CertificateTemplate
        from certificates.services import certificate_lines
        record = Certificate(student_name='A', course_title='Python Course', issued_at=timezone.now())
        self.assertEqual(certificate_lines(CertificateTemplate(), record, 'Digital Brolly'),
                         ('Successfully completed the Python Course', 'at Digital Brolly'))


class JoinDateTests(BaseCase):
    def test_certificate_duration_starts_on_join_date_and_is_snapshotted(self):
        from datetime import date
        self.batch.starts_at, self.batch.ends_at = date(2026, 7, 1), date(2026, 11, 15)
        self.batch.save()
        self.as_user(self.sales)
        path = f'/api/batches/{self.batch.pk}/members/{self.student.pk}/'
        self.assertEqual(self.api.patch(path, {'joined_on': '20-08-2026'}, format='json').status_code, 200)
        self.assertEqual(self.api.get(f'/api/batches/{self.batch.pk}/members/').data[0]['joined_on'], date(2026, 8, 20))
        self.as_user(self.trainer)
        self.assertEqual(self.api.patch(path, {'joined_on': '2026-08-01'}, format='json').status_code, 403)

        self.exam_result(75)
        self.as_user(self.student)
        number = self.api.post('/api/certificates/claim/', {'course': self.course.pk}, format='json').data['number']
        record = Certificate.objects.get(number=number)
        self.assertEqual((record.course_start, record.course_end), (date(2026, 8, 20), date(2026, 11, 15)))
        # Later roster edits do not change an issued certificate.
        BatchMembership.objects.filter(batch=self.batch, student=self.student).update(joined_on=date(2026, 9, 1))
        record.refresh_from_db()
        self.assertEqual(record.course_start, date(2026, 8, 20))

    def test_join_after_batch_end_uses_issue_date_and_staff_can_override(self):
        from datetime import date
        self.batch.ends_at = date(2026, 1, 31)
        self.batch.save()
        BatchMembership.objects.filter(batch=self.batch, student=self.student).update(joined_on=date(2026, 3, 1))
        self.as_user(self.admin)
        data = self.api.post('/api/certificates/', {'student': self.student.pk, 'course': self.course.pk}, format='json').data
        self.assertEqual(data['course_start'], date(2026, 3, 1))
        self.assertEqual(data['course_end'], timezone.localdate())
        self.api.post(f"/api/certificates/{data['id']}/revoke/", {'reason': 'redo'}, format='json')
        bad = self.api.post('/api/certificates/', {'student': self.student.pk, 'course': self.course.pk,
                                                   'course_start': '2026-05-01', 'course_end': '2026-04-01'}, format='json')
        self.assertEqual(bad.status_code, 400)
        data = self.api.post('/api/certificates/', {'student': self.student.pk, 'course': self.course.pk,
                                                    'course_start': '2026-02-01', 'course_end': '2026-05-01'}, format='json').data
        self.assertEqual((data['course_start'], data['course_end']), (date(2026, 2, 1), date(2026, 5, 1)))

    def test_enrollment_and_bulk_upload_set_join_dates(self):
        from datetime import date
        other = User.objects.create_user('other@test.com', name='Other')
        self.as_user(self.admin)
        self.api.post(f'/api/batches/{self.batch.pk}/members/', {'student_ids': [other.pk], 'joined_on': '2026-09-05'}, format='json')
        self.assertEqual(BatchMembership.objects.get(student=other).joined_on, date(2026, 9, 5))
        upload = SimpleUploadedFile('s.csv', b'name,email,joined_on\nNew,new9@test.com,10-09-2026\nAsha Rao,learner@test.com,\n')
        response = self.api.post(f'/api/courses/{self.course.pk}/bulk-enroll/',
                                 {'file': upload, 'batch': self.batch.pk, 'joined_on': '2026-09-01'}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(BatchMembership.objects.get(student__email='new9@test.com').joined_on, date(2026, 9, 10))
        self.assertEqual(BatchMembership.objects.get(student=self.student).joined_on, date(2026, 9, 1))
        upload = SimpleUploadedFile('s.csv', b'name,email,joined_on\nNew,new10@test.com,someday\n')
        bad = self.api.post(f'/api/courses/{self.course.pk}/bulk-enroll/', {'file': upload, 'batch': self.batch.pk}, format='multipart')
        self.assertEqual(bad.status_code, 400)
        self.assertIn('Row 2', str(bad.data))


class BatchIssueTests(BaseCase):
    def test_candidates_and_bulk_issue_for_a_batch(self):
        from datetime import date
        second = User.objects.create_user('second@test.com', name='Second')
        outsider = User.objects.create_user('outsider@test.com', name='Outsider')
        CourseEnrollment.objects.create(course=self.course, student=second)
        CourseEnrollment.objects.create(course=self.course, student=outsider)
        BatchMembership.objects.create(batch=self.batch, student=second, joined_on=date(2026, 9, 1))
        self.batch.ends_at = date(2026, 11, 30)
        self.batch.save()
        self.exam_result(80)
        other_course = Course.objects.create(trainer=self.trainer, title='Other')
        other_batch = Batch.objects.create(course=other_course, trainer=self.trainer, title='Other batch')

        self.as_user(self.trainer)
        self.assertEqual(self.api.get('/api/certificates/candidates/', {'course': self.course.pk}).status_code, 403)
        self.as_user(self.sales)
        self.assertEqual(self.api.get('/api/certificates/candidates/', {'course': self.course.pk, 'batch': other_batch.pk}).status_code, 404)
        rows = self.api.get('/api/certificates/candidates/', {'course': self.course.pk, 'batch': self.batch.pk}).data
        self.assertEqual([row['name'] for row in rows], ['Asha Rao', 'Second'])
        self.assertTrue(rows[0]['passed'])
        self.assertEqual(rows[1]['course_start'], date(2026, 9, 1))
        self.assertEqual(len(self.api.get('/api/certificates/candidates/', {'course': self.course.pk}).data), 3)

        bad = self.api.post('/api/certificates/bulk/', {'course': self.course.pk, 'batch': self.batch.pk,
                                                        'students': [outsider.pk]}, format='json')
        self.assertEqual(bad.status_code, 400)
        response = self.api.post('/api/certificates/bulk/', {'course': self.course.pk, 'batch': self.batch.pk,
                                                             'students': [self.student.pk, second.pk], 'note': 'Batch completion'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        issued = {row['student_name']: row for row in response.data['issued']}
        self.assertEqual(issued['Asha Rao']['issue_type'], 'exam')
        self.assertEqual(issued['Second']['issue_type'], 'manual')
        self.assertEqual((issued['Second']['course_start'], issued['Second']['course_end']), (date(2026, 9, 1), date(2026, 11, 30)))
        again = self.api.post('/api/certificates/bulk/', {'course': self.course.pk, 'batch': self.batch.pk,
                                                          'students': [self.student.pk, second.pk]}, format='json')
        self.assertEqual(again.status_code, 200)
        self.assertEqual((len(again.data['issued']), len(again.data['skipped'])), (0, 2))
        rows = self.api.get('/api/certificates/candidates/', {'course': self.course.pk, 'batch': self.batch.pk}).data
        self.assertTrue(all(row['certificate'] for row in rows))


class AdmissionTeamScopeTests(BaseCase):
    """Several Admission Team members, each handling their own courses."""

    def setUp(self):
        super().setUp()
        self.sales2 = User.objects.create_user('sales2@test.com', role='sales', name='Sales Two')
        self.course2 = Course.objects.create(trainer=self.trainer, title='Data Analytics')
        self.batch2 = Batch.objects.create(course=self.course2, trainer=self.trainer, title='DA Morning')
        self.course2.admission_team.add(self.sales2)
        self.student2 = User.objects.create_user('learner2@test.com', name='Ravi')
        CourseEnrollment.objects.create(course=self.course2, student=self.student2)
        BatchMembership.objects.create(batch=self.batch2, student=self.student2)
        self.lead = User.objects.create_user('lead@test.com', name='New Lead')  # not enrolled anywhere yet
        BatchFee.objects.create(batch=self.batch, amount=Decimal('1000'))
        BatchFee.objects.create(batch=self.batch2, amount=Decimal('2000'))

    def ids(self, path, key='id'):
        data = self.api.get(path).data
        return {row[key] for row in data.get('results', data)} if isinstance(data, dict) else {row[key] for row in data}

    def test_each_sales_person_sees_only_their_courses(self):
        self.as_user(self.sales)
        self.assertEqual(self.ids('/api/courses/'), {self.course.pk})
        self.assertEqual(self.ids('/api/batches/'), {self.batch.pk})
        self.assertEqual(self.ids('/api/admin/students/'), {self.student.pk, self.lead.pk})
        self.assertEqual(self.api.get(f'/api/courses/{self.course2.pk}/').status_code, 404)
        self.assertEqual(self.api.get(f'/api/finance/batches/{self.batch2.pk}/').status_code, 404)
        self.assertEqual(self.api.get('/api/finance/dashboard/').data['kpis']['billed'], 1000.0)
        self.assertEqual(self.api.get('/api/certificates/candidates/', {'course': self.course2.pk}).status_code, 404)
        self.assertEqual(self.api.post('/api/finance/payments/', {'batch': self.batch2.pk, 'student': self.student2.pk, 'amount': '10',
                                                                  'paid_on': '2026-12-01', 'method': 'upi'}, format='json').status_code, 400)
        self.as_user(self.sales2)
        self.assertEqual(self.ids('/api/courses/'), {self.course2.pk})
        self.assertEqual(self.api.get('/api/finance/dashboard/').data['kpis']['billed'], 2000.0)
        # Enrolling the new lead puts them in this person's course; the first sales person no longer sees them.
        self.assertEqual(self.api.post(f'/api/batches/{self.batch2.pk}/members/', {'student_ids': [self.lead.pk]}, format='json').status_code, 200)
        self.as_user(self.sales)
        self.assertNotIn(self.lead.pk, self.ids('/api/admin/students/'))
        self.as_user(self.admin)
        self.assertEqual(self.api.get('/api/finance/dashboard/').data['kpis']['billed'], 5000.0)

    def test_admin_assigns_courses_and_sales_created_courses_are_theirs(self):
        self.as_user(self.sales)
        self.assertEqual(self.api.patch(f'/api/courses/{self.course.pk}/', {'admission_team': [self.sales2.pk]}, format='json').status_code, 400)
        # Sales accounts cannot see other Admission Team members at all.
        self.assertEqual(self.api.patch(f'/api/staff/{self.sales2.pk}/', {'courses': [self.course.pk]}, format='json').status_code, 404)
        created = self.api.post('/api/courses/', {'title': 'SEO', 'trainer': self.trainer.pk}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data['admission_team'], [self.sales.pk])

        self.as_user(self.admin)
        response = self.api.patch(f'/api/staff/{self.sales2.pk}/', {'courses': [self.course.pk, self.course2.pk]}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(set(response.data['course_titles']), {'Digital Marketing', 'Data Analytics'})
        self.assertEqual(self.api.patch(f'/api/staff/{self.trainer.pk}/', {'courses': [self.course.pk]}, format='json').status_code, 400)
        response = self.api.patch(f'/api/courses/{self.course2.pk}/', {'admission_team': [self.sales.pk, self.sales2.pk]}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.as_user(self.sales)
        self.assertEqual(self.ids('/api/courses/'), {self.course.pk, self.course2.pk, created.data['id']})
        # A form update without the field leaves the team unchanged.
        self.as_user(self.admin)
        self.api.patch(f'/api/courses/{self.course2.pk}/', {'description': 'x'})
        self.assertEqual(self.course2.admission_team.count(), 2)


class AdmissionsSheetTests(BaseCase):
    HEADERS = ['Name', 'Email', 'Phone', 'Month', 'Batch', 'Reg Fee', 'Total Amount', 'Paid', 'Pending',
               'Payment Date', 'Payment Mode', 'Paid to', 'Payment Screenshots', 'Admission Number']

    def upload(self, rows, user=None):
        self.as_user(user or self.sales)
        return self.api.post('/api/finance/admissions/upload/', {'file': xlsx([self.HEADERS, *rows], 'admissions.xlsx')},
                             format='multipart')

    def test_sheet_creates_students_fees_and_payments_and_reupload_is_safe(self):
        from datetime import date
        rows = [
            ['Kiran Kumar', 'KIRAN@test.com', '+919876543210', 'Dec 2026', 'DM Jan 2027', 5000, 35000, 15000, 25000,
             '', 'GPay', 'HDFC current a/c', 'https://drive.google.com/file/d/abc', 'DB-001'],
            ['Asha Rao', 'learner@test.com', '', 'November', 'DM Jan 2027', '5,000', '35,000', '40,000', 0,
             '05-11-2026', 'Bank Transfer', 'Lokesh', '', 'DB-002'],
        ]
        response = self.upload(rows)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual((response.data['students_created'], response.data['payments'], response.data['amount']), (1, 2, 55000.0))
        self.assertEqual(response.data['warnings'], [])
        kiran = User.objects.get(email='kiran@test.com')
        self.assertEqual((kiran.admission_number, kiran.phone), ('DB-001', '+919876543210'))
        self.assertTrue(BatchMembership.objects.filter(batch=self.batch, student=kiran).exists())
        self.assertTrue(CourseEnrollment.objects.filter(course=self.course, student=kiran).exists())
        fee = kiran.fees.get(batch=self.batch)
        self.assertEqual((fee.amount, fee.registration_fee), (Decimal('40000'), Decimal('5000')))
        payment = FeePayment.objects.get(student=kiran)
        self.assertEqual((payment.amount, payment.paid_on, payment.method, payment.paid_to),
                         (Decimal('15000'), date(2026, 12, 1), 'upi', 'HDFC current a/c'))
        self.assertEqual(payment.screenshot_url, 'https://drive.google.com/file/d/abc')
        self.assertEqual(FeePayment.objects.get(student=self.student).paid_on, date(2026, 11, 5))

        # Same sheet again: nothing new. Then Kiran pays 10,000 more in January.
        again = self.upload(rows)
        self.assertEqual((again.data['payments'], again.data['unchanged']), (0, 2))
        rows[0][3], rows[0][7], rows[0][8] = 'Jan 2027', 25000, 15000
        later = self.upload(rows)
        self.assertEqual((later.data['payments'], later.data['amount']), (1, 10000.0))
        self.assertEqual(FeePayment.objects.filter(student=kiran).aggregate(total=Sum('amount'))['total'], Decimal('25000'))
        self.assertEqual(FeePayment.objects.filter(student=kiran).latest('paid_on').paid_on, date(2027, 1, 1))
        ledger = {row['email']: row for row in self.api.get(f'/api/finance/batches/{self.batch.pk}/').data['students']}
        self.assertEqual((ledger['kiran@test.com']['pending'], ledger['kiran@test.com']['registration_fee']), (15000.0, 5000.0))
        self.assertEqual(ledger['learner@test.com']['status'], 'paid')

    def test_errors_are_listed_per_row_and_nothing_is_imported(self):
        User.objects.create_user('other@test.com', name='Other', admission_number='DB-009')
        response = self.upload([
            ['A', 'a@test.com', '', 'Smarch', 'DM Jan 2027', 0, 100, 10, '', '', 'UPI', '', '', ''],
            ['B', 'b@test.com', '', '', 'No such batch', 0, 100, 10, '', '', '', '', '', ''],
            ['C', 'c@test.com', '', '', 'DM Jan 2027', 0, 100, 10, '', '', '', '', 'not a link', ''],
            ['D', 'd@test.com', '', '', 'DM Jan 2027', 0, 100, 10, '', '', '', '', '', 'DB-009'],
            ['E', 'trainer@test.com', '', '', 'DM Jan 2027', 0, 100, 10, '', '', '', '', '', ''],
        ])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(response.data['errors']), 5)
        self.assertTrue(all(error.startswith(f'Row {n}:') for n, error in zip(range(2, 7), response.data['errors'])))
        self.assertFalse(User.objects.filter(email__in=['a@test.com', 'b@test.com']).exists())
        self.assertFalse(FeePayment.objects.exists())

    def test_warnings_and_scope(self):
        FeePayment.objects.create(batch=self.batch, student=self.student, amount=Decimal('20000'), paid_on='2026-10-01')
        response = self.upload([['Asha Rao', 'learner@test.com', '', '', 'DM Jan 2027', 0, 35000, 10000, 999,
                                 '', 'Cheque', '', '', '']])
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['payments'], 0)
        self.assertEqual(len(response.data['warnings']), 2)  # Paid went down; Pending disagrees
        sales2 = User.objects.create_user('sales2@test.com', role='sales', name='Sales Two')
        denied = self.upload([['Asha Rao', 'learner@test.com', '', '', 'DM Jan 2027', 0, 35000, 30000, '', '', '', '', '', '']], sales2)
        self.assertEqual(denied.status_code, 400)
        self.assertIn('was not found among your batches', str(denied.data))


class BranchTests(BaseCase):
    def test_branch_wise_dashboard_staff_counts_and_report(self):
        from datetime import date
        from courses.models import Branch
        self.as_user(self.sales)
        self.assertEqual(self.api.post('/api/branches/', {'name': 'Ameerpet'}, format='json').status_code, 403)
        self.as_user(self.admin)
        ameerpet = self.api.post('/api/branches/', {'name': 'Ameerpet', 'city': 'Hyderabad'}, format='json').data
        kphb = self.api.post('/api/branches/', {'name': 'KPHB', 'city': 'Hyderabad'}, format='json').data
        self.assertEqual(self.api.post('/api/branches/', {'name': 'ameerpet'}, format='json').status_code, 400)
        self.assertEqual(self.api.patch(f'/api/batches/{self.batch.pk}/', {'branch': ameerpet['id']}, format='json').status_code, 200)
        other = Batch.objects.create(course=self.course, trainer=self.trainer, title='DM KPHB', branch_id=kphb['id'])
        late = User.objects.create_user('late@test.com', name='Late')
        BatchMembership.objects.create(batch=other, student=late, joined_on=date.today())
        BatchFee.objects.create(batch=self.batch, amount=Decimal('30000'))
        BatchFee.objects.create(batch=other, amount=Decimal('20000'))
        FeePayment.objects.create(batch=self.batch, student=self.student, amount=Decimal('10000'), paid_on='2026-12-01')
        sales2 = User.objects.create_user('sales2@test.com', role='sales', name='Sales Two')
        for member, branch in [(self.sales, ameerpet), (sales2, ameerpet), (self.trainer, kphb)]:
            response = self.api.patch(f'/api/staff/{member.pk}/', {'branch': branch['id']}, format='json')
            self.assertEqual(response.status_code, 200, response.data)
        branches = {row['name']: row for row in self.api.get('/api/branches/').data}
        self.assertEqual((branches['Ameerpet']['sales_count'], branches['KPHB']['batch_count']), (2, 1))

        data = self.api.get('/api/finance/dashboard/').data
        rows = {row['name']: row for row in data['branches']}
        self.assertEqual((rows['Ameerpet']['sales_team'], rows['Ameerpet']['received'], rows['Ameerpet']['pending']), (2, 10000.0, 20000.0))
        self.assertEqual((rows['KPHB']['trainers'], rows['KPHB']['students'], rows['KPHB']['admissions_this_month']), (1, 1, 1))
        only = self.api.get('/api/finance/dashboard/', {'branch': kphb['id']}).data
        self.assertEqual((only['kpis']['billed'], [row['title'] for row in only['batches']]), (20000.0, ['DM KPHB']))
        report = self.api.get('/api/finance/reports/branch-summary/').data
        self.assertEqual(report['headers'][:3], ['Branch', 'Admission Team', 'Trainers'])
        self.assertEqual({row[0] for row in report['rows']}, {'Ameerpet', 'KPHB'})

        self.as_user(self.sales)
        self.assertEqual(self.api.patch(f'/api/staff/{self.trainer.pk}/', {'branch': ameerpet['id']}, format='json').status_code, 400)


class BranchHeadTests(BaseCase):
    def setUp(self):
        super().setUp()
        from courses.models import Branch
        self.ameerpet = Branch.objects.create(name='Ameerpet')
        self.kphb = Branch.objects.create(name='KPHB')
        self.python = Course.objects.create(trainer=self.trainer, title='Python Full Stack')
        self.batch.branch = self.ameerpet
        self.batch.save()
        self.python_batch = Batch.objects.create(course=self.python, trainer=self.trainer, title='PY Ameerpet', branch=self.ameerpet)
        self.kphb_batch = Batch.objects.create(course=self.python, trainer=self.trainer, title='PY KPHB', branch=self.kphb)
        self.local = User.objects.create_user('local@test.com', name='Local')
        self.far = User.objects.create_user('far@test.com', name='Far')
        BatchMembership.objects.create(batch=self.python_batch, student=self.local)
        BatchMembership.objects.create(batch=self.kphb_batch, student=self.far)
        self.head = User.objects.create_user('head@test.com', role='sales', name='Head', password='HeadPass#2026')

    def test_admin_makes_branch_head_who_sees_only_their_branch(self):
        self.local.refresh_from_db()
        self.assertEqual(self.local.branch, self.ameerpet)  # joining a branch batch sets the student's branch
        self.as_user(self.head)
        self.assertEqual(self.api.get('/api/finance/dashboard/').data['kpis']['students'], 0)
        self.assertEqual(self.api.patch(f'/api/branches/{self.ameerpet.pk}/', {'head': self.head.pk}, format='json').status_code, 403)

        self.as_user(self.admin)
        response = self.api.patch(f'/api/branches/{self.ameerpet.pk}/', {'head': self.head.pk}, format='json')
        self.assertEqual((response.status_code, response.data['head_email']), (200, 'head@test.com'))
        self.head = User.objects.get(pk=self.head.pk)
        self.assertEqual(self.head.branch, self.ameerpet)
        self.assertEqual(self.api.patch(f'/api/branches/{self.kphb.pk}/', {'head': self.trainer.pk}, format='json').status_code, 400)

        # The head signs in with their own email and password.
        login = APIClient().post('/api/auth/login/', {'email': 'head@test.com', 'password': 'HeadPass#2026'}, format='json')
        self.assertEqual(login.status_code, 200, login.data)
        self.as_user(self.head)
        self.assertEqual(self.api.get('/api/auth/profile/').data['head_of'], [{'id': self.ameerpet.pk, 'name': 'Ameerpet'}])
        data = self.api.get('/api/finance/dashboard/').data
        self.assertEqual({row['title'] for row in data['batches']}, {'DM Jan 2027', 'PY Ameerpet'})
        self.assertEqual([row['name'] for row in data['filters']['branches']], ['Ameerpet'])
        students = {row['email'] for row in self.api.get('/api/admin/students/').data['results']}
        self.assertIn('local@test.com', students)
        self.assertNotIn('far@test.com', students)
        self.assertEqual([row['name'] for row in self.api.get('/api/branches/').data], ['Ameerpet'])

        # New students the head adds belong to the branch; batches they create run there.
        created = self.api.post('/api/admin/students/', {'name': 'New', 'email': 'new@test.com'}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(User.objects.get(email='new@test.com').branch, self.ameerpet)
        batch = self.api.post('/api/batches/', {'title': 'PY Feb', 'course': self.python.pk, 'trainer': self.trainer.pk}, format='json')
        self.assertEqual((batch.status_code, batch.data['branch']), (201, self.ameerpet.pk))
        moved = self.api.post('/api/batches/', {'title': 'PY KPHB 2', 'course': self.python.pk, 'trainer': self.trainer.pk,
                                                'branch': self.kphb.pk}, format='json')
        self.assertEqual(moved.status_code, 400)
        self.assertEqual(self.api.patch(f'/api/admin/students/{self.local.pk}/', {'branch': self.kphb.pk}, format='json').status_code, 400)


class BranchStudentUploadTests(BranchHeadTests):
    def test_bulk_add_students_to_branch_and_download_columns(self):
        self.ameerpet.head = self.head
        self.ameerpet.save()
        head = User.objects.get(pk=self.head.pk)
        self.as_user(head)
        path = f'/api/branches/{self.ameerpet.pk}/students/upload/'
        bad = self.api.post(path, {'file': xlsx([
            ['Name', 'Email', 'Phone', 'Admission Number', 'Course', 'Batch', 'Joined On'],
            ['Ravi', 'ravi@test.com', '', '', '', 'PY KPHB', ''],
            ['Sita', 'sita@test.com', '', '', 'Python Full Stack', 'DM Jan 2027', ''],
        ])}, format='multipart')
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(len(bad.data['errors']), 2)
        self.assertFalse(User.objects.filter(email='ravi@test.com').exists())

        good = self.api.post(path, {'file': xlsx([
            ['Name', 'Email', 'Phone', 'Admission Number', 'Course', 'Batch', 'Joined On'],
            ['Ravi', 'ravi@test.com', '+919800000001', 'DB-100', '', 'PY Ameerpet', '15-01-2027'],
            ['Sita', 'sita@test.com', '', '', 'Python Full Stack', '', ''],
            ['Local', 'local@test.com', '', 'DB-101', '', '', ''],
        ])}, format='multipart')
        self.assertEqual(good.status_code, 201, good.data)
        self.assertEqual((good.data['created'], good.data['updated'], good.data['enrolled']), (2, 1, 1))
        other = self.api.post(path, {'file': xlsx([['Name', 'Email'], ['Far', 'far@test.com']])}, format='multipart')
        self.assertIn('another branch', other.data['errors'][0])
        ravi = User.objects.get(email='ravi@test.com')
        self.assertEqual((ravi.branch, ravi.admission_number), (self.ameerpet, 'DB-100'))
        self.assertEqual(str(BatchMembership.objects.get(student=ravi).joined_on), '2027-01-15')
        self.assertTrue(CourseEnrollment.objects.filter(student__email='sita@test.com', course=self.python).exists())
        self.assertEqual(User.objects.get(email='far@test.com').branch, self.kphb)
        self.as_user(self.admin)
        moved = self.api.post(path, {'file': xlsx([['Name', 'Email'], ['Far', 'far@test.com']])}, format='multipart')
        self.assertEqual((moved.status_code, User.objects.get(email='far@test.com').branch), (201, self.ameerpet))
        self.as_user(head)

        data = self.api.get(f'/api/branches/{self.ameerpet.pk}/students/').data
        self.assertEqual(data['headers'][:3], ['Admission Number', 'Name', 'Email'])
        emails = {row[2] for row in data['rows']}
        self.assertTrue({'ravi@test.com', 'sita@test.com', 'local@test.com'} <= emails)
        response = self.api.get(f'/api/branches/{self.ameerpet.pk}/students/', {'format': 'xlsx'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.api.get(f'/api/branches/{self.kphb.pk}/students/').status_code, 404)
        self.as_user(self.sales)
        self.assertEqual(self.api.get(f'/api/branches/{self.ameerpet.pk}/students/').status_code, 403)

    def test_admissions_sheet_branch_column_picks_the_branch_batch(self):
        Batch.objects.create(course=self.python, trainer=self.trainer, title='PY Jan', branch=self.ameerpet)
        kphb_jan = Batch.objects.create(course=self.python, trainer=self.trainer, title='PY Jan', branch=self.kphb)
        self.as_user(self.admin)
        headers = ['Name', 'Email', 'Branch', 'Batch', 'Total Amount', 'Paid']
        response = self.api.post('/api/finance/admissions/upload/', {'file': xlsx([
            headers, ['Kiran', 'kiran@test.com', 'KPHB', 'PY Jan', '30000', '10000']])}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        kiran = User.objects.get(email='kiran@test.com')
        self.assertTrue(BatchMembership.objects.filter(student=kiran, batch=kphb_jan).exists())
        self.assertEqual(kiran.branch, self.kphb)
        wrong = self.api.post('/api/finance/admissions/upload/', {'file': xlsx([
            headers, ['Mani', 'mani@test.com', 'KPHB', 'DM Jan 2027', '30000', '0']])}, format='multipart')
        self.assertEqual(wrong.status_code, 400)
        scoped = self.api.post('/api/finance/admissions/upload/', {'branch': self.ameerpet.pk, 'file': xlsx([
            headers, ['Mani', 'mani@test.com', '', 'PY KPHB', '30000', '0']])}, format='multipart')
        self.assertEqual(scoped.status_code, 400)
