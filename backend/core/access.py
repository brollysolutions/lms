from django.db.models import Q
from rest_framework.permissions import BasePermission


class IsStaffRole(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role in ('admin', 'sales', 'trainer')


class IsLearningRole(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role in ('admin', 'sales', 'trainer', 'student')


class IsTeachingStaff(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role in ('admin', 'trainer')


class IsManager(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role in ('admin', 'sales')


def visible_students(user):
    from accounts.models import User
    students = User.objects.filter(role='student')
    if user.role == 'admin':
        return students
    if user.role == 'sales':
        # Students of the person's courses, plus new admissions not yet enrolled in any course.
        courses = visible_courses(user)
        return students.filter(
            Q(courseenrollment__course__in=courses, courseenrollment__is_active=True)
            | Q(batchmembership__batch__course__in=courses, batchmembership__is_active=True)
            | ~Q(pk__in=User.objects.filter(courseenrollment__is_active=True).values('pk'))
        ).distinct()
    if user.role == 'trainer':
        return students.filter(Q(trainer=user) | Q(batchmembership__batch__trainer=user, batchmembership__is_active=True)).distinct()
    return students.filter(pk=user.pk)


def visible_courses(user):
    from courses.models import Course
    courses = Course.objects.all()
    if user.role == 'admin':
        return courses
    if user.role == 'sales':
        return courses.filter(admission_team=user)
    if user.role == 'trainer':
        return courses.filter(Q(trainer=user) | Q(batches__trainer=user)).distinct()
    return courses.filter(enrollments__student=user, enrollments__is_active=True).distinct()


def visible_batches(user):
    from courses.models import Batch
    batches = Batch.objects.all()
    if user.role == 'admin':
        return batches
    if user.role == 'trainer':
        return batches.filter(trainer=user)
    return batches.filter(course__in=visible_courses(user))
