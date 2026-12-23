import csv
import io

from django.db import transaction, IntegrityError
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from datetime import timedelta
from django.contrib.auth.hashers import check_password, make_password
from django.utils import timezone
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import generics, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.views import TokenRefreshView
from core.api import AuthThrottle
from core.access import IsStaffRole, IsManager, home_branch, visible_students
from core.models import audit
from .models import StudentDocument, User
from .serializers import AccountPasswordField, UserSerializer, InviteSerializer, StudentUpdateSerializer, AccessRefreshSerializer, ChangePasswordSerializer


class AccessRefreshView(TokenRefreshView):
    serializer_class = AccessRefreshSerializer


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [AuthThrottle]

    def post(self, request):
        from .serializers import EmailLoginSerializer
        data = EmailLoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        email = data.validated_data['email'].strip().lower()
        password = data.validated_data['password']
        user = self.authenticate_account(email, password)
        if user is None:
            raise AuthenticationFailed('Invalid email or password, or sign-in is temporarily locked.')
        refresh = RefreshToken.for_user(user)
        audit(user, 'account.password_login', user)
        return Response({'access': str(refresh.access_token), 'refresh': str(refresh),
                         'user': UserSerializer(user).data}, headers={'Cache-Control': 'no-store'})

    def authenticate_account(self, email, password):
        accounts = User.objects.filter(email=email, is_active=True)
        for _ in range(5):
            user = accounts.first()
            now = timezone.now()
            if not user or not user.has_usable_password() or (user.login_locked_until and user.login_locked_until > now):
                make_password(password)
                return None
            authenticated = check_password(password, user.password)
            failures = 0 if authenticated else (1 if user.login_locked_until else user.failed_login_attempts + 1)
            locked_until = now + timedelta(minutes=15) if failures >= 5 else None
            # Apply the result only if the account and its lockout state still match this attempt.
            updated = accounts.filter(pk=user.pk, password=user.password, failed_login_attempts=user.failed_login_attempts,
                                      login_locked_until=user.login_locked_until).update(
                failed_login_attempts=failures, login_locked_until=locked_until,
            )
            if updated:
                return user if authenticated else None
        return None


class ProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


class ChangePasswordView(APIView):
    throttle_classes = [AuthThrottle]

    @transaction.atomic
    def post(self, request):
        data = ChangePasswordSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = User.objects.select_for_update().get(pk=request.user.pk)
        current = data.validated_data['current_password']
        password = data.validated_data['password']
        if not user.is_active or not user.check_password(current):
            raise serializers.ValidationError({'current_password': 'Enter your current password.'})
        if password == current:
            raise serializers.ValidationError({'password': 'Choose a new password different from your current password.'})
        try:
            validate_password(password, user)
        except DjangoValidationError as error:
            raise serializers.ValidationError({'password': error.messages}) from error
        user.set_password(password)
        user.save(update_fields=['password'])
        audit(user, 'account.password_changed', user)
        return Response(status=204)


class LogoutView(APIView):
    def post(self, request):
        try:
            token = RefreshToken(request.data.get('refresh', ''))
            if str(token['user_id']) != str(request.user.pk):
                raise serializers.ValidationError('Invalid refresh token.')
            token.blacklist()
        except TokenError:
            raise serializers.ValidationError('Invalid refresh token.')
        return Response(status=204)


