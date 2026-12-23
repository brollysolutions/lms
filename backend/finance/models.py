from django.conf import settings
from django.db import models
from core.models import Timestamped

PAYMENT_METHODS = [(key, label) for key, label in [
    ('upi', 'UPI'), ('bank', 'Bank transfer'), ('card', 'Card'), ('cash', 'Cash'),
    ('cheque', 'Cheque'), ('razorpay', 'Razorpay'), ('emi', 'EMI / Loan'), ('other', 'Other')]]


class BatchFee(Timestamped):
    """Default course fee charged to each student of a batch."""
    batch = models.OneToOneField('courses.Batch', on_delete=models.CASCADE, related_name='fee')
    amount = models.DecimalField(max_digits=12, decimal_places=2)


class StudentFee(Timestamped):
    """Per-student fee override, for discounts or scholarships."""
    batch = models.ForeignKey('courses.Batch', on_delete=models.CASCADE, related_name='student_fees')
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='fees')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    # Part of `amount` that is the registration fee (charged on top of the course fee).
    registration_fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['batch', 'student'], name='unique_student_fee')]


class FeePayment(Timestamped):
    batch = models.ForeignKey('courses.Batch', on_delete=models.PROTECT, related_name='payments')
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='fee_payments')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    paid_on = models.DateField()
    method = models.CharField(max_length=10, choices=PAYMENT_METHODS, default='upi')
    reference = models.CharField(max_length=80, blank=True)
    note = models.CharField(max_length=200, blank=True)
    paid_to = models.CharField(max_length=80, blank=True)
    screenshot_url = models.URLField(max_length=500, blank=True)
    source = models.CharField(max_length=10, choices=[('manual', 'Manual'), ('upload', 'File upload')], default='manual')
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    related_name='recorded_payments')

    class Meta:
        ordering = ['-paid_on', '-id']
        # A transaction reference is recorded once per batch, so re-uploading a statement is safe.
        constraints = [models.UniqueConstraint(fields=['batch', 'reference'], condition=~models.Q(reference=''),
                                               name='unique_batch_payment_reference')]
        indexes = [models.Index(fields=['batch', 'student']), models.Index(fields=['paid_on'])]
