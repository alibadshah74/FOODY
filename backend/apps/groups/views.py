"""Group resolution endpoint."""

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from django.utils import timezone

from apps.accounts.authentication import CookieJWTAuthentication
from apps.accounts.image_processing import profile_image_url
from apps.common.responses import error_response, success_response
from apps.common.schemas import ErrorResponseSerializer

from .serializers import (
    GroupDetailsResponseEnvelopeSerializer,
    GroupListResponseEnvelopeSerializer,
    GroupMembershipExitResponseEnvelopeSerializer,
    GroupParticipantSerializer,
    GroupResolutionDataSerializer,
    GroupResolutionRequestSerializer,
    GroupResolutionResponseEnvelopeSerializer,
    LifecycleRequestListResponseEnvelopeSerializer,
    LifecycleRequestResponseEnvelopeSerializer,
)
from .models import GroupMembership
from .services import (
    GROUP_LIST_OPERATIONAL_FILTERS,
    GROUP_LIST_STATUS_FILTERS,
    GroupLeaveStatus,
    GroupLookupStatus,
    LifecycleRequestError,
    LifecycleRequestReason,
    LIFECYCLE_REQUEST_OPERATIONS,
    LIFECYCLE_REQUEST_STATUSES,
    cancel_lifecycle_request,
    build_group_action_availability,
    build_group_listing_summary,
    build_group_rotation_projection,
    create_group_if_missing_normalized,
    create_lifecycle_request,
    get_group_listing_queryset,
    initialize_group_rotation,
    identify_existing_group_from_normalized,
    is_group_available_for_new_payment_sessions,
    leave_group,
    get_lifecycle_request_queryset,
    reject_lifecycle_request as reject_lifecycle_request_service,
    submit_lifecycle_approval,
    validate_and_normalize_participants,
)
from .throttles import GroupLifecycleRateThrottle, GroupResolutionRateThrottle

from apps.transactions.serializers import PaymentHistoryItemSerializer
from apps.transactions.services import (
    PaymentConfirmationError,
    get_recent_payment_history_queryset,
    payment_details_data,
)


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
            'Not found without resource disclosure',
            value={
                'success': False,
                'error': {
                    'code': 'not_found',
                    'message': 'The requested resource was not found.',
                    'details': None,
                },
            },
            status_codes=['404'],
        ),
        OpenApiExample(
            'Invalid filter',
            value={
                'success': False,
                'error': {
                    'code': 'validation_error',
                    'message': 'Invalid request.',
                    'details': {'status': ['Status must be one of: active, archived.']},
                },
            },
            status_codes=['400'],
        ),
    ],
)


class GroupListPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 50


class LifecycleRequestPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 50


LIFECYCLE_OPERATION_PARAMETER = OpenApiParameter(
    name='operation',
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    required=False,
    enum=sorted(LIFECYCLE_REQUEST_OPERATIONS),
    description='Filter by lifecycle operation: archive or restore.',
)
LIFECYCLE_STATUS_PARAMETER = OpenApiParameter(
    name='status',
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    required=False,
    enum=sorted(LIFECYCLE_REQUEST_STATUSES),
    description='Filter by lifecycle request status.',
)


