"""Friend-request endpoints."""

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated

from apps.common.responses import success_response
from apps.common.schemas import ErrorResponseSerializer

from .models import Friendship
from .serializers import (
    FriendRequestCreateSerializer,
    FriendRequestDirectionSerializer,
    FriendRequestResponseEnvelopeSerializer,
    FriendRequestResponseSerializer,
    FriendshipActionResponseEnvelopeSerializer,
    FriendshipListResponseEnvelopeSerializer,
    FriendshipListItemSerializer,
)
from .throttles import FriendRequestRateThrottle


User = get_user_model()

ERROR_RESPONSE = OpenApiResponse(
    response=ErrorResponseSerializer,
    description='Standard Foody error response.',
)


class FriendRequestConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = 'A friendship already exists between these users.'
    default_code = 'friend_request_conflict'


class FriendshipConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = 'The friendship cannot be changed in its current state.'
    default_code = 'friendship_conflict'


class FriendshipPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 50


def _paginated_friendship_response(queryset, request, message):
    paginator = FriendshipPagination()
    page = paginator.paginate_queryset(queryset, request, view=None)
    return success_response(
        data={
            'count': paginator.page.paginator.count,
            'next': paginator.get_next_link(),
            'previous': paginator.get_previous_link(),
            'results': FriendshipListItemSerializer(
                page,
                many=True,
                context={'request': request},
            ).data,
        },
        message=message,
    )


def _list_friends(request):
    queryset = (
        Friendship.objects.filter(status=Friendship.Status.ACCEPTED)
        .filter(Q(sender_id=request.user.pk) | Q(receiver_id=request.user.pk))
        .select_related('sender', 'receiver')
        .order_by('-created_at', '-id')
    )
    return _paginated_friendship_response(
        queryset,
        request,
        'Friends retrieved successfully.',
    )


def _list_pending_friend_requests(request):
    direction_serializer = FriendRequestDirectionSerializer(data=request.query_params)
    direction_serializer.is_valid(raise_exception=True)
    direction = direction_serializer.validated_data['direction']

    direction_filter = (
        {'receiver_id': request.user.pk}
        if direction == 'received'
        else {'sender_id': request.user.pk}
    )
    queryset = (
        Friendship.objects.filter(
            status=Friendship.Status.PENDING,
            **direction_filter,
        )
        .select_related('sender', 'receiver')
        .order_by('-created_at', '-id')
    )
    return _paginated_friendship_response(
        queryset,
        request,
        f'Pending {direction} friend requests retrieved successfully.',
    )


@extend_schema(
    tags=['Friendships'],
    operation_id='listFriends',
    summary='List accepted friendships for the authenticated user',
    responses={
        200: FriendshipListResponseEnvelopeSerializer,
        401: ERROR_RESPONSE,
    },
)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def list_friends(request):
    return _list_friends(request)


@extend_schema(
    tags=['Friendships'],
    operation_id='removeFriendship',
    summary='Remove an accepted friendship',
    request=None,
    responses={
        200: FriendshipActionResponseEnvelopeSerializer,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
    },
)
@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def remove_friendship(request, pk):
    """Remove an accepted friendship for either of its participants."""

    try:
        with transaction.atomic():
            friendship = Friendship.objects.select_for_update().get(pk=pk)
            if request.user.pk not in {friendship.sender_id, friendship.receiver_id}:
                raise PermissionDenied(
                    'Only a friendship participant can remove this friendship.'
                )
            if friendship.status != Friendship.Status.ACCEPTED:
                raise FriendshipConflict(
                    'Only accepted friendships can be removed.'
                )
            friendship.delete()
    except Friendship.DoesNotExist as exc:
        raise NotFound('Friendship not found.') from exc

    return success_response(
        data=None,
        message='Friendship removed successfully.',
    )


