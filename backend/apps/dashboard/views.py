from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import IsAuthenticated

from apps.accounts.authentication import CookieJWTAuthentication
from apps.common.responses import success_response
from apps.common.schemas import ErrorResponseSerializer

from .serializers import DashboardResponseEnvelopeSerializer
from .services import build_dashboard_projection


ERROR_RESPONSE = OpenApiResponse(
    response=ErrorResponseSerializer,
    description='Standard Foody error response.',
    examples=[
        OpenApiExample(
            'Unauthenticated',
            value={
                'success': False,
                'error': {
                    'code': 'authentication_required',
                    'message': 'Authentication credentials were not provided.',
                    'details': None,
                },
            },
            status_codes=['401'],
        ),
    ],
)


@extend_schema(
    tags=['Dashboard'],
    operation_id='retrieveDashboard',
    summary='Retrieve the authenticated user dashboard',
    description=(
        'Returns a personalized read-only overview of the authenticated '
        'user\'s authorized groups, payment statistics and recent confirmed '
        'transactions. The response is bounded to ten group summaries and ten '
        'recent transactions; authorization is applied before aggregation.'
    ),
    responses={
        200: DashboardResponseEnvelopeSerializer,
        401: ERROR_RESPONSE,
    },
)
@api_view(['GET'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
def retrieve_dashboard(request):
    data = DashboardResponseEnvelopeSerializer({
        'success': True,
        'data': build_dashboard_projection(request.user, request),
        'message': 'Dashboard retrieved successfully.',
    }).data['data']
    return success_response(
        data=data,
        message='Dashboard retrieved successfully.',
        status=status.HTTP_200_OK,
    )
