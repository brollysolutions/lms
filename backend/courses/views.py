from django.db import IntegrityError, transaction
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from accounts.models import User
from core.api import IsTrainer
from core.access import IsManager, IsStaffRole, head_branches, visible_batches, visible_courses, visible_students
from core.models import audit
from core.spreadsheets import parse_date, read_table, table_response
from .models import Branch, Course, Topic, CourseEnrollment, Batch, BatchMembership


def joined_date(value):
    """Parse an optional join date (ISO or dd-mm-yyyy); None when blank."""
    if value in (None, ''):
        return None
    return parse_date(value)


class CourseSerializer(serializers.ModelSerializer):
    trainer_name = serializers.CharField(source='trainer.name', read_only=True)
    trainer = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(role='trainer', is_active=True), required=False)
    topic_count = serializers.IntegerField(source='topics.count', read_only=True)
    student_count = serializers.IntegerField(source='enrollments.count', read_only=True)
    admission_team = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(role='sales', is_active=True), many=True, required=False)
    admission_team_names = serializers.SerializerMethodField()

    class Meta:
        model = Course
        fields = ['id', 'trainer', 'trainer_name', 'title', 'description', 'is_active', 'topic_count', 'student_count',
                  'admission_team', 'admission_team_names', 'created_at']

    def get_admission_team_names(self, course):
        return [member.name for member in course.admission_team.all()]

    def validate(self, attrs):
        # Form submissions fill in an empty list for a missing many-to-many field; only act on an explicit value.
        if 'admission_team' not in self.initial_data:
            attrs.pop('admission_team', None)
        elif self.context['request'].user.role != 'admin':
            raise serializers.ValidationError({'admission_team': 'Only the admin assigns the Admission Team to courses.'})
        return attrs


class TopicSerializer(serializers.ModelSerializer):
    course_title = serializers.CharField(source='course.title', read_only=True)

    class Meta:
        model = Topic
        fields = ['id', 'course', 'course_title', 'title', 'description', 'learning_objectives', 'difficulty']

    def validate_course(self, value):
        if not visible_courses(self.context['request'].user).filter(pk=value.pk).exists():
            raise serializers.ValidationError('Invalid course.')
        return value