def _lifecycle_request_data(lifecycle_request, user, *, now=None):
    """Build the public read projection from immutable approval snapshots."""

    now = now or timezone.now()
    approvals = tuple(lifecycle_request.approvals.all())
    effectively_expired = (
        lifecycle_request.status == lifecycle_request.Status.PENDING
        and lifecycle_request.expires_at <= now
    )
    effective_status = (
        lifecycle_request.Status.EXPIRED
        if effectively_expired
        else lifecycle_request.status
    )
    effective_resolved_at = (
        lifecycle_request.resolved_at
        or lifecycle_request.expires_at
        if effectively_expired
        else lifecycle_request.resolved_at
    )
    effective_reason = (
        'expired'
        if effectively_expired
        else lifecycle_request.resolution_reason
    )
    initiator = next(
        (
            {
                'membership_id': approval.membership_id,
                'user_id': approval.user_id_snapshot,
                'display_name': approval.display_name_snapshot,
            }
            for approval in approvals
            if approval.membership_id == lifecycle_request.requested_by_membership_id
        ),
        None,
    )
    current_user_approval = next(
        (
            approval for approval in approvals
            if approval.user_id_snapshot == user.pk
        ),
        None,
    )
    current_decision = (
        current_user_approval.decision
        if current_user_approval is not None
        else None
    )
    is_pending = effective_status == lifecycle_request.Status.PENDING
    can_decide = is_pending and current_decision == 'pending'
    if not is_pending:
        action_reason = 'request_expired' if effective_status == lifecycle_request.Status.EXPIRED else 'request_terminal'
    elif current_user_approval is None:
        action_reason = 'not_in_approval_snapshot'
    elif current_decision != 'pending':
        action_reason = 'decision_already_recorded'
    else:
        action_reason = None
    can_cancel = (
        is_pending
        and current_user_approval is not None
        and current_user_approval.membership_id == lifecycle_request.requested_by_membership_id
    )
    cancel_reason = None if can_cancel else (
        'not_initiator' if is_pending else action_reason
    )
    return {
        'id': lifecycle_request.pk,
        'group_id': lifecycle_request.group_id,
        'operation': lifecycle_request.operation,
        'status': effective_status,
        'initiator': initiator,
        'required_approvals': len(approvals),
        'received_approvals': sum(
            approval.decision == 'approved' for approval in approvals
        ),
        'approvals': [
            {
                'membership_id': approval.membership_id,
                'user_id': approval.user_id_snapshot,
                'display_name': approval.display_name_snapshot,
                'decision': approval.decision,
                'created_at': approval.created_at,
                'decided_at': approval.decided_at,
            }
            for approval in approvals
        ],
        'authenticated_user_decision': current_decision,
        'created_at': lifecycle_request.created_at,
        'expires_at': lifecycle_request.expires_at,
        'resolved_at': effective_resolved_at,
        'resolution_reason': effective_reason,
        'available_actions': {
            'approve': {'enabled': can_decide, 'reason': action_reason},
            'reject': {'enabled': can_decide, 'reason': action_reason},
            'cancel': {'enabled': can_cancel, 'reason': cancel_reason},
        },
        'resulting_group_lifecycle_status': lifecycle_request.group.status,
    }


def _lifecycle_request_response_data(lifecycle_request, user):
    return LifecycleRequestResponseEnvelopeSerializer({
        'success': True,
        'data': _lifecycle_request_data(lifecycle_request, user),
        'message': 'Lifecycle request retrieved successfully.',
    }).data['data']


def _lifecycle_error_response(exc):
    if exc.reason in {
        LifecycleRequestReason.GROUP_NOT_FOUND,
        LifecycleRequestReason.REQUEST_NOT_FOUND,
        LifecycleRequestReason.UNAUTHORIZED_MEMBERSHIP,
        LifecycleRequestReason.APPROVAL_NOT_ALLOWED,
    }:
        raise NotFound('The requested lifecycle resource was not found.') from exc
    if exc.reason == LifecycleRequestReason.INVALID_FILTER:
        raise ValidationError({'detail': exc.messages}) from exc
    if exc.reason == LifecycleRequestReason.NOT_INITIATOR:
        raise PermissionDenied('Only the request initiator may cancel this request.') from exc
    return error_response(
        code='conflict',
        message='The lifecycle request conflicts with the current group state.',
        details={'reason': exc.reason},
        status=status.HTTP_409_CONFLICT,
    )


def _lifecycle_action_response(result, user, *, message):
    data = _lifecycle_request_response_data(result.request, user)
    return success_response(data=data, message=message, status=status.HTTP_200_OK)