class StudentViewSet(viewsets.ModelViewSet):
    permission_classes = [IsStaffRole]
    serializer_class = StudentUpdateSerializer
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def get_queryset(self):
        from django.db.models import Q
        q = self.request.query_params.get('search', '')
        return visible_students(self.request.user).filter(Q(name__icontains=q) | Q(email__icontains=q)).order_by('name', 'id')

    def get_permissions(self):
        if self.action == 'create':
            return [IsManager()]
        return super().get_permissions()

    @transaction.atomic
    def create(self, request):
        data = InviteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            student = User.objects.create_user(**data.validated_data, role='student', branch_id=home_branch(request.user))
        except IntegrityError:
            raise serializers.ValidationError({'email': 'This email already has an account.'})
        audit(request.user, 'student.access_granted', student)
        return Response({'student': self.get_serializer(student).data,
                         'detail': 'Account created. Sign in with the account email and password.'}, status=201)

    def perform_update(self, serializer):
        student = serializer.save()
        if not student.is_active:
            student.set_unusable_password()  # Revoke existing JWT sessions as well.
            student.save(update_fields=['password'])
        audit(self.request.user, 'student.updated', student)

    @action(detail=False, methods=['post'], url_path='import-csv', permission_classes=[IsManager], parser_classes=[MultiPartParser])
    def import_csv(self, request):
        upload = request.FILES.get('file')
        if not upload or upload.size > 1024 * 1024:
            raise serializers.ValidationError('Upload a CSV file up to 1 MB.')
        try:
            reader = csv.DictReader(io.StringIO(upload.read().decode('utf-8-sig'), newline=''), strict=True)
            headers = reader.fieldnames or []
            required = {'name', 'email'}
            allowed = required | {'phone', 'mode', 'language'}
            if not required.issubset(headers) or not set(headers).issubset(allowed) or len(set(headers)) != len(headers):
                raise serializers.ValidationError('Use name and email headers with optional phone, mode, and language.')
            records = []
            emails = set()
            for row in reader:
                if len(records) >= 500:
                    raise serializers.ValidationError('Import up to 500 students at a time.')
                if None in row or None in row.values():
                    raise serializers.ValidationError(f'Row {reader.line_num} does not match the CSV headers.')
                data = InviteSerializer(data=row)
                if not data.is_valid():
                    raise serializers.ValidationError({'row': reader.line_num, 'fields': data.errors})
                email = data.validated_data['email']
                if email in emails:
                    raise serializers.ValidationError(f'Duplicate email on row {reader.line_num}.')
                emails.add(email)
                records.append(data.validated_data)
        except (UnicodeDecodeError, csv.Error) as error:
            raise serializers.ValidationError('Upload a valid UTF-8 CSV file.') from error
        if not records:
            raise serializers.ValidationError('The CSV contains no students.')
        if User.objects.filter(email__in=emails).exists():
            raise serializers.ValidationError('One or more email addresses already have an account.')
        try:
            with transaction.atomic():
                for record in records:
                    student = User.objects.create_user(**record, role='student', branch_id=home_branch(request.user))
                    audit(request.user, 'student.imported', student)
        except IntegrityError as error:
            raise serializers.ValidationError('One or more email addresses already have an account.') from error
        return Response({'created': len(records)}, status=201)

    @action(detail=True, methods=['post'], url_path='set-password', permission_classes=[IsManager])
    @transaction.atomic
    def set_password(self, request, pk=None):
        student = self.get_object()
        if not student.is_active or student.has_usable_password():
            raise serializers.ValidationError('Initial passwords can only be set for active students without a password.')
        password = AccountPasswordField().run_validation(request.data.get('password', serializers.empty))
        previous_password = student.password
        student.set_password(password)
        if not User.objects.filter(pk=student.pk, is_active=True, password=previous_password).update(
            password=student.password, failed_login_attempts=0, login_locked_until=None
        ):
            raise serializers.ValidationError('The student account changed. Reload and try again.')
        audit(request.user, 'student.initial_password_set', student)
        return Response(status=204)

    @action(detail=True, methods=['get', 'post'], permission_classes=[IsManager], parser_classes=[MultiPartParser])
    def documents(self, request, pk=None):
        student = self.get_object()
        if request.method == 'GET':
            return Response(list(student.documents.order_by('-created_at').values('id', 'name', 'created_at')))
        upload = request.FILES.get('file')
        if not upload or not 0 < upload.size <= 5 * 1024 * 1024 or len(upload.name) > 180:
            raise serializers.ValidationError('Upload a document up to 5 MB with a filename of up to 180 characters.')
        with transaction.atomic():
            document = student.documents.create(name=upload.name, content=upload.read())
            audit(request.user, 'student.document_added', student, document_id=document.pk)
        return Response({'id': document.pk, 'name': document.name, 'created_at': document.created_at}, status=201)

    @action(detail=True, methods=['get'], url_path=r'documents/(?P<document_id>[0-9]+)', permission_classes=[IsManager])
    def document_download(self, request, pk=None, document_id=None):
        student = self.get_object()
        document = get_object_or_404(student.documents, pk=document_id)
        response = FileResponse(io.BytesIO(document.content), filename=document.name, as_attachment=True,
                                content_type='application/octet-stream')
        response['Cache-Control'] = 'private, no-store'
        return response


class StaffViewSet(viewsets.ModelViewSet):
    permission_classes = [IsManager]
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def get_serializer_class(self):
        from .serializers import StaffSerializer
        return StaffSerializer

    def get_queryset(self):
        roles = ['trainer', 'sales', 'admin', 'mentor'] if self.request.user.role == 'admin' else ['trainer']
        return User.objects.filter(role__in=roles).order_by('name', 'id')

    def perform_create(self, serializer):
        user = serializer.save()
        audit(self.request.user, 'staff.access_granted', user)

    def perform_update(self, serializer):
        user = serializer.save()
        if not user.is_active:
            user.set_unusable_password()
            user.save(update_fields=['password'])
        audit(self.request.user, 'staff.updated', user)


class MentorDirectoryView(APIView):
    permission_classes = [IsManager]

    def get(self, request):
        mentors = User.objects.filter(role='mentor', is_active=True).order_by('name', 'id')
        return Response(list(mentors.values('id', 'name')))


class MentorDashboardView(APIView):
    def get(self, request):
        if request.user.role != 'mentor':
            return Response({'detail': 'Mentor access required.'}, status=403)
        mentor = request.user
        students = mentor.mentees.filter(is_active=True, role='student').order_by('name', 'id')
        batches = mentor.mentored_batches.filter(is_active=True, course__is_active=True).order_by('title', 'id')
        return Response({
            'students': list(students.values('id', 'name')),
            'batches': [
                {
                    'id': batch.pk,
                    'title': batch.title,
                    'course': batch.course.title,
                    'students': [
                        {'id': member.student_id, 'name': member.student.name}
                        for member in batch.memberships.all()
                        if member.is_active and member.student.is_active
                    ],
                }
                for batch in batches.select_related('course').prefetch_related('memberships__student')
            ],
        })