class CourseViewSet(viewsets.ModelViewSet):
    permission_classes = [IsStaffRole]
    serializer_class = CourseSerializer

    def perform_destroy(self, instance):
        if self.request.user.role == 'trainer':
            raise PermissionDenied('Trainers cannot delete courses.')
        instance.delete()

    def get_queryset(self):
        qs = visible_courses(self.request.user).prefetch_related('topics', 'enrollments', 'admission_team').order_by('-created_at')
        return qs.filter(title__icontains=self.request.query_params.get('search', ''))

    def perform_create(self, serializer):
        trainer = serializer.validated_data.get('trainer')
        if self.request.user.role == 'trainer':
            trainer = self.request.user
        if not trainer:
            raise serializers.ValidationError('Select the course trainer.')
        course = serializer.save(trainer=trainer)
        if self.request.user.role == 'sales':
            course.admission_team.add(self.request.user)
        audit(self.request.user, 'course.created', course)

    def perform_update(self, serializer):
        if 'trainer' in serializer.validated_data and serializer.validated_data['trainer'] != serializer.instance.trainer:
            raise serializers.ValidationError('The course owner cannot be changed; assign trainers through batches.')
        course = serializer.save()
        if 'admission_team' in serializer.validated_data:
            audit(self.request.user, 'course.admission_team_updated', course,
                  members=[member.pk for member in course.admission_team.all()])

    @action(detail=True, methods=['get', 'post'])
    def enrollments(self, request, pk=None):
        course = self.get_object()
        if request.method == 'POST':
            ids = request.data.get('student_ids', [])
            if not isinstance(ids, list) or not ids or len(ids) > 500 or any(type(i) is not int for i in ids):
                raise serializers.ValidationError('Provide 1 to 500 student IDs.')
            students = visible_students(request.user).filter(id__in=ids, is_active=True)
            if students.count() != len(set(ids)):
                raise serializers.ValidationError('One or more students are invalid.')
            with transaction.atomic():
                for student in students:
                    CourseEnrollment.objects.update_or_create(course=course, student=student, defaults={'is_active': True})
            audit(request.user, 'course.enrolled', course, count=students.count())
        return Response(list(course.enrollments.filter(is_active=True).values('student_id', 'student__name', 'student__email')))

    @action(detail=True, methods=['post'], url_path='bulk-enroll', permission_classes=[IsManager],
            parser_classes=[MultiPartParser])
    def bulk_enroll(self, request, pk=None):
        """Create missing student accounts from a CSV/XLSX file and enroll everyone in this course."""
        from accounts.serializers import InviteSerializer
        course = self.get_object()
        batch = None
        if request.data.get('batch'):
            batch = Batch.objects.filter(pk=request.data['batch'], course=course, is_active=True).first() \
                if str(request.data['batch']).isdigit() else None
            if batch is None:
                raise serializers.ValidationError({'batch': 'Select an active batch of this course.'})
        rows = read_table(request.FILES.get('file'), ['name', 'email'],
                          ['phone', 'mode', 'language', 'password', 'joined_on', 'admission_number'])
        default_joined = joined_date(request.data.get('joined_on'))
        records, emails, joined, admissions = [], set(), {}, {}
        numbers = {row.get('admission_number', '').strip() for _, row in rows} - {''}
        taken = dict(User.objects.filter(admission_number__in=numbers).values_list('admission_number', 'email'))
        for number, row in rows:
            row = {key: value for key, value in row.items() if value != ''}
            admission = row.pop('admission_number', '').strip()[:40]
            if admission:
                email = row.get('email', '').strip().lower()
                if taken.get(admission, email) != email:
                    raise serializers.ValidationError(f'Row {number}: Admission Number {admission} already belongs to another student.')
                taken[admission] = email
                admissions[email] = admission
            if 'joined_on' in row:
                if not batch:
                    raise serializers.ValidationError('Select a batch to use the joined_on column.')
                try:
                    joined[row['email'].strip().lower()] = joined_date(row.pop('joined_on'))
                except serializers.ValidationError:
                    raise serializers.ValidationError(f'Row {number}: use a joined_on date like 2026-08-15 or 15-08-2026.')
            data = InviteSerializer(data=row)
            if not data.is_valid():
                raise serializers.ValidationError({'row': number, 'fields': data.errors})
            email = data.validated_data['email']
            if email in emails:
                raise serializers.ValidationError(f'Duplicate email on row {number}.')
            emails.add(email)
            records.append((number, data.validated_data))
        existing = {user.email: user for user in User.objects.filter(email__in=emails)}
        for number, record in records:
            user = existing.get(record['email'])
            if user and (user.role != 'student' or not user.is_active):
                raise serializers.ValidationError(
                    f"Row {number}: {record['email']} belongs to a staff or inactive account.")
        created = 0
        try:
            with transaction.atomic():
                for _, record in records:
                    student = existing.get(record['email'])
                    admission = admissions.get(record['email'], '')
                    if student is None:
                        student = User.objects.create_user(**record, role='student', admission_number=admission)
                        audit(request.user, 'student.imported', student)
                        created += 1
                    elif admission and not student.admission_number:
                        student.admission_number = admission
                        student.save(update_fields=['admission_number'])
                    CourseEnrollment.objects.update_or_create(course=course, student=student, defaults={'is_active': True})
                    if batch:
                        join = joined.get(student.email) or default_joined
                        BatchMembership.objects.update_or_create(
                            batch=batch, student=student, defaults={'is_active': True, **({'joined_on': join} if join else {})})
                audit(request.user, 'course.bulk_enrolled', course, count=len(records), created=created,
                      batch_id=batch.pk if batch else None)
        except IntegrityError as error:
            raise serializers.ValidationError('An account changed during the upload. Try again.') from error
        return Response({'enrolled': len(records), 'created': created, 'existing': len(records) - created,
                         'batch': batch.title if batch else None}, status=201)


class TopicViewSet(viewsets.ModelViewSet):
    permission_classes = [IsStaffRole]
    serializer_class = TopicSerializer

    def get_queryset(self):
        qs = Topic.objects.filter(course__in=visible_courses(self.request.user)).select_related('course').order_by('title')
        if self.request.query_params.get('course'):
            qs = qs.filter(course_id=self.request.query_params['course'])
        return qs


