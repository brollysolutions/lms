import io
import re
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from accounts.models import User
from core.access import IsManager, visible_courses
from core.models import Notification, PlatformSettings, audit
from courses.models import Course, CourseEnrollment
from .models import Certificate, CertificateTemplate
from .services import course_duration, passed_exam, render_certificate_pdf, render_certificate_png, student_membership


def organization_name():
    settings = PlatformSettings.objects.filter(trainer__role='admin').first()
    return settings.organization_name if settings else 'Digital Brolly'


def certificate_data(certificate, staff=False):
    data = {
        'id': certificate.pk, 'number': certificate.number, 'student_name': certificate.student_name,
        'course_title': certificate.course_title, 'course': certificate.course_id,
        'issued_at': certificate.issued_at, 'is_valid': certificate.is_valid, 'revoked_at': certificate.revoked_at,
        'public_url': certificate.public_url, 'issue_type': certificate.issue_type,
        'score': float(certificate.score) if certificate.score is not None else None,
        'batch_title': certificate.batch.title if certificate.batch else None,
        'course_start': certificate.course_start, 'course_end': certificate.course_end,
    }
    if staff:
        data.update({'student': certificate.student_id, 'student_email': certificate.student.email,
                     'note': certificate.note, 'revoked_reason': certificate.revoked_reason,
                     'issued_by_name': certificate.issued_by.name if certificate.issued_by else None})
    return data


def issue(student, course, actor, issue_type, result=None, note='', dates=None, membership=None):
    membership = membership or student_membership(student, course)
    start, end = dates or course_duration(membership, timezone.localdate())
    try:
        with transaction.atomic():
            certificate = Certificate.objects.create(
                student=student, course=course, batch=membership.batch if membership else None, issue_type=issue_type,
                course_start=start, course_end=end,
                exam=result.assignment if result else None, score=result.percentage if result else None,
                student_name=student.name, course_title=course.title, note=note, issued_by=actor)
            audit(actor, f'certificate.issued_{issue_type}', certificate, student_id=student.pk, course_id=course.pk)
            Notification.objects.create(user=student, title='Your certificate is ready',
                                        message=f'{course.title} certificate {certificate.number}', link='/certificates')
    except IntegrityError as error:
        raise serializers.ValidationError('An active certificate already exists for this course.') from error
    return certificate


class CourseDates(serializers.Serializer):
    course_start = serializers.DateField()
    course_end = serializers.DateField()

    def validate(self, attrs):
        if attrs['course_end'] < attrs['course_start']:
            raise serializers.ValidationError('The course end date must be on or after the start date.')
        return attrs


class CertificateListView(APIView):
    """Students see their own certificates; admin and Admission Team see and issue all."""

    def get(self, request):
        if request.user.role == 'student':
            records = Certificate.objects.filter(student=request.user)
        elif request.user.role in ('admin', 'sales'):
            records = Certificate.objects.filter(course__in=visible_courses(request.user))
            search = request.query_params.get('search', '').strip()
            if search:
                records = records.filter(Q(number__icontains=search) | Q(student_name__icontains=search) |
                                         Q(student__email__icontains=search) | Q(course_title__icontains=search))
            if request.query_params.get('course', '').isdigit():
                records = records.filter(course_id=request.query_params['course'])
        else:
            raise PermissionDenied('Certificates are available to students, admin and the Admission Team.')
        staff = request.user.role != 'student'
        records = records.select_related('student', 'batch', 'issued_by')[:500]
        return Response([certificate_data(record, staff) for record in records])

    def post(self, request):
        """Manual issue by admin or Admission Team, with or without an exam pass."""
        if request.user.role not in ('admin', 'sales'):
            raise PermissionDenied('Only admin and the Admission Team can issue certificates.')
        student_id, course_id = request.data.get('student'), request.data.get('course')
        note = str(request.data.get('note', '')).strip()[:240]
        if type(student_id) is not int or type(course_id) is not int:
            raise serializers.ValidationError('Select a student and a course.')
        student = get_object_or_404(User, pk=student_id, role='student', is_active=True)
        course = get_object_or_404(visible_courses(request.user), pk=course_id)
        if not CourseEnrollment.objects.filter(student=student, course=course, is_active=True).exists():
            raise serializers.ValidationError('Enroll the student in this course before issuing a certificate.')
        dates = None
        if request.data.get('course_start') or request.data.get('course_end'):
            dates_data = CourseDates(data=request.data)
            dates_data.is_valid(raise_exception=True)
            dates = (dates_data.validated_data['course_start'], dates_data.validated_data['course_end'])
        result = passed_exam(student, course)
        certificate = issue(student, course, request.user, 'exam' if result else 'manual', result, note, dates)
        return Response(certificate_data(certificate, staff=True), status=201)


