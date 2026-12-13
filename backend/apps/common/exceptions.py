"""Global DRF exception formatting for the versioned API."""

import logging
import re
import traceback

from django.conf import settings
from rest_framework.exceptions import ErrorDetail
from rest_framework.views import exception_handler as drf_exception_handler

from apps.common.responses import error_response


logger = logging.getLogger(__name__)

_ERROR_CODES = {
    400: 'validation_error',
    401: 'authentication_error',
    403: 'permission_denied',
    404: 'not_found',
    405: 'method_not_allowed',
    406: 'not_acceptable',
    409: 'conflict',
    429: 'throttled',
}

_ERROR_MESSAGES = {
    401: 'Authentication credentials were not provided or are invalid.',
    403: 'You do not have permission to perform this action.',
    404: 'The requested resource was not found.',
    405: 'The HTTP method is not allowed for this endpoint.',
    406: 'The requested response format is not available.',
    409: 'The request conflicts with the current state of the resource.',
    429: 'Too many requests. Please try again later.',
}


_SENSITIVE_VALUE_PATTERNS = (
    re.compile(
        r'(?i)(\b(?:api[_-]?key|api[_-]?secret|password|secret[_-]?key|token|signature|authorization|cookie)\b\s*[:=]\s*)([^\s,;]+)'
    ),
    re.compile(r'(?i)\bBearer\s+[^\s,;]+'),
    re.compile(r'(?i)\bcloudinary://[^\s,;]+'),
    re.compile(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b'),
)


def _redact_sensitive_text(value):
    """Remove credential-like values before a traceback reaches deployment logs."""

    redacted = value
    for pattern in _SENSITIVE_VALUE_PATTERNS:
        if not pattern.groups:
            redacted = pattern.sub('[REDACTED]', redacted)
        else:
            redacted = pattern.sub(r'\1[REDACTED]', redacted)
    return redacted


def _log_unhandled_exception(exc, request):
    """Log a useful traceback without logging request bodies, headers, or secrets."""

    request_path = getattr(request, 'path', '<unknown>')
    safe_traceback = _redact_sensitive_text(
        ''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    )
    logger.error(
        'Unhandled API exception of type %s on %s %s.\n%s',
        type(exc).__name__,
        getattr(request, 'method', '<unknown>'),
        request_path,
        safe_traceback,
    )


def _plain_value(value):
    if isinstance(value, ErrorDetail):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _plain_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain_value(item) for item in value]
    return value


def _message_and_details(data, status_code):
    plain_data = _plain_value(data)

    if status_code == 400:
        return 'Request validation failed.', plain_data

    if status_code == 401:
        # Never reflect whether an email exists or whether an account is inactive.
        return _ERROR_MESSAGES[401], None

    if status_code == 403:
        # PermissionDenied is also used for CSRF failures. Do not expose the
        # middleware/check implementation or its request-specific reason.
        return _ERROR_MESSAGES[403], None

    if isinstance(plain_data, dict) and 'detail' in plain_data:
        message = str(plain_data['detail'])
        details = {
            key: value
            for key, value in plain_data.items()
            if key not in {'detail', 'code'}
        }
        return message, details or None

    return _ERROR_MESSAGES.get(status_code, 'The request could not be completed.'), plain_data


def custom_exception_handler(exc, context):
    """Format handled DRF errors while preserving status codes and headers.

    DRF's native handler remains the source of truth for exception classification,
    authentication headers, throttling headers, and HTTP status codes. Unknown
    exceptions are allowed to propagate in development, while production receives
    a generic response without implementation details.
    """

    response = drf_exception_handler(exc, context)
    if response is None:
        if settings.DEBUG:
            _log_unhandled_exception(exc, context.get('request'))
            return None
        # Keep the response generic, but retain a redacted traceback in server
        # logs so provider failures such as Cloudinary HTTP 403 responses can be
        # diagnosed without logging request data, credentials, or JWT cookies.
        _log_unhandled_exception(exc, context.get('request'))
        return error_response(
            code='server_error',
            message='An unexpected server error occurred.',
            details=None,
            status=500,
        )

    status_code = response.status_code
    code = _ERROR_CODES.get(status_code, 'api_error')
    message, details = _message_and_details(response.data, status_code)

    # Mutating the native DRF response preserves headers such as WWW-Authenticate,
    # Retry-After, and Allow, as well as DRF's normal status handling.
    response.data = {
        'success': False,
        'error': {
            'code': code,
            'message': message,
            'details': details,
        },
    }
    return response