@extend_schema(
    methods=['GET'],
    tags=['Friend Requests'],
    operation_id='listFriendRequests',
    summary='List pending friend requests by direction',
    parameters=[FriendRequestDirectionSerializer],
    responses={
        200: FriendshipListResponseEnvelopeSerializer,
        400: ERROR_RESPONSE,
        401: ERROR_RESPONSE,
    },
)
@extend_schema(
    methods=['POST'],
    tags=['Friend Requests'],
    operation_id='sendFriendRequest',
    summary='Send a friend request',
    request=FriendRequestCreateSerializer,
    responses={
        200: FriendRequestResponseEnvelopeSerializer,
        201: FriendRequestResponseEnvelopeSerializer,
        400: ERROR_RESPONSE,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
        429: ERROR_RESPONSE,
    },
)
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@throttle_classes([FriendRequestRateThrottle])
def create_friend_request(request):
    """Create or retry a friendship request for the authenticated user."""

    if request.method == 'GET':
        return _list_pending_friend_requests(request)

    serializer = FriendRequestCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    receiver_id = serializer.validated_data['receiver_id']

    try:
        with transaction.atomic():
            receiver = User.objects.select_for_update().filter(pk=receiver_id).first()
            if receiver is None or not receiver.is_active:
                raise ValidationError(
                    {'receiver_id': 'An active receiver with this ID was not found.'}
                )
            if receiver.pk == request.user.pk:
                raise ValidationError(
                    {'receiver_id': 'You cannot send a friend request to yourself.'}
                )

            friendship = (
                Friendship.objects.select_for_update()
                .filter(
                    Q(sender_id=request.user.pk, receiver_id=receiver.pk)
                    | Q(sender_id=receiver.pk, receiver_id=request.user.pk)
                )
                .first()
            )

            if friendship is not None:
                if friendship.status == Friendship.Status.REJECTED:
                    friendship.sender = request.user
                    friendship.receiver = receiver
                    friendship.status = Friendship.Status.PENDING
                    friendship.save(
                        update_fields=(
                            'sender',
                            'receiver',
                            'status',
                            'updated_at',
                        )
                    )
                    created = False
                elif friendship.status == Friendship.Status.PENDING:
                    raise FriendRequestConflict(
                        'A pending friend request already exists between these users.'
                    )
                else:
                    raise FriendRequestConflict(
                        'These users are already friends.'
                    )
            else:
                friendship = Friendship.objects.create(
                    sender=request.user,
                    receiver=receiver,
                    status=Friendship.Status.PENDING,
                )
                created = True
    except IntegrityError as exc:
        # The unordered unique constraint is the final guard when two requests
        # race before either transaction can observe the new friendship row.
        raise FriendRequestConflict(
            'A friendship request already exists between these users.'
        ) from exc

    return success_response(
        data=FriendRequestResponseSerializer(friendship).data,
        message='Friend request sent successfully.',
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


def _transition_friend_request(request, friendship_id, target_status):
    """Lock and transition a pending request only when the receiver owns it."""

    try:
        with transaction.atomic():
            friendship = Friendship.objects.select_for_update().get(pk=friendship_id)

            if friendship.receiver_id != request.user.pk:
                raise PermissionDenied(
                    'Only the original receiver can update this friend request.'
                )
            if friendship.status != Friendship.Status.PENDING:
                raise FriendRequestConflict(
                    'Only pending friend requests can be updated.'
                )

            friendship.status = target_status
            friendship.save(update_fields=('status', 'updated_at'))
    except Friendship.DoesNotExist as exc:
        raise NotFound('Friend request not found.') from exc

    return friendship


@extend_schema(
    tags=['Friend Requests'],
    operation_id='acceptFriendRequest',
    summary='Accept a pending friend request',
    request=None,
    responses={
        200: FriendRequestResponseEnvelopeSerializer,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
    },
)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def accept_friend_request(request, pk):
    friendship = _transition_friend_request(
        request,
        pk,
        Friendship.Status.ACCEPTED,
    )
    return success_response(
        data=FriendRequestResponseSerializer(friendship).data,
        message='Friend request accepted successfully.',
    )


@extend_schema(
    tags=['Friend Requests'],
    operation_id='rejectFriendRequest',
    summary='Reject a pending friend request',
    request=None,
    responses={
        200: FriendRequestResponseEnvelopeSerializer,
        401: ERROR_RESPONSE,
        403: ERROR_RESPONSE,
        404: ERROR_RESPONSE,
        409: ERROR_RESPONSE,
    },
)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def reject_friend_request(request, pk):
    friendship = _transition_friend_request(
        request,
        pk,
        Friendship.Status.REJECTED,
    )
    return success_response(
        data=FriendRequestResponseSerializer(friendship).data,
        message='Friend request rejected successfully.',
    )