def issue_targets(course, batch=None):
    """(student, membership) pairs: a batch's active members, or everyone enrolled in the course."""
    from courses.models import BatchMembership
    if batch is not None:
        memberships = (BatchMembership.objects.filter(batch=batch, is_active=True, student__is_active=True)
                       .select_related('student', 'batch').order_by('student__name', 'student_id'))
        return [(membership.student, membership) for membership in memberships]
    enrollments = (CourseEnrollment.objects.filter(course=course, is_active=True, student__is_active=True)
                   .select_related('student').order_by('student__name', 'student_id'))
    return [(enrollment.student, student_membership(enrollment.student, course)) for enrollment in enrollments]


def course_and_batch(request, data):
    course_id, batch_id = data.get('course'), data.get('batch')
    if not str(course_id or '').isdigit():
        raise serializers.ValidationError('Select a course.')
    course = get_object_or_404(visible_courses(request.user), pk=course_id)
    batch = None
    if batch_id not in (None, ''):
        from courses.models import Batch
        if not str(batch_id).isdigit():
            raise serializers.ValidationError('Select a valid batch.')
        batch = get_object_or_404(Batch, pk=batch_id, course=course)
    return course, batch


class CertificateCandidatesView(APIView):
    """Students of a course or batch with their exam result and certificate status."""
    permission_classes = [IsManager]

    def get(self, request):
        course, batch = course_and_batch(request, request.query_params)
        active = {c.student_id: c for c in Certificate.objects.filter(course=course, revoked_at=None)}
        today = timezone.localdate()
        rows = []
        for student, membership in issue_targets(course, batch):
            result = passed_exam(student, course)
            start, end = course_duration(membership, today)
            certificate = active.get(student.pk)
            rows.append({
                'student': student.pk, 'name': student.name, 'email': student.email,
                'batch_title': membership.batch.title if membership else None,
                'joined_on': membership.joined_on if membership else None,
                'course_start': start, 'course_end': end,
                'passed': bool(result), 'score': float(result.percentage) if result else None,
                'certificate': certificate.number if certificate else None,
            })
        return Response(rows)


class CertificateBulkIssueView(APIView):
    """Issue certificates to many students of a course or batch at once. Existing certificates are skipped."""
    permission_classes = [IsManager]

    def post(self, request):
        course, batch = course_and_batch(request, request.data)
        ids = request.data.get('students')
        if not isinstance(ids, list) or not ids or len(ids) > 500 or any(type(i) is not int for i in ids):
            raise serializers.ValidationError('Select 1 to 500 students.')
        note = str(request.data.get('note', '')).strip()[:240]
        dates = None
        if request.data.get('course_start') or request.data.get('course_end'):
            dates_data = CourseDates(data=request.data)
            dates_data.is_valid(raise_exception=True)
            dates = (dates_data.validated_data['course_start'], dates_data.validated_data['course_end'])
        targets = {student.pk: (student, membership) for student, membership in issue_targets(course, batch)}
        missing = set(ids) - targets.keys()
        if missing:
            where = f'batch {batch.title}' if batch else f'course {course.title}'
            raise serializers.ValidationError(f'{len(missing)} selected students are not active in the {where}.')
        issued, skipped = [], []
        for student_id in dict.fromkeys(ids):
            student, membership = targets[student_id]
            result = passed_exam(student, course)
            try:
                certificate = issue(student, course, request.user, 'exam' if result else 'manual', result, note, dates, membership)
            except serializers.ValidationError:
                skipped.append({'student': student.pk, 'name': student.name, 'reason': 'Already has a certificate'})
                continue
            issued.append(certificate_data(certificate, staff=True))
        return Response({'issued': issued, 'skipped': skipped}, status=201 if issued else 200)


