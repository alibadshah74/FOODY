"""Public account endpoints."""

import uuid
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import CharField, OuterRef, Q, Subquery
from django.middleware.csrf import get_token
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, OpenApiTypes, extend_schema
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.utils import aware_utcnow, datetime_to_epoch

from apps.common.responses import success_response
from apps.friendships.models import Friendship

from .serializers import (
    LoginResponseSerializer,
    InvalidRefreshTokenError,
    LoginSerializer,
    PasswordChangeResponseSerializer,
    PasswordChangeSerializer,
    CsrfTokenResponseSerializer,
    PasswordRecoveryResponseSerializer,
    PasswordRecoverySerializer,
    PasswordResetSerializer,
    ProfileReadSerializer,
    ProfileResponseSerializer,
    ProfileUpdateSerializer,
    RegistrationResponseSerializer,
    RegistrationSerializer,
    SafeUserSerializer,
    UserSearchQuerySerializer,
    UserSearchResponseSerializer,
    UserSearchResultSerializer,
)
from apps.common.schemas import ErrorResponseSerializer
from .throttles import (
    LoginRateThrottle,
    PasswordChangeRateThrottle,
    PasswordRecoveryRateThrottle,
    PasswordResetRateThrottle,
    UserSearchRateThrottle,
)


User = get_user_model()


CSRF_HEADER = OpenApiParameter(
    name='X-CSRFToken',
    type=OpenApiTypes.STR,
    location=OpenApiParameter.HEADER,
    required=True,
    description='CSRF token returned by GET /api/v1/accounts/csrf/.',
)

ERROR_RESPONSE = OpenApiResponse(
    response=ErrorResponseSerializer,
    description='Standard Foody error response.',
)

SESSION_EXPIRY_CLAIM = 'session_expires_at'


class UserSearchPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 50


def _set_auth_cookies(response, refresh):
    session_expires_at = _session_expires_at(refresh)
    now_epoch = datetime_to_epoch(aware_utcnow())
    access_token = refresh.access_token
    # A refresh near the absolute session boundary must not mint an access
    # token that survives beyond the seven-day session deadline.
    access_token['exp'] = min(access_token['exp'], session_expires_at)
    access_max_age = min(
        int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds()),
        max(0, session_expires_at - now_epoch),
    )
    refresh_max_age = min(
        int(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds()),
        max(0, session_expires_at - now_epoch),
    )
    response.set_cookie(
        settings.AUTH_COOKIE_NAME,
        str(access_token),
        max_age=access_max_age,
        httponly=settings.AUTH_COOKIE_HTTPONLY,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        path=settings.AUTH_COOKIE_PATH,
        domain=settings.AUTH_COOKIE_DOMAIN,
    )
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        str(refresh),
        max_age=refresh_max_age,
        httponly=settings.REFRESH_COOKIE_HTTPONLY,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
        path=settings.REFRESH_COOKIE_PATH,
        domain=settings.REFRESH_COOKIE_DOMAIN,
    )


def _clear_auth_cookies(response):
    """Expire auth cookies using the same attributes used when setting them."""

    expires = 'Thu, 01 Jan 1970 00:00:00 GMT'
    response.set_cookie(
        settings.AUTH_COOKIE_NAME,
        '',
        max_age=0,
        expires=expires,
        httponly=settings.AUTH_COOKIE_HTTPONLY,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        path=settings.AUTH_COOKIE_PATH,
        domain=settings.AUTH_COOKIE_DOMAIN,
    )
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        '',
        max_age=0,
        expires=expires,
        httponly=settings.REFRESH_COOKIE_HTTPONLY,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
        path=settings.REFRESH_COOKIE_PATH,
        domain=settings.REFRESH_COOKIE_DOMAIN,
    )


def _enforce_csrf(request):
    # Cookie-backed state changes must be protected even when the access token
    # has expired or is not present anymore.
    from .authentication import CookieJWTAuthentication

    CookieJWTAuthentication().enforce_csrf(request)