class BatchSerializer(serializers.ModelSerializer):
    course_title = serializers.CharField(source='course.title', read_only=True)
    branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.filter(is_active=True), allow_null=True, required=False)
    branch_name = serializers.CharField(source='branch.name', read_only=True, default=None)
    trainer_name = serializers.CharField(source='trainer.name', read_only=True)
    student_count = serializers.SerializerMethodField()
    assignment_count = serializers.IntegerField(source='assignments.count', read_only=True)
    trainer = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(role='trainer', is_active=True), required=False)
    mentors = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(role='mentor', is_active=True), many=True, required=False)

    class Meta:
        model = Batch
        fields = ['id', 'title', 'course', 'course_title', 'branch', 'branch_name', 'trainer', 'trainer_name', 'mentors', 'starts_at', 'ends_at', 'is_active', 'student_count', 'assignment_count']

    def validate_mentors(self, value):
        if self.context['request'].user.role not in ('admin', 'sales'):
            raise serializers.ValidationError('Only admin and Admission Team can assign mentors.')
        return value

    def get_student_count(self, obj):
        return obj.memberships.filter(is_active=True).count()

    def validate(self, attrs):
        user = self.context['request'].user
        course = attrs.get('course', getattr(self.instance, 'course', None))
        heads = head_branches(user)
        if not course or not visible_courses(user).filter(pk=course.pk, is_active=True).exists():
            raise serializers.ValidationError('Select an accessible active course.')
        if heads and not course.admission_team.filter(pk=user.pk).exists():
            # A branch head runs the branch's courses, but only at their own branch.
            if not self.instance and attrs.get('branch') is None:
                attrs['branch'] = Branch.objects.get(pk=heads[0])
            branch = attrs.get('branch', getattr(self.instance, 'branch', None))
            if branch is None or branch.pk not in heads:
                raise serializers.ValidationError('Choose your own branch for this batch.')
        if user.role == 'trainer':
            if attrs.get('trainer', user) != user:
                raise serializers.ValidationError('You can only manage your own batches.')
            attrs['trainer'] = user
        elif not attrs.get('trainer', getattr(self.instance, 'trainer', None)):
            raise serializers.ValidationError('Select a trainer.')
        if self.instance and (course.pk != self.instance.course_id or attrs.get('trainer', self.instance.trainer) != self.instance.trainer):
            raise serializers.ValidationError('Create a new batch to change its course or trainer.')
        start = attrs.get('starts_at', getattr(self.instance, 'starts_at', None))
        end = attrs.get('ends_at', getattr(self.instance, 'ends_at', None))
        if start and end and end < start:
            raise serializers.ValidationError('Batch end must follow its start.')
        return attrs


class BatchViewSet(viewsets.ModelViewSet):
    permission_classes = [IsStaffRole]
    serializer_class = BatchSerializer

    def get_permissions(self):
        if self.action == 'create' or (self.action == 'members' and self.request.method == 'POST'):
            return [IsManager()]
        return super().get_permissions()
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    @transaction.atomic
    def perform_create(self, serializer):
        serializer.save()

    @transaction.atomic
    def perform_update(self, serializer):
        assigning_mentors = 'mentors' in serializer.validated_data
        batch = serializer.save()
        if assigning_mentors:
            audit(self.request.user, 'batch.mentors_updated', batch)

    def get_queryset(self):
        qs = (visible_batches(self.request.user).select_related('course', 'trainer', 'branch')
              .prefetch_related('memberships', 'assignments', 'mentors'))
        if self.request.query_params.get('course'):
            qs = qs.filter(course_id=self.request.query_params['course'])
        return qs.order_by('-created_at')

    @action(detail=True, methods=['get', 'post'])
    def members(self, request, pk=None):
        batch = self.get_object()
        if request.method == 'POST':
            ids = request.data.get('student_ids')
            if not isinstance(ids, list) or not ids or len(ids) > 500 or any(type(i) is not int for i in ids):
                raise serializers.ValidationError('Select 1 to 500 students.')
            students = visible_students(request.user).filter(pk__in=ids, is_active=True)
            if students.count() != len(set(ids)):
                raise serializers.ValidationError('Invalid students.')
            joined_on = joined_date(request.data.get('joined_on'))
            with transaction.atomic():
                for student in students:
                    BatchMembership.objects.update_or_create(batch=batch, student=student,
                                                             defaults={'is_active': True, **({'joined_on': joined_on} if joined_on else {})})
                    CourseEnrollment.objects.update_or_create(course=batch.course, student=student, defaults={'is_active': True})
                audit(request.user, 'batch.enrolled', batch, count=students.count())
        return Response(list(batch.memberships.filter(is_active=True).order_by('student__name')
                             .values('student_id', 'student__name', 'student__email', 'joined_on')))

    @action(detail=True, methods=['patch'], url_path=r'members/(?P<student_id>[0-9]+)', permission_classes=[IsManager])
    def member(self, request, pk=None, student_id=None):
        """Correct the date a student joined the batch; certificates use it as the course start date."""
        batch = self.get_object()
        membership = BatchMembership.objects.filter(batch=batch, student_id=student_id, is_active=True).first()
        if membership is None:
            raise NotFound('This student is not an active member of the batch.')
        joined_on = joined_date(request.data.get('joined_on'))
        if not joined_on:
            raise serializers.ValidationError({'joined_on': 'Enter the date the student joined.'})
        membership.joined_on = joined_on
        membership.save(update_fields=['joined_on', 'updated_at'])
        audit(request.user, 'batch.member_joined_on_set', batch, student_id=membership.student_id, joined_on=str(joined_on))
        return Response({'student_id': membership.student_id, 'joined_on': membership.joined_on})