class CertificateEligibilityView(APIView):
    """A student's enrolled courses with exam status and any certificate."""

    def get(self, request):
        if request.user.role != 'student':
            raise PermissionDenied('Only students have certificate eligibility.')
        enrollments = CourseEnrollment.objects.filter(student=request.user, is_active=True).select_related('course')
        active = {c.course_id: c for c in Certificate.objects.filter(student=request.user, revoked_at=None)}
        courses = []
        for enrollment in enrollments.order_by('course__title'):
            course = enrollment.course
            result = passed_exam(request.user, course)
            certificate = active.get(course.pk)
            courses.append({
                'course': course.pk, 'course_title': course.title, 'eligible': bool(result),
                'exam_title': result.assignment.title if result else None,
                'score': float(result.percentage) if result else None,
                'certificate': certificate_data(certificate) if certificate else None,
            })
        return Response(courses)


class CertificateClaimView(APIView):
    def post(self, request):
        if request.user.role != 'student':
            raise PermissionDenied('Only students can claim certificates.')
        course_id = request.data.get('course')
        if type(course_id) is not int:
            raise serializers.ValidationError('Select a course.')
        enrollment = CourseEnrollment.objects.filter(student=request.user, course_id=course_id, is_active=True).first()
        if not enrollment:
            raise serializers.ValidationError('You are not enrolled in this course.')
        result = passed_exam(request.user, enrollment.course)
        if not result:
            raise serializers.ValidationError('Pass the course exam to receive your certificate.')
        certificate = issue(request.user, enrollment.course, request.user, 'exam', result)
        return Response(certificate_data(certificate), status=201)


class CertificateRevokeView(APIView):
    permission_classes = [IsManager]

    def post(self, request, pk):
        if request.user.role != 'admin':
            raise PermissionDenied('Only the admin can revoke certificates.')
        reason = str(request.data.get('reason', '')).strip()[:240]
        if not reason:
            raise serializers.ValidationError({'reason': 'Enter a reason for revoking the certificate.'})
        with transaction.atomic():
            certificate = get_object_or_404(Certificate.objects.select_for_update(), pk=pk)
            if certificate.revoked_at:
                raise serializers.ValidationError('This certificate is already revoked.')
            certificate.revoked_at = timezone.now()
            certificate.revoked_reason = reason
            certificate.save(update_fields=['revoked_at', 'revoked_reason'])
            audit(request.user, 'certificate.revoked', certificate, reason=reason)
        return Response(certificate_data(certificate, staff=True))


class PublicCertificateView(APIView):
    """Public verification: anyone with the certificate number can view it."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, number):
        certificate = get_object_or_404(Certificate, number=number.upper())
        data = {key: value for key, value in certificate_data(certificate).items()
                if key in ('number', 'student_name', 'course_title', 'issued_at', 'is_valid', 'revoked_at', 'public_url')}
        data['organization'] = organization_name()
        return Response(data, headers={'Cache-Control': 'no-cache'})


class PublicCertificatePdfView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, number):
        certificate = get_object_or_404(Certificate, number=number.upper())
        certificate = Certificate.objects.select_related('batch', 'course').get(pk=certificate.pk)
        return FileResponse(render_certificate_pdf(certificate, organization_name()), as_attachment=True,
                            filename=f'certificate-{certificate.number}.pdf', content_type='application/pdf')


class PublicCertificateImageView(APIView):
    """PNG of the same certificate design, for the public verification page."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, number):
        certificate = get_object_or_404(Certificate.objects.select_related('batch', 'course'), number=number.upper())
        return HttpResponse(render_certificate_png(certificate, organization_name()), content_type='image/png',
                            headers={'Cache-Control': 'no-cache'})


TEMPLATE_TEXT = ['heading', 'subheading', 'presented_text', 'line1', 'line2', 'signatory']
TEMPLATE_IMAGES = ['logo', 'signature', 'stamp', 'background']
MAX_IMAGE_BYTES = 3 * 1024 * 1024


def template_data(template, course=None):
    return {
        'course': template.course_id if template.pk else (course.pk if course else None),
        'saved': bool(template.pk), 'updated_at': template.updated_at,
        **{field: getattr(template, field) for field in TEMPLATE_TEXT},
        'accent_color': template.accent_color, 'dark_color': template.dark_color,
        'show_seal': template.show_seal, 'background_complete': template.background_complete,
        **{f'has_{field}': bool(getattr(template, field)) for field in TEMPLATE_IMAGES},
    }


