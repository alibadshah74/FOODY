"""Payment confirmation API endpoints."""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated

from apps.accounts.authentication import CookieJWTAuthentication
from apps.common.responses import error_response, success_response
from apps.common.schemas import ErrorResponseSerializer

from .serializers import (
    PaymentConfirmationDataSerializer,
    PaymentConfirmationRequestSerializer,
    PaymentConfirmationResponseEnvelopeSerializer,
    PaymentHistoryItemSerializer,
    PaymentHistoryResponseEnvelopeSerializer,
)
from .services import (
    PaymentConfirmationError,
    PaymentConfirmationReason,
    PaymentHistoryAccessError,
    confirm_payment,
    get_payment_history_queryset,
    payment_details_data,
)
from .throttles import PaymentConfirmationRateThrottle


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
    examples=[
        OpenApiExample(
            'Payment conflict',
            value={
                'success': False,
                'error': {
                    'code': 'conflict',
                    'message': 'Payment confirmation conflicts with the current group state.',
                    'details': {'reason': 'stale_version'},
                },
            },
            status_codes=['409'],
        ),
        OpenApiExample(
            'Unauthorized history',
            value={
                'success': False,
                'error': {
                    'code': 'not_found',
                    'message': 'Group not found.',
                    'details': None,
                },
            },
            status_codes=['404'],
        ),
    ],
)


_NOT_FOUND_REASONS = {
    PaymentConfirmationReason.GROUP_NOT_FOUND,
    PaymentConfirmationReason.NOT_MEMBER,
    PaymentConfirmationReason.MEMBERSHIP_INACTIVE,
    PaymentConfirmationReason.UNAUTHORIZED_REPLAY,
}
_CONFLICT_REASONS = {
    PaymentConfirmationReason.GROUP_UNAVAILABLE,
    PaymentConfirmationReason.ROTATION_UNINITIALIZED,
    PaymentConfirmationReason.ROTATION_INTEGRITY,
    PaymentConfirmationReason.CURRENT_PAYER_INACTIVE,
    PaymentConfirmationReason.STALE_VERSION,
    PaymentConfirmationReason.IDEMPOTENCY_CONFLICT,
    PaymentConfirmationReason.DATABASE_CONFLICT,
    PaymentConfirmationReason.ADVANCEMENT_MISMATCH,
}


def _payment_response_data(result):
    payment = result.payment
    snapshots = tuple(result.participant_snapshots)
    return _payment_details_data(
        payment,
        snapshots,
        replayed=result.replayed,
        rotation_version_before=result.rotation_version_before,
        rotation_version_after=result.rotation_version_after,
    )


def _payment_details_data(
    payment,
    snapshots,
    *,
    replayed=None,
    rotation_version_before=None,
    rotation_version_after=None,
):
    return payment_details_data(
        payment,
        snapshots,
        replayed=replayed,
        rotation_version_before=rotation_version_before,
        rotation_version_after=rotation_version_after,
    )


class PaymentHistoryPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 50


def _payment_history_response(request, queryset):
    paginator = PaymentHistoryPagination()
    page = paginator.paginate_queryset(queryset, request, view=None)
    data = {
        'count': paginator.page.paginator.count,
        'next': paginator.get_next_link(),
        'previous': paginator.get_previous_link(),
        'results': PaymentHistoryItemSerializer(
            [
                _payment_details_data(
                    payment,
                    tuple(payment.participant_snapshots.all()),
                )
                for payment in page
            ],
            many=True,
        ).data,
    }
    return success_response(
        data=data,
        message='Payment history retrieved successfully.',
        status=status.HTTP_200_OK,
    )


PAGE_PARAMETER = OpenApiParameter(
    name='page',
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    description='One-based page number.',
)
PAGE_SIZE_PARAMETER = OpenApiParameter(
    name='page_size',
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    description='Requested page size, capped at 50; defaults to 20.',
)


def _confirmation_error_response(exc):
    if exc.reason in _NOT_FOUND_REASONS:
        raise NotFound('The requested group was not found.') from exc
    if exc.reason == PaymentConfirmationReason.CURRENT_PAYER_MISMATCH:
        raise PermissionDenied('You are not allowed to confirm this payment.') from exc
    if exc.reason == PaymentConfirmationReason.INVALID_REQUEST:
        raise ValidationError({'non_field_errors': exc.messages}) from exc
    if exc.reason in _CONFLICT_REASONS:
        return error_response(
            code='conflict',
            message='Payment confirmation conflicts with the current group state.',
            details={'reason': exc.reason},
            status=status.HTTP_409_CONFLICT,
        )
    raise ValidationError({'non_field_errors': ['Payment confirmation failed.']}) from exc


@extend_schema(
    methods=['GET'],
    tags=['Transactions'],
    operation_id='listGroupPaymentHistory',
    summary='Retrieve authorized group payment history',
    description=(
        'Returns a read-only, paginated history for an authorized group member. '
        'Active members see the full history; exited members see only payments '
        'whose immutable snapshots contain their membership. Results are ordered '
        'by created_at descending and UUID descending, with page sizes from the '
        'default 20 up to the maximum 50.'
    ),
    parameters=[PAGE_PARAMETER, PAGE_SIZE_PARAMETER],
    responses={
        200: PaymentHistoryResponseEnvelopeSerializer,
        401: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
    },
)
@extend_schema(
    methods=['POST'],
    tags=['Transactions'],
    operation_id='confirmGroupPayment',
    summary='Confirm the current group payment and advance its rotation',
    description='Confirm one payment, or safely replay the original confirmation.',
    request=PaymentConfirmationRequestSerializer,
    parameters=[CSRF_HEADER],
    responses={
        200: PaymentConfirmationResponseEnvelopeSerializer,
        201: PaymentConfirmationResponseEnvelopeSerializer,
        400: ERROR_RESPONSE,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['GET', 'POST'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
@throttle_classes([PaymentConfirmationRateThrottle])
def confirm_group_payment(request, group_id):
    """Handle read-only history retrieval and payment confirmation."""

    if request.method == 'GET':
        try:
            queryset = get_payment_history_queryset(request.user, group_id)
        except PaymentHistoryAccessError as exc:
            raise NotFound('Group not found.') from exc
        try:
            return _payment_history_response(request, queryset)
        except PaymentConfirmationError as exc:
            return error_response(
                code='conflict',
                message='The stored payment history is inconsistent.',
                details={'reason': PaymentConfirmationReason.ROTATION_INTEGRITY},
                status=status.HTTP_409_CONFLICT,
            )

    request_serializer = PaymentConfirmationRequestSerializer(data=request.data)
    request_serializer.is_valid(raise_exception=True)

    try:
        result = confirm_payment(
            request.user,
            group_id,
            request_serializer.validated_data['normalized_request'],
        )
        data = PaymentConfirmationDataSerializer(
            _payment_response_data(result)
        ).data
    except PaymentConfirmationError as exc:
        return _confirmation_error_response(exc)
    except DjangoValidationError as exc:
        raise ValidationError({'non_field_errors': exc.messages}) from exc
    except IntegrityError as exc:
        return error_response(
            code='conflict',
            message='Payment confirmation conflicts with the current group state.',
            details={'reason': PaymentConfirmationReason.DATABASE_CONFLICT},
            status=status.HTTP_409_CONFLICT,
        )

    return success_response(
        data=data,
        message=(
            'Payment confirmation replayed successfully.'
            if result.replayed
            else 'Payment confirmed successfully.'
        ),
        status=status.HTTP_200_OK if result.replayed else status.HTTP_201_CREATED,
    )