STATUS_PARAMETER = OpenApiParameter(
    name='status',
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    required=False,
    enum=sorted(GROUP_LIST_STATUS_FILTERS),
    description='Filter by lifecycle status: active or archived.',
)
OPERATIONAL_PARAMETER = OpenApiParameter(
    name='operational',
    type=OpenApiTypes.BOOL,
    location=OpenApiParameter.QUERY,
    required=False,
    description='Filter groups by whether new payment sessions are operational.',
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


def _group_list_filters(request):
    lifecycle_status = request.query_params.get('status')
    operational = request.query_params.get('operational')
    errors = {}

    if lifecycle_status is not None and lifecycle_status not in GROUP_LIST_STATUS_FILTERS:
        errors['status'] = [
            'Status must be one of: active, archived.',
        ]
    if operational is not None:
        operational = operational.lower()
        if operational not in GROUP_LIST_OPERATIONAL_FILTERS:
            errors['operational'] = [
                'Operational must be either true or false.',
            ]
    if errors:
        raise ValidationError(errors)
    return lifecycle_status, operational


@extend_schema(
    tags=['Groups'],
    operation_id='listGroups',
    summary='List the authenticated user\'s authorized groups',
    description=(
        'Returns active-membership groups, including archived and operationally '
        'blocked groups. Exited-only and unrelated groups are excluded before '
        'filtering, aggregation and pagination. Results use page-number '
        'pagination with a default page size of 20, a maximum of 50, and '
        'newest activity first with UUID tie-breaking.'
    ),
    parameters=[
        STATUS_PARAMETER,
        OPERATIONAL_PARAMETER,
        PAGE_PARAMETER,
        PAGE_SIZE_PARAMETER,
    ],
    responses={
        200: GroupListResponseEnvelopeSerializer,
        400: ERROR_RESPONSE,
        401: ERROR_RESPONSE,
    },
)
@api_view(['GET'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
def list_groups(request):
    """Return a bounded, authorized group summary page."""

    lifecycle_status, operational = _group_list_filters(request)
    queryset = get_group_listing_queryset(
        request.user,
        status=lifecycle_status,
        operational=operational,
    )
    paginator = GroupListPagination()
    page = paginator.paginate_queryset(queryset, request, view=None)
    results = GroupListResponseEnvelopeSerializer({
        'success': True,
        'data': {
            'count': paginator.page.paginator.count,
            'next': paginator.get_next_link(),
            'previous': paginator.get_previous_link(),
            'results': [
                build_group_listing_summary(group, request)
                for group in page
            ],
        },
        'message': 'Groups retrieved successfully.',
    }).data['data']
    return success_response(
        data=results,
        message='Groups retrieved successfully.',
        status=status.HTTP_200_OK,
    )


@extend_schema(
    tags=['Groups'],
    operation_id='retrieveGroupDetails',
    summary='Retrieve an authorized group details projection',
    description=(
        'Returns comprehensive read-only group, membership, rotation, payment '
        'statistics and recent immutable transaction information for an active '
        'group member.'
    ),
    responses={
        200: GroupDetailsResponseEnvelopeSerializer,
        401: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
    },
)
@api_view(['GET'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
def retrieve_group_details(request, group_id):
    """Return one authorized group details read projection."""

    group = (
        get_group_listing_queryset(
            request.user,
            include_personal_paid=True,
        )
        .filter(pk=group_id)
        .first()
    )
    if group is None:
        raise NotFound('Group not found.')

    summary = build_group_listing_summary(group, request)
    rotation_state, _rotation_error, memberships = build_group_rotation_projection(group)
    recent_payments = get_recent_payment_history_queryset(group.pk, limit=5)
    try:
        recent_transactions = PaymentHistoryItemSerializer(
            [
                payment_details_data(
                    payment,
                    tuple(payment.participant_snapshots.all()),
                )
                for payment in recent_payments
            ],
            many=True,
        ).data
    except PaymentConfirmationError as exc:
        return error_response(
            code='conflict',
            message='The stored payment history is inconsistent.',
            details={'reason': 'rotation_integrity'},
            status=status.HTTP_409_CONFLICT,
        )

    group_path = f'/api/v1/groups/{group.pk}'
    data = {
        'id': group.pk,
        'name': group.name,
        'lifecycle_status': group.status,
        'operational': summary['operational'],
        'operational_blocked_reason': summary['operational_blocked_reason'],
        'original_participant_count': summary['participant_count'],
        'active_participant_count': summary['active_participant_count'],
        'members': [
            {
                'membership_id': membership.pk,
                'user_id': membership.user_id,
                'display_name': membership.user.name,
                'profile_image': profile_image_url(membership.user),
                'membership_status': membership.status,
                'joined_at': membership.joined_at,
                'exited_at': membership.exited_at,
            }
            for membership in memberships
        ],
        'rotation': rotation_state,
        'statistics': {
            'confirmed_payment_count': summary['confirmed_payment_count'],
            'total_recorded_spending': summary['total_recorded_spending'],
            'total_personally_paid': getattr(group, 'total_personally_paid', 0),
            'currency': 'INR',
        },
        'recent_transactions': recent_transactions,
        'available_actions': {
            **build_group_action_availability(summary, request.user.pk),
        },
        'created_at': group.created_at,
        'last_activity_at': group.last_activity_at,
        'archived_at': group.archived_at,
        'links': {
            'rotation': f'{group_path}/rotation/',
            'sessions': f'{group_path}/sessions/',
            'confirm_payment': f'{group_path}/sessions/',
        },
    }
    serialized = GroupDetailsResponseEnvelopeSerializer({
        'success': True,
        'data': data,
        'message': 'Group details retrieved successfully.',
    }).data['data']
    return success_response(
        data=serialized,
        message='Group details retrieved successfully.',
        status=status.HTTP_200_OK,
    )


def _as_drf_validation_error(exc):
    details = getattr(exc, 'message_dict', None)
    if details is None:
        details = {'participants': exc.messages}
    return ValidationError(details)


def _participant_details(participants, request):
    return GroupParticipantSerializer(
        participants,
        many=True,
        context={'request': request},
    ).data


def _group_participants(group):
    return [membership.user for membership in group.memberships.all()]


def _resolution_data(
    *,
    request,
    participants,
    rotation,
    resolution_status,
    group=None,
    name=None,
):
    group_participants = _group_participants(group) if group is not None else participants
    return {
        'group_id': group.id if group is not None else None,
        'name': group.name if group is not None else name,
        'participants': group_participants,
        'first_payer': group.first_payer if group is not None else None,
        'lifecycle_status': group.status if group is not None else None,
        'resolution_status': resolution_status,
        'rotation': rotation,
    }


def _serialized_resolution_data(**kwargs):
    return GroupResolutionDataSerializer(
        _resolution_data(**kwargs),
        context={'request': kwargs['request']},
    ).data


def _lifecycle_conflict_response(
    *,
    request,
    participants,
    result,
    resolution_status=None,
):
    if resolution_status is None and result.status == GroupLookupStatus.ARCHIVED:
        resolution_status = 'ARCHIVED_REQUIRES_RESTORATION'
    elif resolution_status is None:
        resolution_status = 'MEMBERSHIP_LIFECYCLE_CONFLICT'

    details = _serialized_resolution_data(
        request=request,
        participants=participants,
        rotation=result.rotation,
        resolution_status=resolution_status,
        group=result.group,
    )
    return error_response(
        code='conflict',
        message='The group cannot be resolved in its current lifecycle state.',
        details=details,
        status=status.HTTP_409_CONFLICT,
    )


def _approval_required_response(operation):
    return error_response(
        code='conflict',
        message=(
            f'Group {operation} is disabled until unanimous active-member '
            'approval is available.'
        ),
        details={
            'operation': operation,
            'resolution_status': 'UNANIMOUS_APPROVAL_REQUIRED',
            'enabled': False,
        },
        status=status.HTTP_409_CONFLICT,
    )


@extend_schema(
    tags=['Groups'],
    operation_id='resolveGroup',
    summary='Resolve or create a group for selected participants',
    description=(
        'Without create=true, previews the participant combination and returns '
        'NEW when no group exists. With create=true, creates the group and '
        'persisted rotation atomically; the backend uniformly selects the first '
        'payer from all validated participants. Existing groups always return '
        'their saved rotation. The deprecated first_payer_id field is accepted '
        'for rollout compatibility but is ignored.'
    ),
    request=GroupResolutionRequestSerializer,
    parameters=[CSRF_HEADER],
    responses={
        200: GroupResolutionResponseEnvelopeSerializer,
        201: GroupResolutionResponseEnvelopeSerializer,
        400: ERROR_RESPONSE,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['POST'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
@throttle_classes([GroupResolutionRateThrottle])
def resolve_group(request):
    """Resolve an existing group or create one with a random first payer."""

    request_serializer = GroupResolutionRequestSerializer(data=request.data)
    request_serializer.is_valid(raise_exception=True)
    participant_ids = request_serializer.validated_data['participant_ids']
    legacy_first_payer_supplied = request.data.get('first_payer_id') is not None
    should_create = request_serializer.validated_data['create'] or legacy_first_payer_supplied
    group_name = request_serializer.validated_data.get('name')

    try:
        normalized_participants = validate_and_normalize_participants(
            request.user,
            participant_ids,
        )
    except DjangoValidationError as exc:
        raise _as_drf_validation_error(exc) from exc

    lookup = identify_existing_group_from_normalized(
        request.user,
        normalized_participants,
    )
    if lookup.status in {
        GroupLookupStatus.ARCHIVED,
        GroupLookupStatus.PERMANENTLY_EXITED,
    }:
        return _lifecycle_conflict_response(
            request=request,
            participants=normalized_participants,
            result=lookup,
        )

    if lookup.status == GroupLookupStatus.ACTIVE:
        if not is_group_available_for_new_payment_sessions(lookup.group):
            return _lifecycle_conflict_response(
                request=request,
                participants=normalized_participants,
                result=lookup,
                resolution_status='MEMBERSHIP_LIFECYCLE_CONFLICT',
            )
        try:
            initialized = initialize_group_rotation(lookup.group)
            rotation = initialized.state
            resolved_group = initialized.group
        except DjangoValidationError:
            # Legacy groups with missing or inconsistent first-payer data remain
            # accessible with the established uninitialized response state. No
            # first payer is invented and no historical record is rewritten.
            rotation = lookup.rotation
            resolved_group = lookup.group
        data = _serialized_resolution_data(
            request=request,
            participants=normalized_participants,
            rotation=rotation,
            resolution_status='EXISTING',
            group=resolved_group,
        )
        return success_response(
            data=data,
            message='Existing group resolved successfully.',
            status=status.HTTP_200_OK,
        )

    if not should_create:
        data = _serialized_resolution_data(
            request=request,
            participants=normalized_participants,
            rotation=lookup.rotation,
            resolution_status='NEW',
            name=group_name,
        )
        return success_response(
            data=data,
            message='A new group can be created for these participants.',
            status=status.HTTP_200_OK,
        )

    try:
        creation = create_group_if_missing_normalized(
            request.user,
            normalized_participants,
            name=group_name,
            existing=lookup,
        )
    except DjangoValidationError as exc:
        raise _as_drf_validation_error(exc) from exc

    if creation.status in {
        GroupLookupStatus.ARCHIVED,
        GroupLookupStatus.PERMANENTLY_EXITED,
    }:
        return _lifecycle_conflict_response(
            request=request,
            participants=normalized_participants,
            result=creation,
        )

    if (
        creation.group is not None
        and not is_group_available_for_new_payment_sessions(creation.group)
    ):
        return _lifecycle_conflict_response(
            request=request,
            participants=normalized_participants,
            result=creation,
            resolution_status='MEMBERSHIP_LIFECYCLE_CONFLICT',
        )

    resolution_status = 'CREATED' if creation.created else 'EXISTING'
    data = _serialized_resolution_data(
        request=request,
        participants=normalized_participants,
        rotation=creation.rotation,
        resolution_status=resolution_status,
        group=creation.group,
    )
    return success_response(
        data=data,
        message=(
            'Group created successfully.'
            if creation.created
            else 'Existing group resolved successfully.'
        ),
        status=status.HTTP_201_CREATED if creation.created else status.HTTP_200_OK,
    )


@extend_schema(
    tags=['Groups'],
    operation_id='archiveGroup',
    summary='Request group archive approval',
    request=None,
    parameters=[CSRF_HEADER],
    responses={
        200: LifecycleRequestResponseEnvelopeSerializer,
        201: LifecycleRequestResponseEnvelopeSerializer,
        400: ERROR_RESPONSE,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['POST'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
@throttle_classes([GroupLifecycleRateThrottle])
def archive_group(request, pk):
    """Create or reuse an internal archive approval request."""

    try:
        result = create_lifecycle_request(
            group_id=pk,
            requesting_user=request.user,
            operation='archive',
        )
    except LifecycleRequestError as exc:
        return _lifecycle_error_response(exc)
    data = _lifecycle_request_response_data(result.request, request.user)
    return success_response(
        data=data,
        message=(
            'Archive approval request created.'
            if result.created
            else 'Existing archive approval request retrieved.'
        ),
        status=status.HTTP_201_CREATED if result.created else status.HTTP_200_OK,
    )


@extend_schema(
    tags=['Groups'],
    operation_id='restoreGroup',
    summary='Request group restoration approval',
    request=None,
    parameters=[CSRF_HEADER],
    responses={
        200: LifecycleRequestResponseEnvelopeSerializer,
        201: LifecycleRequestResponseEnvelopeSerializer,
        400: ERROR_RESPONSE,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['POST'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
@throttle_classes([GroupLifecycleRateThrottle])
def restore_group(request, pk):
    """Create or reuse an internal restore approval request."""

    try:
        result = create_lifecycle_request(
            group_id=pk,
            requesting_user=request.user,
            operation='restore',
        )
    except LifecycleRequestError as exc:
        return _lifecycle_error_response(exc)
    data = _lifecycle_request_response_data(result.request, request.user)
    return success_response(
        data=data,
        message=(
            'Restore approval request created.'
            if result.created
            else 'Existing restore approval request retrieved.'
        ),
        status=status.HTTP_201_CREATED if result.created else status.HTTP_200_OK,
    )


@extend_schema(
    tags=['Groups'],
    operation_id='listLifecycleRequests',
    summary='List authorized lifecycle request history',
    parameters=[
        LIFECYCLE_OPERATION_PARAMETER,
        LIFECYCLE_STATUS_PARAMETER,
        PAGE_PARAMETER,
        PAGE_SIZE_PARAMETER,
    ],
    responses={
        200: LifecycleRequestListResponseEnvelopeSerializer,
        400: ERROR_RESPONSE,
        401: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
    },
)
@api_view(['GET'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
def list_lifecycle_requests(request, group_id):
    """Return lifecycle history after active-membership authorization."""

    operation = request.query_params.get('operation')
    request_status = request.query_params.get('status')
    try:
        queryset = get_lifecycle_request_queryset(
            request.user,
            group_id,
            operation=operation,
            status=request_status,
        )
    except LifecycleRequestError as exc:
        return _lifecycle_error_response(exc)

    paginator = LifecycleRequestPagination()
    page = paginator.paginate_queryset(queryset, request, view=None)
    data = {
        'count': paginator.page.paginator.count,
        'next': paginator.get_next_link(),
        'previous': paginator.get_previous_link(),
        'results': [
            _lifecycle_request_data(lifecycle_request, request.user)
            for lifecycle_request in page
        ],
    }
    serialized = LifecycleRequestListResponseEnvelopeSerializer({
        'success': True,
        'data': data,
        'message': 'Lifecycle request history retrieved successfully.',
    }).data['data']
    return success_response(
        data=serialized,
        message='Lifecycle request history retrieved successfully.',
        status=status.HTTP_200_OK,
    )


@extend_schema(
    tags=['Groups'],
    operation_id='retrieveLifecycleRequest',
    summary='Retrieve one authorized lifecycle request',
    responses={
        200: LifecycleRequestResponseEnvelopeSerializer,
        401: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
    },
)
@api_view(['GET'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
def retrieve_lifecycle_request(request, group_id, request_id):
    """Return one lifecycle request for an active group member."""

    try:
        lifecycle_request = get_lifecycle_request_queryset(
            request.user,
            group_id,
        ).filter(pk=request_id).first()
    except LifecycleRequestError as exc:
        return _lifecycle_error_response(exc)
    if lifecycle_request is None:
        raise NotFound('The requested lifecycle resource was not found.')
    return success_response(
        data=_lifecycle_request_response_data(lifecycle_request, request.user),
        message='Lifecycle request retrieved successfully.',
        status=status.HTTP_200_OK,
    )


def _lifecycle_decision_view(request, group_id, request_id, service, message):
    try:
        result = service(group_id, request_id, request.user)
    except LifecycleRequestError as exc:
        return _lifecycle_error_response(exc)
    return _lifecycle_action_response(result, request.user, message=message)


@extend_schema(
    tags=['Groups'],
    operation_id='approveLifecycleRequest',
    summary='Approve a lifecycle request',
    request=None,
    parameters=[CSRF_HEADER],
    responses={
        200: LifecycleRequestResponseEnvelopeSerializer,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['POST'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
@throttle_classes([GroupLifecycleRateThrottle])
def approve_lifecycle_request(request, group_id, request_id):
    return _lifecycle_decision_view(
        request,
        group_id,
        request_id,
        submit_lifecycle_approval,
        'Lifecycle approval recorded successfully.',
    )


@extend_schema(
    tags=['Groups'],
    operation_id='rejectLifecycleRequest',
    summary='Reject a lifecycle request',
    request=None,
    parameters=[CSRF_HEADER],
    responses={
        200: LifecycleRequestResponseEnvelopeSerializer,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['POST'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
@throttle_classes([GroupLifecycleRateThrottle])
def reject_lifecycle_request(request, group_id, request_id):
    return _lifecycle_decision_view(
        request,
        group_id,
        request_id,
        reject_lifecycle_request_service,
        'Lifecycle request rejected successfully.',
    )


@extend_schema(
    tags=['Groups'],
    operation_id='cancelLifecycleRequest',
    summary='Cancel an initiated lifecycle request',
    request=None,
    parameters=[CSRF_HEADER],
    responses={
        200: LifecycleRequestResponseEnvelopeSerializer,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['POST'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
@throttle_classes([GroupLifecycleRateThrottle])
def cancel_lifecycle_request_view(request, group_id, request_id):
    return _lifecycle_decision_view(
        request,
        group_id,
        request_id,
        cancel_lifecycle_request,
        'Lifecycle request cancelled successfully.',
    )


@extend_schema(
    tags=['Groups'],
    operation_id='leaveGroup',
    summary='Permanently leave a group membership',
    request=None,
    parameters=[CSRF_HEADER],
    responses={
        200: GroupMembershipExitResponseEnvelopeSerializer,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['POST'])
@authentication_classes([CookieJWTAuthentication])
@permission_classes([IsAuthenticated])
@throttle_classes([GroupLifecycleRateThrottle])
def leave_group_membership(request, pk):
    """Permanently end only the authenticated user's active membership."""

    result = leave_group(request.user, pk)
    if result.status == GroupLeaveStatus.GROUP_NOT_FOUND:
        raise NotFound('Group not found.')
    if result.status == GroupLeaveStatus.NOT_MEMBER:
        raise PermissionDenied('Only a group member can leave this group.')
    if result.status == GroupLeaveStatus.ALREADY_EXITED:
        return error_response(
            code='conflict',
            message='This group membership has already permanently ended.',
            details={
                'group_id': str(pk),
                'membership_id': str(result.membership.pk),
                'lifecycle_status': 'permanently_exited',
            },
            status=status.HTTP_409_CONFLICT,
        )

    membership = result.membership
    data = GroupMembershipExitResponseEnvelopeSerializer(
        {
            'success': True,
            'data': {
                'group_id': result.group.pk,
                'membership_id': membership.pk,
                'user_id': membership.user_id,
                'status': membership.status,
                'joined_at': membership.joined_at,
                'exited_at': membership.exited_at,
            },
            'message': 'Group membership permanently ended.',
        }
    ).data['data']
    return success_response(
        data=data,
        message='Group membership permanently ended.',
        status=status.HTTP_200_OK,
    )
