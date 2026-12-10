"""Global DRF exception formatting for the versioned API."""

import logging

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
            logger.exception('Unhandled API exception.')
            return None
        # Do not include exception text, request data, or tracebacks in production
        # logs because third-party exceptions can contain connection details.
        logger.error('Unhandled API exception of type %s.', type(exc).__name__)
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