def _get_active_refresh_token(request):
    raw_token = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
    if not raw_token:
        raise InvalidRefreshTokenError()

    try:
        refresh = RefreshToken(raw_token)
        user_id = refresh.payload.get(api_settings.USER_ID_CLAIM)
        user = User.objects.get(pk=user_id)
    except (TokenError, TypeError, ValueError, User.DoesNotExist) as exc:
        raise InvalidRefreshTokenError() from exc

    if (
        not user.is_active
        or refresh.payload.get('session_version') != str(user.auth_session_version)
    ):
        raise InvalidRefreshTokenError()
    if datetime_to_epoch(aware_utcnow()) >= _session_expires_at(refresh):
        raise InvalidRefreshTokenError()
    return refresh, user


def _new_refresh_token(user):
    refresh = RefreshToken.for_user(user)
    refresh['session_version'] = str(user.auth_session_version)
    refresh[SESSION_EXPIRY_CLAIM] = datetime_to_epoch(
        aware_utcnow() + settings.JWT_SESSION_MAX_DURATION
    )
    return refresh


def _session_expires_at(token):
    """Return the absolute session deadline, including for pre-deployment tokens."""

    claim = token.payload.get(SESSION_EXPIRY_CLAIM)
    if claim is not None:
        try:
            return int(claim)
        except (TypeError, ValueError) as exc:
            raise InvalidRefreshTokenError() from exc

    # Refresh tokens issued before the absolute-session claim was introduced
    # remain compatible, but their original iat still bounds them to seven days.
    issued_at = token.payload.get('iat')
    try:
        return int(issued_at) + int(settings.JWT_SESSION_MAX_DURATION.total_seconds())
    except (TypeError, ValueError) as exc:
        raise InvalidRefreshTokenError() from exc


def _revoke_user_sessions(user):
    """Invalidate access tokens and blacklist every outstanding refresh token."""

    user.auth_session_version = uuid.uuid4()
    user.save(update_fields=['auth_session_version'])
    for outstanding_token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=outstanding_token)


