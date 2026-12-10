"""Serializers for public account operations."""

import binascii

from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.contrib.auth import authenticate
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework.exceptions import APIException
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken

from .models import User


MAX_PROFILE_IMAGE_SIZE = 5 * 1024 * 1024
ALLOWED_PROFILE_IMAGE_TYPES = {
    'image/gif',
    'image/jpeg',
    'image/png',
    'image/webp',
}


def validate_profile_image_file(value):
    """Apply the same conservative upload rules to every profile image path."""

    if value.size > MAX_PROFILE_IMAGE_SIZE:
        raise serializers.ValidationError('Profile image must be 5 MB or smaller.')

    content_type = getattr(value, 'content_type', None)
    if content_type not in ALLOWED_PROFILE_IMAGE_TYPES:
        raise serializers.ValidationError(
            'Profile image must be a JPEG, PNG, GIF, or WebP image.'
        )
    return value


class ProfileImageField(serializers.ImageField):
    """Validate the uploaded declaration before ImageField normalizes it."""

    def to_internal_value(self, data):
        # Django's image validation can replace the uploaded content type with
        # the type detected from the bytes. Check the client-declared type
        # first so unsupported upload formats cannot be re-labelled as PNG/JPEG.
        validate_profile_image_file(data)
        return super().to_internal_value(data)


class GenericAuthenticationError(APIException):
    """Authentication failure that remains a 401 on public endpoints."""

    status_code = 401
    default_detail = 'Invalid email or password.'
    default_code = 'authentication_failed'


class InvalidRefreshTokenError(APIException):
    """Generic refresh-token failure that never exposes token state."""

    status_code = 401
    default_detail = 'Invalid refresh token.'
    default_code = 'invalid_refresh_token'


