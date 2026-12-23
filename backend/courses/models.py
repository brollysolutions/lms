from datetime import date
from django.conf import settings
from django.db import models
from core.models import Timestamped


class Branch(Timestamped):
    """A Digital Brolly centre or location. Batches run at a branch; staff belong to one."""
    name = models.CharField(max_length=120, unique=True)
    city = models.CharField(max_length=80, blank=True)
    address = models.CharField(max_length=240, blank=True)
    phone = models.CharField(max_length=24, blank=True)
    is_active = models.BooleanField(default=True)
    # Admission Team member who runs the branch. They see every batch, student and payment of the branch.
    head = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name='headed_branches', limit_choices_to={'role': 'sales'})

    def __str__(self):
        return self.name


class Course(Timestamped):
    trainer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    # Admission Team (sales) members who handle this course. Each sales person only sees their courses.
    admission_team = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='admission_courses')

    def __str__(self):
        return self.title


class Topic(Timestamped):
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name='topics')
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    learning_objectives = models.TextField(blank=True)
    difficulty = models.CharField(max_length=10, choices=[('easy','Easy'), ('medium','Medium'), ('hard','Hard')], default='medium')


class CourseEnrollment(Timestamped):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='enrollments')
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['course', 'student'], name='unique_enrollment')]


class Batch(Timestamped):
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name='batches')
    trainer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='teaching_batches')
    mentors = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='mentored_batches')
    branch = models.ForeignKey(Branch, on_delete=models.SET_NULL, null=True, blank=True, related_name='batches')
    title = models.CharField(max_length=180)
    starts_at = models.DateField(null=True, blank=True)
    ends_at = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)


class BatchMembership(Timestamped):
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='memberships')
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    is_active = models.BooleanField(default=True)
    # The date the student actually joined; certificates use it as the course start date.
    joined_on = models.DateField(default=date.today)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['batch', 'student'], name='unique_batch_member')]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # A student without a branch belongs to the branch of the first batch they join.
        if self.is_active and self.batch.branch_id:
            type(self.student).objects.filter(pk=self.student_id, branch=None).update(branch=self.batch.branch_id)