def checked_image(upload):
    if upload.size > MAX_IMAGE_BYTES:
        raise serializers.ValidationError('Upload images up to 3 MB.')
    content = upload.read()
    try:
        from PIL import Image
        with Image.open(io.BytesIO(content)) as picture:
            if picture.format not in ('PNG', 'JPEG'):
                raise serializers.ValidationError('Upload a PNG or JPEG image.')
            picture.verify()
    except serializers.ValidationError:
        raise
    except Exception as error:
        raise serializers.ValidationError('Upload a valid PNG or JPEG image.') from error
    return content


class CertificateTemplateView(APIView):
    """GET/PUT the default template (key "default") or a course's template (key = course ID)."""
    permission_classes = [IsManager]
    parser_classes = [MultiPartParser, JSONParser]

    def resolve(self, key):
        if key == 'default':
            return None, CertificateTemplate.objects.filter(course=None).order_by('pk').first()
        if not key.isdigit():
            raise NotFound()
        course = get_object_or_404(visible_courses(self.request.user), pk=key)
        return course, CertificateTemplate.objects.filter(course=course).first()

    def get(self, request, key):
        course, template = self.resolve(key)
        inherited = template is None
        template = template or (CertificateTemplate.objects.filter(course=None).first() if course else None) or CertificateTemplate()
        data = template_data(template, course)
        data.update({'course': course.pk if course else None, 'inherited': inherited, 'saved': not inherited})
        return Response(data)

    @transaction.atomic
    def put(self, request, key):
        if request.user.role != 'admin':
            raise PermissionDenied('Only the admin can change certificate templates.')
        course, template = self.resolve(key)
        if template is None:
            template = CertificateTemplate(course=course)
            if course:  # A new course template starts from the default design.
                base = CertificateTemplate.objects.filter(course=None).first()
                if base:
                    for field in TEMPLATE_TEXT + TEMPLATE_IMAGES + ['accent_color', 'dark_color', 'show_seal', 'background_complete']:
                        setattr(template, field, getattr(base, field))
        for field in TEMPLATE_TEXT:
            if field in request.data:
                value = str(request.data[field]).strip()
                limit = CertificateTemplate._meta.get_field(field).max_length
                if len(value) > limit:
                    raise serializers.ValidationError({field: f'Use up to {limit} characters.'})
                setattr(template, field, value)
        for field in ('accent_color', 'dark_color'):
            if field in request.data:
                value = str(request.data[field]).strip()
                if not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
                    raise serializers.ValidationError({field: 'Use a colour such as #F9B917.'})
                setattr(template, field, value.upper())
        for field in ('show_seal', 'background_complete'):
            if field in request.data:
                setattr(template, field, str(request.data[field]).lower() in ('1', 'true', 'on'))
        for field in TEMPLATE_IMAGES:
            if request.FILES.get(field):
                setattr(template, field, checked_image(request.FILES[field]))
            elif str(request.data.get(f'clear_{field}', '')).lower() in ('1', 'true'):
                setattr(template, field, None)
        template.updated_by = request.user
        template.save()
        audit(request.user, 'certificate.template_updated', template, course_id=course.pk if course else None)
        data = template_data(template, course)
        data.update({'inherited': False, 'saved': True})
        return Response(data)

    def delete(self, request, key):
        """Remove a course template so the course uses the default design again."""
        if request.user.role != 'admin':
            raise PermissionDenied('Only the admin can change certificate templates.')
        course, template = self.resolve(key)
        if course is None:
            raise serializers.ValidationError('The default template cannot be removed.')
        if template:
            template.delete()
            audit(request.user, 'certificate.template_reset', course)
        return Response(status=204)


class CertificateTemplatePreviewView(APIView):
    permission_classes = [IsManager]

    def get(self, request, key):
        from datetime import date
        resolver = CertificateTemplateView()
        resolver.request = request
        course, template = resolver.resolve(key)
        template = template or CertificateTemplate.for_course(course)
        sample = Certificate(number='DB2026-PREVIEW', student_name='Student Name',
                             course_title=course.title if course else 'Digital Marketing', issued_at=timezone.now())
        sample.course_start, sample.course_end = date.today().replace(day=1), date.today()
        return HttpResponse(render_certificate_png(sample, organization_name(), template), content_type='image/png',
                            headers={'Cache-Control': 'no-store'})
