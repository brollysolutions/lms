import secrets
from django.conf import settings
from django.db import models
from django.utils import timezone

# Unambiguous characters: no 0/O or 1/I/L.
NUMBER_ALPHABET = '23456789ABCDEFGHJKMNPQRSTUVWXYZ'


def new_certificate_number():
    return f'DB{timezone.now():%Y}-' + ''.join(secrets.choice(NUMBER_ALPHABET) for _ in range(8))


class Certificate(models.Model):
    ISSUE_TYPES = [('exam', 'Passed exam'), ('manual', 'Issued by staff')]

    number = models.CharField(max_length=24, unique=True, default=new_certificate_number, editable=False)
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='certificates')
    course = models.ForeignKey('courses.Course', on_delete=models.PROTECT, related_name='certificates')
    batch = models.ForeignKey('courses.Batch', on_delete=models.SET_NULL, null=True, blank=True, related_name='certificates')
    issue_type = models.CharField(max_length=10, choices=ISSUE_TYPES)
    exam = models.ForeignKey('assignments.Assignment', on_delete=models.SET_NULL, null=True, blank=True)
    score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    # Snapshots keep the public certificate stable if names change later.
    student_name = models.CharField(max_length=120)
    course_title = models.CharField(max_length=180)
    note = models.CharField(max_length=240, blank=True)
    # Course duration printed on the certificate: the student's batch join date to the batch end date.
    course_start = models.DateField(null=True, blank=True)
    course_end = models.DateField(null=True, blank=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name='issued_certificates')
    issued_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.CharField(max_length=240, blank=True)

    class Meta:
        ordering = ['-issued_at', '-id']
        constraints = [models.UniqueConstraint(fields=['student', 'course'], condition=models.Q(revoked_at=None),
                                               name='one_active_certificate_per_course')]

    @property
    def is_valid(self):
        return self.revoked_at is None

    @property
    def public_url(self):
        return f'{settings.FRONTEND_URL}/certificates/{self.number}'


class CertificateTemplate(models.Model):
    """Certificate design. One default (course=None) plus optional per-course overrides.

    Text fields accept the placeholders {course}, {start}, {end} and {organization}.
    """
    course = models.OneToOneField('courses.Course', on_delete=models.CASCADE, null=True, blank=True,
                                  related_name='certificate_template')
    heading = models.CharField(max_length=40, default='CERTIFICATE')
    subheading = models.CharField(max_length=60, default='OF COURSE COMPLETION')
    presented_text = models.CharField(max_length=80, default='This Certificate is Proudly Presented To')
    line1 = models.CharField(max_length=120, default='Successfully completed the {course} Course')
    line2 = models.CharField(max_length=120, default='from {start} to {end} at {organization}')
    signatory = models.CharField(max_length=40, default='Director')
    accent_color = models.CharField(max_length=7, default='#F9B917')
    dark_color = models.CharField(max_length=7, default='#111111')
    show_seal = models.BooleanField(default=True)
    # Optional uploaded images (PNG or JPEG).
    logo = models.BinaryField(null=True, blank=True, editable=False)
    signature = models.BinaryField(null=True, blank=True, editable=False)
    stamp = models.BinaryField(null=True, blank=True, editable=False)
    background = models.BinaryField(null=True, blank=True, editable=False)
    # When the uploaded background already contains the headings, logo, seal, signature and stamp,
    # only the student's name, course lines, date, number and QR code are drawn on top.
    background_complete = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    @classmethod
    def for_course(cls, course):
        return (cls.objects.filter(course=course).first() or cls.objects.filter(course=None).first() or cls())
