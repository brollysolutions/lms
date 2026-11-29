from django.db import transaction, IntegrityError
from datetime import timedelta
from django.contrib.auth.hashers import check_password, make_password
from django.utils import timezone
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import generics, serializers, viewsets
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.views import TokenRefreshView
from core.api import AuthThrottle
from core.access import IsStaffRole, IsManager, visible_students
from core.models import audit
from .models import User
from .serializers import UserSerializer, InviteSerializer, StudentUpdateSerializer, AccessRefreshSerializer, ChangePasswordSerializer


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
            student = User.objects.create_user(**data.validated_data, role='student')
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


class StaffViewSet(viewsets.ModelViewSet):
    permission_classes = [IsManager]
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def get_serializer_class(self):
        from .serializers import StaffSerializer
        return StaffSerializer

    def get_queryset(self):
        roles = ['trainer', 'sales', 'admin'] if self.request.user.role == 'admin' else ['trainer']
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
