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


def head_branches(user):
    """Branch ids the user runs as branch head (an Admission Team member chosen on the Branches page)."""
    if user.role != 'sales':
        return []
    cached = getattr(user, '_head_branches', None)
    if cached is None:
        cached = user._head_branches = list(user.headed_branches.filter(is_active=True).values_list('pk', flat=True))
    return cached


def home_branch(user):
    """Branch new students go to when this user adds them: the head's branch, else the staff member's own branch."""
    if user.role != 'sales':
        return None
    heads = head_branches(user)
    return heads[0] if heads else user.branch_id


def visible_students(user):
    from accounts.models import User
    students = User.objects.filter(role='student')
    if user.role == 'admin':
        return students
    if user.role == 'sales':
        # Students of the person's courses, plus new admissions not yet enrolled in any course.
        courses = user.admission_courses.all()
        unenrolled = ~Q(pk__in=User.objects.filter(courseenrollment__is_active=True).values('pk'))
        branches = head_branches(user)
        if branches:
            # A branch head sees new admissions of their branch (or with no branch yet), not other branches'.
            unenrolled &= Q(branch=None) | Q(branch__in=branches)
        scope = (Q(courseenrollment__course__in=courses, courseenrollment__is_active=True)
                 | Q(batchmembership__batch__course__in=courses, batchmembership__is_active=True) | unenrolled)
        if branches:
            # A branch head also sees every student of the branch.
            scope |= Q(branch__in=branches) | Q(batchmembership__batch__branch__in=branches, batchmembership__is_active=True)
        return students.filter(scope).distinct()
    if user.role == 'trainer':
        return students.filter(Q(trainer=user) | Q(batchmembership__batch__trainer=user, batchmembership__is_active=True)).distinct()
    return students.filter(pk=user.pk)


def visible_courses(user):
    from courses.models import Course
    courses = Course.objects.all()
    if user.role == 'admin':
        return courses
    if user.role == 'sales':
        branches = head_branches(user)
        if branches:
            return courses.filter(Q(admission_team=user) | Q(batches__branch__in=branches)).distinct()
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
    if user.role == 'sales':
        branches = head_branches(user)
        scope = Q(course__admission_team=user)
        return batches.filter(scope | Q(branch__in=branches) if branches else scope).distinct()
    return batches.filter(course__in=visible_courses(user))