def _password_reset_link(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    query = urlencode({'uid': uid, 'token': token})
    return f'{settings.PASSWORD_RESET_FRONTEND_URL}?{query}'


def _send_password_reset_email(user):
    # Keep this function free of logging: the reset URL contains a secret token.
    reset_link = _password_reset_link(user)
    send_mail(
        subject='Reset your Foody password',
        message=(
            'We received a request to reset your Foody password. '
            f'Use this link within the allowed time: {reset_link}\n\n'
            'If you did not request this, you can ignore this email.'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=True,
    )


@extend_schema(
    tags=['Accounts'],
    operation_id='registerAccount',
    summary='Create a Foody account',
    request=RegistrationSerializer,
    responses={201: RegistrationResponseSerializer, 400: ERROR_RESPONSE, 429: ERROR_RESPONSE},
)
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def register(request):
    """Register an account and return its public profile data."""

    serializer = RegistrationSerializer(data=request.data, context={'request': request})
    serializer.is_valid(raise_exception=True)
    user = serializer.save()

    return success_response(
        data=RegistrationSerializer(user, context={'request': request}).data,
        message='Account created successfully.',
        status=201,
    )


@extend_schema(
    tags=['Accounts'],
    operation_id='loginAccount',
    summary='Authenticate a Foody account',
    request=LoginSerializer,
    parameters=[CSRF_HEADER],
    responses={
        200: LoginResponseSerializer,
        400: ERROR_RESPONSE,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([LoginRateThrottle])
def login(request):
    """Authenticate an account and issue JWTs in HTTP-only cookies."""

    # Login establishes cookie-authenticated state, so it must be protected
    # against cross-site requests just like logout and token rotation.
    _enforce_csrf(request)
    serializer = LoginSerializer(data=request.data, context={'request': request})
    serializer.is_valid(raise_exception=True)
    user = serializer.validated_data['user']
    refresh = _new_refresh_token(user)

    # Ensure the browser receives a CSRF cookie for subsequent unsafe requests
    # authenticated with the access-token cookie.
    get_token(request)
    response = success_response(
        data=SafeUserSerializer(user, context={'request': request}).data,
        message='Login successful.',
    )
    _set_auth_cookies(response, refresh)
    return response


@extend_schema(
    tags=['Accounts'],
    operation_id='requestPasswordReset',
    summary='Request a password reset email',
    request=PasswordRecoverySerializer,
    responses={200: PasswordRecoveryResponseSerializer, 400: ERROR_RESPONSE, 429: ERROR_RESPONSE},
)
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([PasswordRecoveryRateThrottle])
def password_forgot(request):
    """Send a recovery link without disclosing whether the account exists."""

    serializer = PasswordRecoverySerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    email = User.objects.normalize_email(serializer.validated_data['email'])
    user = User.objects.filter(email=email, is_active=True).first()
    if user is not None:
        _send_password_reset_email(user)

    return success_response(
        data=None,
        message='If an account exists for that email, a password reset link has been sent.',
    )


@extend_schema(
    tags=['Accounts'],
    operation_id='resetPassword',
    summary='Reset a password with a valid recovery token',
    request=PasswordResetSerializer,
    responses={200: PasswordRecoveryResponseSerializer, 400: ERROR_RESPONSE, 429: ERROR_RESPONSE},
)
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([PasswordResetRateThrottle])
def password_reset(request):
    """Consume a Django password-reset token exactly once."""

    serializer = PasswordResetSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    new_password = serializer.validated_data['new_password']
    user_id = serializer.validated_data['user'].pk

    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user_id)
        # Recheck after acquiring the row lock so concurrent requests cannot
        # consume the same token successfully.
        if (
            not user.is_active
            or not default_token_generator.check_token(user, serializer.validated_data['token'])
        ):
            raise ValidationError({'reset': 'Invalid or expired password reset link.'})
        user.set_password(new_password)
        user.save(update_fields=['password'])
        _revoke_user_sessions(user)

    response = success_response(data=None, message='Password reset successfully.')
    _clear_auth_cookies(response)
    return response


@extend_schema(
    tags=['Accounts'],
    operation_id='changePassword',
    summary='Change the authenticated user password',
    request=PasswordChangeSerializer,
    parameters=[CSRF_HEADER],
    responses={
        200: PasswordChangeResponseSerializer,
        400: ERROR_RESPONSE,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@throttle_classes([PasswordChangeRateThrottle])
def password_change(request):
    """Change the current password after verifying the existing password."""

    serializer = PasswordChangeSerializer(
        data=request.data,
        context={'request': request},
    )
    serializer.is_valid(raise_exception=True)

    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=request.user.pk)
        # Verify again under the lock in case another password change won a
        # race after authentication but before this write.
        if not user.check_password(serializer.validated_data['current_password']):
            raise ValidationError({'current_password': 'Current password is incorrect.'})
        user.set_password(serializer.validated_data['new_password'])
        user.save(update_fields=['password'])
        _revoke_user_sessions(user)

    response = success_response(data=None, message='Password changed successfully.')
    _clear_auth_cookies(response)
    return response


@extend_schema(
    methods=['GET'],
    tags=['Accounts'],
    operation_id='getProfile',
    summary='Retrieve or update the authenticated user profile',
    request=None,
    responses={200: ProfileResponseSerializer},
)
@extend_schema(
    methods=['PUT'],
    tags=['Accounts'],
    operation_id='replaceProfile',
    summary='Retrieve or update the authenticated user profile',
    request=ProfileUpdateSerializer,
    parameters=[CSRF_HEADER],
    responses={200: ProfileResponseSerializer, 400: ERROR_RESPONSE, 401: ERROR_RESPONSE, 403: ERROR_RESPONSE},
)
@extend_schema(
    methods=['PATCH'],
    tags=['Accounts'],
    operation_id='updateProfile',
    summary='Retrieve or update the authenticated user profile',
    request=ProfileUpdateSerializer,
    parameters=[CSRF_HEADER],
    responses={200: ProfileResponseSerializer, 400: ERROR_RESPONSE, 401: ERROR_RESPONSE, 403: ERROR_RESPONSE},
)
@api_view(['GET', 'PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def profile(request):
    """Retrieve or update only the profile belonging to the access-token user."""

    if request.method == 'GET':
        return success_response(
            data=ProfileReadSerializer(request.user, context={'request': request}).data,
            message='Profile retrieved successfully.',
        )

    serializer = ProfileUpdateSerializer(
        instance=request.user,
        data=request.data,
        partial=request.method == 'PATCH',
        context={'request': request},
    )
    serializer.is_valid(raise_exception=True)
    user = serializer.save()

    return success_response(
        data=ProfileReadSerializer(user, context={'request': request}).data,
        message='Profile updated successfully.',
    )


@extend_schema(
    tags=['Users'],
    operation_id='searchUsers',
    summary='Search active users by name or email',
    parameters=[
        OpenApiParameter(
            name='q',
            type=OpenApiTypes.STR,
            location=OpenApiParameter.QUERY,
            required=True,
            description='At least two characters from a user name or email address.',
        ),
        OpenApiParameter(
            name='page',
            type=OpenApiTypes.INT,
            location=OpenApiParameter.QUERY,
            required=False,
        ),
        OpenApiParameter(
            name='page_size',
            type=OpenApiTypes.INT,
            location=OpenApiParameter.QUERY,
            required=False,
            description='Number of results per page, up to 50.',
        ),
    ],
    responses={
        200: UserSearchResponseSerializer,
        400: ERROR_RESPONSE,
        401: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
@throttle_classes([UserSearchRateThrottle])
def user_search(request):
    """Return public profiles matching the authenticated user's search query."""

    query_serializer = UserSearchQuerySerializer(data=request.query_params)
    query_serializer.is_valid(raise_exception=True)
    query = query_serializer.validated_data['q']

    friendship_status = Friendship.objects.filter(
        Q(sender_id=request.user.pk, receiver_id=OuterRef('pk'))
        | Q(sender_id=OuterRef('pk'), receiver_id=request.user.pk)
    ).order_by('-updated_at').values('status')[:1]

    queryset = (
        User.objects.filter(is_active=True)
        .exclude(pk=request.user.pk)
        .filter(Q(name__icontains=query) | Q(email__icontains=query))
        .annotate(
            friendship_status=Subquery(
                friendship_status,
                output_field=CharField(),
            )
        )
        .only('id', 'name', 'profile_image')
        .order_by('name', 'id')
    )

    paginator = UserSearchPagination()
    page = paginator.paginate_queryset(queryset, request, view=None)
    results = UserSearchResultSerializer(
        page,
        many=True,
        context={'request': request},
    ).data

    return success_response(
        data={
            'count': paginator.page.paginator.count,
            'next': paginator.get_next_link(),
            'previous': paginator.get_previous_link(),
            'results': results,
        },
        message='User search results retrieved successfully.',
    )


@extend_schema(
    tags=['Accounts'],
    operation_id='refreshAccessToken',
    summary='Refresh the access token',
    request=None,
    auth=[{'CookieJWTAuth': []}],
    parameters=[CSRF_HEADER],
    responses={200: LoginResponseSerializer, 401: ERROR_RESPONSE, 403: ERROR_RESPONSE},
)
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def refresh(request):
    """Rotate the refresh token and issue a new access-token cookie."""

    refresh_token, user = _get_active_refresh_token(request)
    _enforce_csrf(request)

    with transaction.atomic():
        session_expires_at = _session_expires_at(refresh_token)
        # Blacklist the submitted token before changing its payload. The
        # rotated token receives a new JTI and is registered as outstanding.
        refresh_token.blacklist()
        refresh_token.set_jti()
        refresh_token.set_exp()
        refresh_token.set_iat()
        refresh_token['session_version'] = str(user.auth_session_version)
        refresh_token[SESSION_EXPIRY_CLAIM] = session_expires_at
        refresh_token['exp'] = min(refresh_token['exp'], refresh_token[SESSION_EXPIRY_CLAIM])
        refresh_token.outstand()

        response = success_response(
            data=SafeUserSerializer(user, context={'request': request}).data,
            message='Session refreshed.',
        )
        _set_auth_cookies(response, refresh_token)
        return response


@extend_schema(
    tags=['Accounts'],
    operation_id='verifyAuthentication',
    summary='Verify the current browser session',
    responses={200: LoginResponseSerializer, 401: ERROR_RESPONSE},
)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def verify(request):
    """Validate the access-token cookie for frontend session restoration."""

    return success_response(
        data=SafeUserSerializer(request.user, context={'request': request}).data,
        message='Authentication is valid.',
    )


@extend_schema(
    tags=['Accounts'],
    operation_id='logoutAccount',
    summary='Revoke the current refresh token and clear auth cookies',
    request=None,
    auth=[{'CookieJWTAuth': []}],
    parameters=[CSRF_HEADER],
    responses={200: PasswordRecoveryResponseSerializer, 403: ERROR_RESPONSE},
)
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def logout(request):
    """Revoke a valid refresh token and always expire both auth cookies."""

    # Enforce CSRF even when the submitted cookie is missing or malformed. A
    # logout request is harmless in that case, but keeping one invariant for
    # every state-changing cookie endpoint prevents future regressions.
    _enforce_csrf(request)
    raw_token = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
    if raw_token:
        try:
            refresh_token = RefreshToken(raw_token)
        except (TokenError, TypeError, ValueError):
            refresh_token = None

        if refresh_token is not None:
            refresh_token.blacklist()

    response = success_response(data=None, message='Logged out successfully.')
    _clear_auth_cookies(response)
    return response


@extend_schema(
    tags=['Accounts'],
    operation_id='bootstrapCsrfToken',
    summary='Bootstrap a CSRF token for browser clients',
    responses={200: CsrfTokenResponseSerializer},
)
@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def csrf(request):
    """Set and return the non-HTTP-only CSRF token used for cookie auth."""

    return success_response(
        data={'csrf_token': get_token(request)},
        message='CSRF token ready.',
    )


# Keep the action-oriented aliases available for existing API clients while
# giving each documented route a stable, unique operation ID. Reusing the
# decorated primary view directly makes drf-spectacular see two routes with
# the same operation ID.
@extend_schema(
    tags=['Accounts'],
    operation_id='legacyRequestPasswordReset',
    summary='Request a password reset email (legacy route)',
    request=PasswordRecoverySerializer,
    responses={200: PasswordRecoveryResponseSerializer, 400: ERROR_RESPONSE, 429: ERROR_RESPONSE},
)
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([PasswordRecoveryRateThrottle])
def password_forgot_alias(request):
    return password_forgot(request)


@extend_schema(
    tags=['Accounts'],
    operation_id='legacyResetPassword',
    summary='Reset a password with a valid recovery token (legacy route)',
    request=PasswordResetSerializer,
    responses={200: PasswordRecoveryResponseSerializer, 400: ERROR_RESPONSE, 429: ERROR_RESPONSE},
)
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([PasswordResetRateThrottle])
def password_reset_alias(request):
    return password_reset(request)


@extend_schema(
    tags=['Accounts'],
    operation_id='legacyChangePassword',
    summary='Change the authenticated user password (legacy route)',
    request=PasswordChangeSerializer,
    parameters=[CSRF_HEADER],
    responses={
        200: PasswordChangeResponseSerializer,
        400: ERROR_RESPONSE,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@throttle_classes([PasswordChangeRateThrottle])
def password_change_alias(request):
    return password_change(request)