class RegistrationSerializer(serializers.ModelSerializer):
    """Validate and create a new Foody account without exposing its password."""

    password = serializers.CharField(write_only=True, trim_whitespace=False)
    profile_image = ProfileImageField(required=False, allow_null=True)

    class Meta:
        model = User
        fields = (
            'id',
            'name',
            'email',
            'password',
            'profile_image',
            'date_joined',
            'is_active',
        )
        read_only_fields = ('id', 'date_joined', 'is_active')
        extra_kwargs = {
            'name': {'trim_whitespace': False},
        }

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Name cannot be blank.')
        return value

    def validate_email(self, value):
        normalized_email = User.objects.normalize_email(value)
        if User.objects.filter(email__iexact=normalized_email).exists():
            raise serializers.ValidationError('An account with this email already exists.')
        return normalized_email

    def validate_password(self, value):
        attrs = self.initial_data
        user = User(
            email=User.objects.normalize_email(attrs.get('email', '')),
            name=str(attrs.get('name', '')).strip(),
        )
        try:
            validate_password(value, user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return value

    def validate_profile_image(self, value):
        return validate_profile_image_file(value)

    def create(self, validated_data):
        password = validated_data.pop('password')
        try:
            with transaction.atomic():
                return User.objects.create_user(password=password, **validated_data)
        except IntegrityError as exc:
            # This also handles a race between the pre-check and the database
            # constraint without returning database details to the client.
            raise serializers.ValidationError(
                {'email': ['An account with this email already exists.']}
            ) from exc


class RegistrationResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = RegistrationSerializer()
    message = serializers.CharField()


class SafeUserSerializer(serializers.ModelSerializer):
    """Public user representation used by authenticated account responses."""

    class Meta:
        model = User
        # Account state, administrative flags, timestamps, and password data
        # are intentionally excluded from authentication responses.
        fields = ('id', 'name', 'email', 'profile_image')
        read_only_fields = fields


class ProfileReadSerializer(serializers.ModelSerializer):
    """Safe profile representation returned to the authenticated owner."""

    class Meta:
        model = User
        # Keep this contract limited to fields the profile screen can display.
        # Account state, permissions, timestamps, and password data are not
        # profile information and must not be exposed here.
        fields = ('id', 'name', 'email', 'profile_image')
        read_only_fields = fields


class ProfileUpdateSerializer(serializers.ModelSerializer):
    """Fields the authenticated user may change on their own profile."""

    profile_image = ProfileImageField(required=False, allow_null=True)

    class Meta:
        model = User
        fields = ('id', 'name', 'email', 'profile_image')
        read_only_fields = ('id', 'email')
        extra_kwargs = {
            'name': {'trim_whitespace': False},
        }

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Name cannot be blank.')
        return value

    def validate_profile_image(self, value):
        if value is None:
            return value
        return validate_profile_image_file(value)


class ProfileResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = ProfileReadSerializer()
    message = serializers.CharField()


class UserSearchQuerySerializer(serializers.Serializer):
    """Validate the public user-search query."""

    q = serializers.CharField(
        required=True,
        allow_blank=False,
        max_length=100,
        trim_whitespace=True,
    )

    def validate_q(self, value):
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError(
                'Search query must be at least 2 characters long.'
            )
        return value


class UserSearchResultSerializer(serializers.ModelSerializer):
    """Public user fields returned by user discovery."""

    friendship_status = serializers.CharField(read_only=True, allow_null=True)

    class Meta:
        model = User
        fields = ('id', 'name', 'profile_image', 'friendship_status')
        read_only_fields = fields


class UserSearchDataSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = UserSearchResultSerializer(many=True)


class UserSearchResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = UserSearchDataSerializer()
    message = serializers.CharField()


def _validate_new_password(value, user):
    try:
        validate_password(value, user=user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(exc.messages) from exc
    return value


class PasswordRecoverySerializer(serializers.Serializer):
    """Validate only the input needed to request a recovery email."""

    email = serializers.EmailField()


class PasswordRecoveryResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = serializers.JSONField(allow_null=True)
    message = serializers.CharField()


class CsrfTokenDataSerializer(serializers.Serializer):
    csrf_token = serializers.CharField()


class CsrfTokenResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = CsrfTokenDataSerializer()
    message = serializers.CharField()


class PasswordResetSerializer(serializers.Serializer):
    """Validate a Django password-reset token and replacement password."""

    uid = serializers.CharField()
    token = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password_confirmation = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):
        if attrs['new_password'] != attrs['new_password_confirmation']:
            raise serializers.ValidationError(
                {'new_password_confirmation': 'Passwords do not match.'}
            )

        try:
            user_id = force_str(urlsafe_base64_decode(attrs['uid']))
            user = User.objects.get(pk=user_id, is_active=True)
        except (
            TypeError,
            ValueError,
            OverflowError,
            UnicodeError,
            binascii.Error,
            User.DoesNotExist,
        ):
            raise serializers.ValidationError(
                {'reset': 'Invalid or expired password reset link.'}
            )

        if not default_token_generator.check_token(user, attrs['token']):
            raise serializers.ValidationError(
                {'reset': 'Invalid or expired password reset link.'}
            )

        try:
            _validate_new_password(attrs['new_password'], user)
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({'new_password': exc.detail}) from exc
        attrs['user'] = user
        return attrs


class PasswordChangeSerializer(serializers.Serializer):
    """Validate an authenticated password change against the current password."""

    current_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password_confirmation = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):
        user = self.context['request'].user
        if not user.check_password(attrs['current_password']):
            raise serializers.ValidationError(
                {'current_password': 'Current password is incorrect.'}
            )
        if attrs['new_password'] != attrs['new_password_confirmation']:
            raise serializers.ValidationError(
                {'new_password_confirmation': 'Passwords do not match.'}
            )
        if user.check_password(attrs['new_password']):
            raise serializers.ValidationError(
                {'new_password': 'New password must be different from the current password.'}
            )

        try:
            _validate_new_password(attrs['new_password'], user)
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({'new_password': exc.detail}) from exc
        return attrs


class PasswordChangeResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = serializers.JSONField(allow_null=True)
    message = serializers.CharField()


class LoginSerializer(serializers.Serializer):
    """Authenticate with email/password without returning token material."""

    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        email = User.objects.normalize_email(attrs['email'])
        user = authenticate(
            request=self.context.get('request'),
            email=email,
            password=attrs['password'],
        )
        if user is None:
            raise GenericAuthenticationError()

        attrs['user'] = user
        return attrs


class LoginResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = SafeUserSerializer()
    message = serializers.CharField()
