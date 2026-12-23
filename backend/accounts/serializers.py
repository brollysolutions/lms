from rest_framework import serializers
from django.core.validators import RegexValidator
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.utils import get_md5_hash_password
from rest_framework.exceptions import AuthenticationFailed
from .models import User


class UserSerializer(serializers.ModelSerializer):
    can_change_password = serializers.SerializerMethodField()
    branch_name = serializers.CharField(source='branch.name', read_only=True, default=None)
    head_of = serializers.SerializerMethodField()

    def get_can_change_password(self, user):
        return user.has_usable_password()

    def get_head_of(self, user):
        if user.role != 'sales':
            return []
        return list(user.headed_branches.filter(is_active=True).values('id', 'name'))

    class Meta:
        model = User
        fields = ['id', 'email', 'name', 'role', 'is_active', 'bio', 'created_at', 'can_change_password', 'branch_name', 'head_of']
        read_only_fields = ['id', 'email', 'role', 'is_active', 'created_at']


class AccessRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        token = self.token_class(attrs['refresh'])
        user = User.objects.filter(pk=token.get(api_settings.USER_ID_CLAIM), is_active=True).first()
        if not user or token.get(api_settings.REVOKE_TOKEN_CLAIM) != get_md5_hash_password(user.password):
            raise AuthenticationFailed('Access has been revoked. Sign in again.')
        return super().validate(attrs)


class AccountPasswordField(serializers.CharField):
    def __init__(self, **kwargs):
        super().__init__(min_length=10, max_length=128, trim_whitespace=False, write_only=True, **kwargs)

    def run_validators(self, value):
        super().run_validators(value)
        try:
            validate_password(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error


def phone_field():
    return serializers.CharField(max_length=24, required=False, allow_blank=True, validators=[
        RegexValidator(r'^\+?[0-9][0-9 ()-]{5,23}$', 'Enter a valid phone number.'),
    ])


class InviteSerializer(serializers.Serializer):
    password = AccountPasswordField(required=False)
    name = serializers.CharField(max_length=120)
    email = serializers.EmailField()
    phone = phone_field()
    mode = serializers.ChoiceField(choices=User._meta.get_field('mode').choices, required=False, allow_blank=True)
    language = serializers.ChoiceField(choices=User._meta.get_field('language').choices, required=False, allow_blank=True)

    def validate_email(self, value):
        return value.strip().lower()


def branch_queryset():
    from courses.models import Branch
    return Branch.objects.filter(is_active=True)


class StudentUpdateSerializer(serializers.ModelSerializer):
    phone = phone_field()
    has_password = serializers.BooleanField(source='has_usable_password', read_only=True)
    mentor = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(role='mentor', is_active=True), allow_null=True, required=False)
    mentor_name = serializers.CharField(source='mentor.name', read_only=True, default=None)
    branch = serializers.PrimaryKeyRelatedField(queryset=branch_queryset(), allow_null=True, required=False)
    branch_name = serializers.CharField(source='branch.name', read_only=True, default=None)

    def validate_branch(self, value):
        from core.access import head_branches
        user = self.context['request'].user
        if user.role != 'admin' and (value is None or value.pk not in head_branches(user)):
            raise serializers.ValidationError('Only the admin, or the branch head for their own branch, sets a student branch.')
        return value

    def validate_mentor(self, value):
        if self.context['request'].user.role not in ('admin', 'sales'):
            raise serializers.ValidationError('Only admin and Admission Team can assign mentors.')
        return value

    def validate_admission_number(self, value):
        value = value.strip()
        if value and User.objects.filter(admission_number=value).exclude(pk=getattr(self.instance, 'pk', None)).exists():
            raise serializers.ValidationError('This admission number already belongs to another student.')
        return value

    class Meta:
        model = User
        fields = ['id', 'email', 'name', 'is_active', 'bio', 'created_at', 'mentor', 'mentor_name', 'phone', 'mode', 'language',
                  'admission_number', 'branch', 'branch_name', 'has_password']
        read_only_fields = ['id', 'email', 'created_at']

    def validate(self, attrs):
        if {'phone', 'mode', 'language', 'admission_number'} & attrs.keys() and self.context['request'].user.role not in ('admin', 'sales'):
            raise serializers.ValidationError('Only admin and Admission Team can edit these profile fields.')
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if self.context['request'].user.role == 'trainer' and data['phone']:
            data['phone'] = '••••' + ''.join(character for character in data['phone'] if character.isdigit())[-4:]
        return data


class EmailLoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField( max_length=128, trim_whitespace=False, write_only=True)


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)
    password = serializers.CharField(min_length=10, max_length=128, trim_whitespace=False, write_only=True)


def course_queryset():
    from courses.models import Course
    return Course.objects.all()


class StaffSerializer(serializers.ModelSerializer):
    password = AccountPasswordField(required=False)
    # Courses an Admission Team (sales) member handles. Only the admin assigns them.
    courses = serializers.PrimaryKeyRelatedField(source='admission_courses', many=True, required=False,
                                                 queryset=course_queryset())
    course_titles = serializers.SerializerMethodField()
    branch = serializers.PrimaryKeyRelatedField(queryset=branch_queryset(), allow_null=True, required=False)
    branch_name = serializers.CharField(source='branch.name', read_only=True, default=None)

    def get_course_titles(self, user):
        return [course.title for course in user.admission_courses.all()] if user.role == 'sales' else []

    def create(self, validated_data):
        courses = validated_data.pop('admission_courses', None)
        user = User.objects.create_user(**validated_data)
        if courses is not None:
            user.admission_courses.set(courses)
        return user

    def update(self, instance, validated_data):
        courses = validated_data.pop('admission_courses', None)
        if courses is not None:
            instance.admission_courses.set(courses)
        password = validated_data.pop('password', None)
        if password is not None:
            instance.set_password(password)
            instance.failed_login_attempts = 0
            instance.login_locked_until = None
        return super().update(instance, validated_data)

    class Meta:
        model = User
        fields = ['id', 'name', 'email', 'role', 'is_active', 'bio', 'created_at', 'password', 'courses', 'course_titles',
                  'branch', 'branch_name']
        read_only_fields = ['id', 'created_at']

    def validate(self, attrs):
        actor = self.context['request'].user
        if 'branch' in attrs and actor.role != 'admin':
            raise serializers.ValidationError('Only the admin assigns staff to branches.')
        if 'courses' not in self.initial_data:
            attrs.pop('admission_courses', None)
        elif actor.role != 'admin':
            raise serializers.ValidationError('Only the admin assigns courses to the Admission Team.')
        elif attrs.get('role', getattr(self.instance, 'role', None)) != 'sales':
            raise serializers.ValidationError('Courses are assigned to Admission Team members only.')
        role = attrs.get('role', getattr(self.instance, 'role', 'trainer'))
        if role not in (['trainer', 'sales', 'mentor'] if actor.role == 'admin' else ['trainer']):
            if not (self.instance and self.instance.pk == actor.pk and role == 'admin' and attrs.get('is_active', True)):
                raise serializers.ValidationError('Only the admin can manage Admission Team and mentor accounts.')
        if self.instance and role != self.instance.role:
            raise serializers.ValidationError('Staff roles cannot be changed.')
        if self.instance and attrs.get('email', self.instance.email).strip().lower() != self.instance.email:
            raise serializers.ValidationError('An existing sign-in email cannot be changed.')
        return attrs

    def validate_email(self, value):
        value = value.strip().lower()
        qs = User.objects.filter(email=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('This email already has access.')
        return value
