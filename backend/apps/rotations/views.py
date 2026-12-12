from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated

from apps.accounts.authentication import CookieJWTAuthentication
from apps.accounts.image_processing import profile_image_url
from apps.common.responses import error_response, success_response
from apps.common.schemas import ErrorResponseSerializer
from apps.groups.models import Group, GroupMembership
from apps.groups.throttles import GroupResolutionRateThrottle

from .serializers import GroupRotationDetailResponseEnvelopeSerializer
from .services import RotationRetrievalError, get_group_rotation_detail_state


@extend_schema(
    tags=['Rotations'],
    operation_id='retrieveGroupRotation',
    summary='Retrieve an authorized group rotation',
    description=(
        'Returns the persisted rotation for an active group member. The response '
        'includes immutable order, historical payer state, operational payer state, '
        'next payer, version, and lifecycle availability. Archived and exited-member '
        'groups expose historical state but cannot be used for payment operations.'
    ),
    parameters=[
        OpenApiParameter(
            name='group_id',
            type=OpenApiTypes.UUID,
            location=OpenApiParameter.PATH,
            description='UUID of the requested group.',
        ),
    ],
    responses={
        200: GroupRotationDetailResponseEnvelopeSerializer,
        401: OpenApiResponse(
            response=ErrorResponseSerializer,
            examples=[OpenApiExample(
                'Unauthenticated',
                value={'success': False, 'error': {'code': 'authentication_required', 'message': 'Authentication credentials were not provided.', 'details': None}},
                status_codes=['401'],
            )],
        ),
        404: OpenApiResponse(
            response=ErrorResponseSerializer,
            examples=[OpenApiExample(
                'Unauthorized group',
                value={'success': False, 'error': {'code': 'not_found', 'message': 'Group not found.', 'details': None}},
                status_codes=['404'],
            )],
        ),
        409: ErrorResponseSerializer,
        429: ErrorResponseSerializer,
    },
)
@api_view(['GET'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
@throttle_classes([GroupResolutionRateThrottle])
def retrieve_group_rotation(request, group_id):
    """Return persisted rotation information to an active group member only."""

    group = (
        Group.objects.select_related('first_payer')
        .filter(
            pk=group_id,
            memberships__user_id=request.user.pk,
            memberships__status=GroupMembership.Status.ACTIVE,
        )
        .first()
    )
    if group is None:
        # Keep nonexistent, nonmember, and exited-member access indistinguishable.
        raise NotFound('Group not found.')

    try:
        rotation = get_group_rotation_detail_state(group)
    except RotationRetrievalError:
        return error_response(
            code='conflict',
            message='The stored rotation state is inconsistent.',
            details={'reason': 'rotation_integrity_failure'},
            status=status.HTTP_409_CONFLICT,
        )

    first_payer_membership = (
        GroupMembership.objects.select_related('user')
        .filter(group_id=group.pk, user_id=group.first_payer_id)
        .first()
        if group.first_payer_id is not None
        else None
    )
    first_payer = (
        {
            'membership_id': first_payer_membership.id,
            'user_id': first_payer_membership.user_id,
            'display_name': first_payer_membership.user.name,
            'profile_image': profile_image_url(first_payer_membership.user),
            'membership_status': first_payer_membership.status,
        }
        if first_payer_membership is not None
        else None
    )

    data = GroupRotationDetailResponseEnvelopeSerializer({
        'success': True,
        'data': {
            'group_id': group.id,
            'lifecycle_status': group.status,
            'first_payer': first_payer,
            'rotation': rotation,
        },
        'message': 'Group rotation retrieved successfully.',
    }).data['data']
    return success_response(
        data=data,
        message='Group rotation retrieved successfully.',
        status=status.HTTP_200_OK,
    )
