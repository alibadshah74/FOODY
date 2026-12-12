"""JWT authentication that reads access tokens from secure cookies."""

from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework import exceptions
from rest_framework.authentication import CSRFCheck
from rest_framework.permissions import SAFE_METHODS
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.utils import aware_utcnow, datetime_to_epoch


SESSION_EXPIRY_CLAIM = 'session_expires_at'


class CookieJWTAuthentication(JWTAuthentication):
    """Authenticate with the access-token cookie and enforce CSRF protection."""

    def authenticate(self, request):
        raw_token = request.COOKIES.get(settings.AUTH_COOKIE_NAME)
        if not raw_token:
            return None

        validated_token = self.get_validated_token(raw_token)
        user = self.get_user(validated_token)
        if validated_token.get('session_version') != str(user.auth_session_version):
            raise exceptions.AuthenticationFailed('Authentication session is no longer valid.')
        session_expires_at = validated_token.get(SESSION_EXPIRY_CLAIM)
        if session_expires_at is not None:
            try:
                session_expired = datetime_to_epoch(aware_utcnow()) >= int(session_expires_at)
            except (TypeError, ValueError):
                session_expired = True
            if session_expired:
                raise exceptions.AuthenticationFailed('Authentication session has expired.')
        if request.method not in SAFE_METHODS:
            self.enforce_csrf(request)
        return user, validated_token

    def enforce_csrf(self, request):
        check = CSRFCheck(lambda _: None)
        # APIClient disables Django middleware checks for convenience. This
        # helper is an application-level invariant for cookie-authenticated
        # state changes, so do not let that test-only flag bypass it.
        had_test_bypass = hasattr(request, '_dont_enforce_csrf_checks')
        test_bypass = getattr(request, '_dont_enforce_csrf_checks', None)
        request._dont_enforce_csrf_checks = False
        try:
            check.process_request(request)
            reason = check.process_view(request, None, (), {})
        finally:
            if had_test_bypass:
                request._dont_enforce_csrf_checks = test_bypass
            else:
                del request._dont_enforce_csrf_checks
        if reason:
            raise exceptions.PermissionDenied(f'CSRF Failed: {reason}')


class CookieJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    """Describe the HTTP-only access-token cookie used by the API."""

    target_class = 'apps.accounts.authentication.CookieJWTAuthentication'
    name = 'CookieJWTAuth'

    def get_security_definition(self, auto_schema):
        return {
            'type': 'apiKey',
            'in': 'cookie',
            'name': settings.AUTH_COOKIE_NAME,
            'description': (
                'HTTP-only access-token cookie. Unsafe requests also require '
                'the X-CSRFToken header obtained from the /accounts/csrf/ endpoint.'
            ),
        }
