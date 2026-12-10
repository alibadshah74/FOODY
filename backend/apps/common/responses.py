"""Small response helpers shared by API views."""

from rest_framework.response import Response


def success_response(*, data=None, message=None, status=200, **metadata):
    """Return the standard success envelope without changing HTTP semantics."""

    payload = {
        'success': True,
        'data': data,
    }
    if message is not None:
        payload['message'] = message
    payload.update(metadata)
    return Response(payload, status=status)


def error_response(*, code, message, details=None, status=400):
    """Return the standard error envelope for non-DRF view-level failures."""

    return Response(
        {
            'success': False,
            'error': {
                'code': code,
                'message': message,
                'details': details,
            },
        },
        status=status,
    )
