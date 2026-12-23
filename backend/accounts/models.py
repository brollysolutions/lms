from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager
from django.db import models
from django.db.models.functions import Lower
from core.models import Timestamped


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError('Email is required.')
        user = self.model(email=email.strip().lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password, **extra):
        extra.update(is_staff=True, is_superuser=True, role='admin')
        return self.create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin, Timestamped):
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=120)
    role = models.CharField(max_length=10, choices=[('admin', 'Admin'), ('sales', 'Sales'), ('trainer', 'Trainer'), ('mentor', 'Mentor'), ('student', 'Student')], default='student')
    mentor = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='mentees')
    phone = models.CharField(max_length=24, blank=True)
    admission_number = models.CharField(max_length=40, blank=True)
    # Branch (centre) a staff member works at.
    branch = models.ForeignKey('courses.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='staff')
    mode = models.CharField(max_length=10, choices=[('online', 'Online'), ('classroom', 'Classroom')], blank=True)
    language = models.CharField(max_length=10, choices=[('en', 'English'), ('te', 'Telugu')], blank=True)
    trainer = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='students')
    failed_login_attempts = models.PositiveSmallIntegerField(default=0)
    login_locked_until = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    bio = models.TextField(blank=True, max_length=2000)
    objects = UserManager()
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['name']

    class Meta:
        constraints = [models.UniqueConstraint(Lower('email'), name='unique_normalized_email'),
                       models.UniqueConstraint(fields=['role'], condition=models.Q(role='admin'), name='single_platform_admin'),
                       models.UniqueConstraint(fields=['admission_number'], condition=~models.Q(admission_number=''),
                                               name='unique_admission_number')]

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email


class StudentDocument(Timestamped):
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='documents')
    name = models.CharField(max_length=180)
    content = models.BinaryField(editable=False)


class Invitation(Timestamped):
    trainer = models.ForeignKey(User, on_delete=models.CASCADE)
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=120)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True)
