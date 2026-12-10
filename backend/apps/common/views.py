"""Health and readiness endpoints independent of domain business logic."""

import logging

from django.db import connection
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny

from apps.common.responses import error_response, success_response
from apps.common.schemas import (
    ErrorResponseSerializer,
    HealthResponseSerializer,
    ReadinessResponseSerializer,
)


logger = logging.getLogger(__name__)


@extend_schema(
    tags=['Common'],
    operation_id='healthCheck',
    summary='Check API process health',
    responses={200: HealthResponseSerializer},
)
@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def health(request):
    """Report whether the API process is running."""

    return success_response(data={'status': 'ok'}, message='Service is healthy.')


@extend_schema(
    tags=['Common'],
    operation_id='readinessCheck',
    summary='Check API and database readiness',
    responses={
        200: ReadinessResponseSerializer,
        503: OpenApiResponse(
            response=ErrorResponseSerializer,
            description='The configured PostgreSQL database is unavailable.',
        ),
    },
)
@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def readiness(request):
    """Report whether the API can reach its configured PostgreSQL database."""

    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
    except Exception:
        # The response intentionally contains no driver details, credentials, or
        # connection strings. Avoid logging the driver exception because it may
        # include connection details supplied by a hosting provider.
        logger.warning('Database readiness check failed.')
        return error_response(
            code='service_unavailable',
            message='The database is not ready.',
            details=None,
            status=503,
        )

    return success_response(
        data={
            'status': 'ready',
            'checks': {'database': 'ok'},
        },
        message='Service is ready.',
    )