class BranchSerializer(serializers.ModelSerializer):
    head = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(role='sales', is_active=True), allow_null=True, required=False)
    head_name = serializers.CharField(source='head.name', read_only=True, default=None)
    head_email = serializers.CharField(source='head.email', read_only=True, default=None)
    batch_count = serializers.SerializerMethodField()
    sales_count = serializers.SerializerMethodField()
    staff_count = serializers.SerializerMethodField()

    class Meta:
        model = Branch
        fields = ['id', 'name', 'city', 'address', 'phone', 'is_active', 'head', 'head_name', 'head_email',
                  'batch_count', 'sales_count', 'staff_count', 'created_at']
        read_only_fields = ['id', 'created_at']

    def get_batch_count(self, branch):
        return sum(batch.is_active for batch in branch.batches.all())

    def get_sales_count(self, branch):
        return sum(user.is_active and user.role == 'sales' for user in branch.staff.all())

    def get_staff_count(self, branch):
        return sum(user.is_active for user in branch.staff.all())

    def validate_name(self, value):
        value = value.strip()
        if Branch.objects.filter(name__iexact=value).exclude(pk=getattr(self.instance, 'pk', None)).exists():
            raise serializers.ValidationError('A branch with this name already exists.')
        return value


class BranchViewSet(viewsets.ModelViewSet):
    """Branches (centres). Staff can list them; only the admin creates or edits them."""
    serializer_class = BranchSerializer
    permission_classes = [IsStaffRole]
    pagination_class = None
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def get_queryset(self):
        branches = Branch.objects.select_related('head').prefetch_related('batches', 'staff').order_by('-is_active', 'name')
        heads = head_branches(self.request.user)
        return branches.filter(pk__in=heads) if heads else branches

    def save_branch(self, serializer, action):
        branch = serializer.save()
        if branch.head_id:
            # The branch head works at the branch they run.
            User.objects.filter(pk=branch.head_id).update(branch=branch)
        audit(self.request.user, action, branch, head=branch.head_id)

    def check_admin(self):
        if self.request.user.role != 'admin':
            raise PermissionDenied('Only the admin manages branches.')

    def branch_for_students(self):
        branch = self.get_object()
        if self.request.user.role != 'admin' and branch.pk not in head_branches(self.request.user):
            raise PermissionDenied('Only the admin and the branch head manage the students of this branch.')
        return branch

    @action(detail=True, methods=['get'], permission_classes=[IsManager])
    def students(self, request, pk=None):
        """The branch's students, column by column (format=json, csv or xlsx)."""
        from .branch_students import branch_student_rows
        branch = self.branch_for_students()
        headers, rows = branch_student_rows(branch)
        file_format = request.query_params.get('format', 'json')
        if file_format in ('csv', 'xlsx'):
            slug = ''.join(c if c.isalnum() else '-' for c in branch.name.lower()).strip('-') or 'branch'
            return table_response(f'{slug}-students', headers, rows, file_format, title=f'{branch.name} students')
        return Response({'headers': headers, 'rows': rows})

    @action(detail=True, methods=['post'], url_path='students/upload', permission_classes=[IsManager],
            parser_classes=[MultiPartParser])
    def upload_students(self, request, pk=None):
        from .branch_students import import_branch_students
        return Response(import_branch_students(request.FILES.get('file'), self.branch_for_students(), request.user), status=201)

    def perform_create(self, serializer):
        self.check_admin()
        self.save_branch(serializer, 'branch.created')

    def perform_update(self, serializer):
        self.check_admin()
        self.save_branch(serializer, 'branch.updated')
