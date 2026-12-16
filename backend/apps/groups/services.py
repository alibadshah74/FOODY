"""Group participant, lookup, and creation services."""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from secrets import choice

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import (
    BooleanField,
    Case,
    Count,
    DateTimeField,
    DecimalField,
    Exists,
    ExpressionWrapper,
    F,
    IntegerField,
    OuterRef,
    Prefetch,
    Q,
    Sum,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone

from apps.friendships.models import Friendship
from apps.accounts.image_processing import profile_image_url

from .models import (
    Group,
    GroupLifecycleApproval,
    GroupLifecycleRequest,
    GroupMembership,
)


User = get_user_model()


class GroupLookupStatus:
    """Stable states returned by existing-group identification."""

    ACTIVE = 'active'
    ARCHIVED = 'archived'
    PERMANENTLY_EXITED = 'permanently_exited'
    NOT_FOUND = 'not_found'


@dataclass(frozen=True)
class GroupLookupResult:
    """Read-only result for an existing-group lookup."""

    status: str
    group: Group | None
    participant_ids: tuple[uuid.UUID, ...]
    rotation: dict

    @property
    def found(self):
        return self.status in {
            GroupLookupStatus.ACTIVE,
            GroupLookupStatus.ARCHIVED,
        }

    @property
    def accessible(self):
        return self.found


@dataclass(frozen=True)
class GroupCreationResult:
    """Result of an idempotent group creation attempt."""

    group: Group | None
    created: bool
    status: str
    participant_ids: tuple[uuid.UUID, ...]
    rotation: dict

    @property
    def found(self):
        return self.group is not None


class GroupLeaveStatus:
    """Expected outcomes for a membership exit request."""

    EXITED = 'exited'
    GROUP_NOT_FOUND = 'group_not_found'
    NOT_MEMBER = 'not_member'
    ALREADY_EXITED = 'already_exited'


@dataclass(frozen=True)
class GroupLeaveResult:
    """Result of a row-locked self-service membership exit."""

    status: str
    group: Group | None
    membership: GroupMembership | None


class LifecycleRequestReason:
    """Stable internal reasons for lifecycle request service failures."""

    GROUP_NOT_FOUND = 'group_not_found'
    UNAUTHORIZED_MEMBERSHIP = 'unauthorized_membership'
    INVALID_OPERATION = 'invalid_operation'
    INVALID_LIFECYCLE_STATE = 'invalid_lifecycle_state'
    RESTORE_BLOCKED_BY_EXIT = 'restore_blocked_by_permanent_exit'
    PENDING_REQUEST_CONFLICT = 'pending_request_conflict'
    INSUFFICIENT_ACTIVE_MEMBERS = 'insufficient_active_members'
    REQUEST_NOT_FOUND = 'request_not_found'
    REQUEST_EXPIRED = 'request_expired'
    REQUEST_TERMINAL = 'request_terminal'
    APPROVAL_NOT_FOUND = 'approval_not_found'
    APPROVAL_NOT_ALLOWED = 'approval_not_allowed'
    APPROVAL_ALREADY_RECORDED = 'approval_already_recorded'
    NOT_INITIATOR = 'not_initiator'
    APPROVAL_SNAPSHOT_INVALID = 'approval_snapshot_invalid'
    ROTATION_INTEGRITY = 'rotation_integrity'
    MEMBERSHIP_EXIT = 'membership_exit'
    INVALID_FILTER = 'invalid_filter'


class LifecycleRequestError(ValidationError):
    """Domain error raised by lifecycle request creation/expiration services."""

    def __init__(self, reason, message):
        self.reason = reason
        super().__init__(message)


@dataclass(frozen=True)
class LifecycleRequestResult:
    """Result of creating or reusing one pending lifecycle request."""

    request: GroupLifecycleRequest
    created: bool
    expired_previous_request: GroupLifecycleRequest | None = None

    @property
    def existing(self):
        return not self.created


@dataclass(frozen=True)
class LifecycleExpirationResult:
    """Result of an idempotent lifecycle request expiration attempt."""

    request: GroupLifecycleRequest
    expired: bool
    already_terminal: bool = False

    @property
    def not_expired(self):
        return not self.expired and not self.already_terminal


@dataclass(frozen=True)
class LifecycleDecisionResult:
    """Result of an approval, rejection, or cancellation decision."""

    request: GroupLifecycleRequest
    approval: GroupLifecycleApproval | None = None
    changed: bool = False
    executed: bool = False
    idempotent: bool = False

    @property
    def partial(self):
        return self.changed and not self.executed

    @property
    def terminal(self):
        return self.request.status != GroupLifecycleRequest.Status.PENDING


@dataclass(frozen=True)
class _LockedLifecycleContext:
    """Rows locked in the lifecycle decision lock order."""

    group: Group
    request: GroupLifecycleRequest
    memberships: tuple[GroupMembership, ...]
    approvals: tuple[GroupLifecycleApproval, ...]


def get_eligible_group_participants(user):
    """Return active users who are accepted friends of ``user``.

    The queryset excludes the authenticated user and does not create or alter
    any group, membership, rotation, or payment records.
    """

    accepted_friendship = Friendship.objects.filter(
        status=Friendship.Status.ACCEPTED,
    ).filter(
        Q(sender_id=user.pk, receiver_id=OuterRef('pk'))
        | Q(sender_id=OuterRef('pk'), receiver_id=user.pk)
    )
    return (
        User.objects.filter(is_active=True)
        .exclude(pk=user.pk)
        .filter(Exists(accepted_friendship))
        .order_by('name', 'id')
    )


def has_permanently_exited_memberships(group):
    """Return whether a group contains any historical exited membership."""

    prefetched = getattr(group, '_prefetched_objects_cache', {}).get('memberships')
    if prefetched is not None:
        return any(
            membership.status == GroupMembership.Status.EXITED
            for membership in prefetched
        )
    return GroupMembership.objects.filter(
        group_id=group.pk,
        status=GroupMembership.Status.EXITED,
    ).exists()


def is_group_available_for_new_payment_sessions(group):
    """Return whether a group is eligible for a future payment session.

    Payment-session creation is intentionally not implemented here. This
    predicate prevents active groups with permanent membership exits, and all
    archived groups, from being treated as eligible by future payment flows.
    """

    return (
        group.status == Group.Status.ACTIVE
        and not has_permanently_exited_memberships(group)
    )


GROUP_LIST_STATUS_FILTERS = frozenset({
    Group.Status.ACTIVE,
    Group.Status.ARCHIVED,
})
GROUP_LIST_OPERATIONAL_FILTERS = frozenset({'true', 'false'})


def get_group_listing_queryset(
    user,
    *,
    status=None,
    operational=None,
    include_personal_paid=False,
):
    """Return an authorized, annotated and prefetched group-list queryset.

    Authorization is part of the database queryset before any requested
    lifecycle/operational filtering, pagination, aggregation or serialization.
    The payment aggregates are correlated to each group so participant and
    rotation prefetches cannot multiply payment rows.
    """

    from apps.rotations.models import RotationMember
    from apps.transactions.models import Payment

    authorized_groups = Group.objects.filter(
        memberships__user_id=user.pk,
        memberships__status=GroupMembership.Status.ACTIVE,
    ).distinct()

    payment_rows = Payment.objects.filter(
        group_id=OuterRef('pk'),
        status=Payment.Status.CONFIRMED,
    )
    membership_rows = GroupMembership.objects.filter(
        group_id=OuterRef('pk'),
    )
    participant_count = Subquery(
        membership_rows.values('group_id')
        .annotate(total=Count('id'))
        .values('total')[:1],
        output_field=IntegerField(),
    )
    active_participant_count = Subquery(
        membership_rows.filter(
            status=GroupMembership.Status.ACTIVE,
        ).values('group_id')
        .annotate(total=Count('id'))
        .values('total')[:1],
        output_field=IntegerField(),
    )
    payment_count = Subquery(
        payment_rows.values('group_id')
        .annotate(total=Count('id'))
        .values('total')[:1],
        output_field=IntegerField(),
    )
    payment_total = Subquery(
        payment_rows.values('group_id')
        .annotate(total=Sum('amount'))
        .values('total')[:1],
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )
    latest_payment_at = Subquery(
        payment_rows.order_by('-created_at', '-id')
        .values('created_at')[:1],
        output_field=DateTimeField(),
    )
    latest_exit_at = Subquery(
        GroupMembership.objects.filter(
            group_id=OuterRef('pk'),
            status=GroupMembership.Status.EXITED,
            exited_at__isnull=False,
        ).order_by('-exited_at', '-id').values('exited_at')[:1],
        output_field=DateTimeField(),
    )
    has_exited_membership = Exists(
        GroupMembership.objects.filter(
            group_id=OuterRef('pk'),
            status=GroupMembership.Status.EXITED,
        )
    )
    rotation_member_count = Subquery(
        RotationMember.objects.filter(
            rotation__group_id=OuterRef('pk'),
        ).values('rotation_id')
        .annotate(total=Count('id'))
        .values('total')[:1],
        output_field=IntegerField(),
    )
    rotation_min_position = Subquery(
        RotationMember.objects.filter(
            rotation__group_id=OuterRef('pk'),
        ).order_by('position', 'id').values('position')[:1],
        output_field=IntegerField(),
    )
    rotation_max_position = Subquery(
        RotationMember.objects.filter(
            rotation__group_id=OuterRef('pk'),
        ).order_by('-position', '-id').values('position')[:1],
        output_field=IntegerField(),
    )
    first_payer_position = Subquery(
        RotationMember.objects.filter(
            rotation__group_id=OuterRef('pk'),
            membership__user_id=OuterRef('first_payer_id'),
        ).values('position')[:1],
        output_field=IntegerField(),
    )
    rotation_cross_group_member = Exists(
        RotationMember.objects.filter(
            rotation__group_id=OuterRef('pk'),
        ).exclude(
            membership__group_id=OuterRef('pk'),
        )
    )

    queryset = authorized_groups.select_related(
        'rotation__current_membership__user',
    ).prefetch_related(
        Prefetch(
            'memberships',
            queryset=GroupMembership.objects.select_related('user').order_by(
                'joined_at',
                'id',
            ),
        ),
        Prefetch(
            'rotation__members',
            queryset=RotationMember.objects.select_related(
                'membership__user',
            ).order_by('position', 'id'),
        ),
    ).annotate(
        participant_count=participant_count,
        active_participant_count=Coalesce(
            active_participant_count,
            Value(0, output_field=IntegerField()),
        ),
        confirmed_payment_count=payment_count,
        total_recorded_spending=Coalesce(
            payment_total,
            Value(0, output_field=DecimalField(max_digits=12, decimal_places=2)),
        ),
        latest_payment_at=latest_payment_at,
        latest_exit_at=latest_exit_at,
        has_exited_membership=has_exited_membership,
        rotation_member_count=rotation_member_count,
        rotation_min_position=rotation_min_position,
        rotation_max_position=rotation_max_position,
        first_payer_position=first_payer_position,
        rotation_cross_group_member=rotation_cross_group_member,
        last_position=ExpressionWrapper(
            F('participant_count') - Value(1),
            output_field=IntegerField(),
        ),
    ).annotate(
        last_activity_at=Greatest(
            F('created_at'),
            Coalesce(F('archived_at'), F('created_at')),
            Coalesce(F('latest_payment_at'), F('created_at')),
            Coalesce(F('latest_exit_at'), F('created_at')),
            output_field=DateTimeField(),
        ),
    )

    if include_personal_paid:
        personal_paid_total = Subquery(
            Payment.objects.filter(
                group_id=OuterRef('pk'),
                status=Payment.Status.CONFIRMED,
                payer_membership__user_id=user.pk,
            ).values('group_id')
            .annotate(total=Sum('amount'))
            .values('total')[:1],
            output_field=DecimalField(max_digits=12, decimal_places=2),
        )
        queryset = queryset.annotate(
            total_personally_paid=Coalesce(
                personal_paid_total,
                Value(0, output_field=DecimalField(max_digits=12, decimal_places=2)),
            ),
        )

    operational_condition = (
        Q(status=Group.Status.ACTIVE)
        & Q(archived_at__isnull=True)
        & Q(has_exited_membership=False)
        & Q(participant_count__gte=2)
        & Q(active_participant_count__gte=2)
        & Q(rotation__isnull=False)
        & Q(rotation__current_membership__status=GroupMembership.Status.ACTIVE)
        & Q(rotation__current_membership__group_id=F('pk'))
        & Q(rotation_member_count=F('participant_count'))
        & Q(rotation_min_position=0)
        & Q(rotation_max_position=F('last_position'))
        & Q(first_payer_position=0)
        & Q(rotation_cross_group_member=False)
    )
    queryset = queryset.annotate(
        operational=Case(
            When(operational_condition, then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        ),
    )

    if status is not None:
        queryset = queryset.filter(status=status)
    if operational is not None:
        queryset = queryset.filter(operational=(operational == 'true'))

    return queryset.order_by('-last_activity_at', '-id')


def build_group_rotation_projection(group):
    """Build the prefetched rotation projection used by group read APIs."""

    from apps.rotations.services import (
        RotationRetrievalError,
        build_group_rotation_detail_state,
        uninitialized_rotation_state,
    )

    memberships = list(group.memberships.all())
    rotation = group._state.fields_cache.get('rotation')
    if rotation is None:
        return uninitialized_rotation_state(), False, memberships

    rotation_members = list(rotation.members.all())
    try:
        return (
            build_group_rotation_detail_state(
                group,
                rotation=rotation,
                memberships=memberships,
                rotation_members=rotation_members,
            ),
            False,
            memberships,
        )
    except RotationRetrievalError:
        return (
            {
                'status': 'integrity_error',
                'initialized': False,
                'data': None,
            },
            True,
            memberships,
        )


def build_group_listing_summary(group, request=None):
    """Serialize one prefetched group into the listing read projection."""

    rotation_state, rotation_error, memberships = build_group_rotation_projection(group)
    rotation = group._state.fields_cache.get('rotation')

    exited_membership_exists = any(
        membership.status == GroupMembership.Status.EXITED
        for membership in memberships
    )
    if group.status == Group.Status.ARCHIVED:
        blocked_reason = 'archived_group'
    elif exited_membership_exists:
        blocked_reason = 'permanently_exited_membership'
    elif len([m for m in memberships if m.status == GroupMembership.Status.ACTIVE]) < 2:
        blocked_reason = 'insufficient_active_members'
    elif rotation is None:
        blocked_reason = 'rotation_uninitialized'
    elif rotation_error:
        blocked_reason = 'rotation_integrity'
    else:
        blocked_reason = rotation_state['data'].get('operational_blocked_reason')

    operational = bool(getattr(group, 'operational', False)) and not rotation_error
    if rotation_state is not None:
        operational = operational and bool(rotation_state['data'].get('operational'))

    rotation_data = rotation_state['data'] if rotation_state else None
    current_payer = rotation_data.get('operational_current_payer') if operational else None
    next_payer = rotation_data.get('next_payer') if operational else None
    historical_current_payer = (
        rotation_data.get('historical_current_payer')
        if rotation_data is not None and not operational
        else None
    )

    group_id = str(group.pk)
    return {
        'id': group.pk,
        'name': group.name,
        'lifecycle_status': group.status,
        'operational': operational,
        'operational_blocked_reason': None if operational else blocked_reason,
        'participant_count': getattr(group, 'participant_count', len(memberships)),
        'active_participant_count': getattr(
            group,
            'active_participant_count',
            sum(membership.status == GroupMembership.Status.ACTIVE for membership in memberships),
        ),
        'members': [
            {
                'membership_id': membership.pk,
                'user_id': membership.user_id,
                'display_name': membership.user.name,
                'profile_image': profile_image_url(membership.user),
                'membership_status': membership.status,
            }
            for membership in memberships
        ],
        'current_payer': current_payer,
        'next_payer': next_payer,
        'historical_current_payer': historical_current_payer,
        'rotation_version': rotation_data.get('version') if rotation_data else None,
        'rotation': rotation_state,
        'confirmed_payment_count': getattr(group, 'confirmed_payment_count', 0) or 0,
        'total_recorded_spending': getattr(group, 'total_recorded_spending', 0),
        'currency': 'INR',
        'created_at': group.created_at,
        'last_activity_at': group.last_activity_at,
        'links': {
            'rotation': f'/api/v1/groups/{group_id}/rotation/',
            'sessions': f'/api/v1/groups/{group_id}/sessions/',
        },
    }


def build_group_action_availability(summary, user_id):
    """Return the shared informational action projection for a group summary."""

    rotation = summary['rotation']
    if rotation['status'] == 'integrity_error':
        confirmation_reason = 'rotation_integrity'
    elif not summary['operational']:
        confirmation_reason = summary['operational_blocked_reason']
    elif not summary['current_payer'] or str(summary['current_payer']['user_id']) != str(user_id):
        confirmation_reason = 'not_current_payer'
    else:
        confirmation_reason = None

    def action(enabled, reason=None):
        return {'enabled': enabled, 'reason': reason}

    active_count = summary['active_participant_count']
    has_exited_membership = any(
        member['membership_status'] == GroupMembership.Status.EXITED
        for member in summary['members']
    )
    if summary['lifecycle_status'] == Group.Status.ACTIVE:
        archive_action = action(
            active_count >= 2,
            None if active_count >= 2 else 'insufficient_active_members',
        )
        restore_action = action(False, 'group_active')
    else:
        archive_action = action(False, 'group_archived')
        restore_enabled = active_count >= 2 and not has_exited_membership
        restore_action = action(
            restore_enabled,
            None if restore_enabled else (
                'permanently_exited_membership'
                if has_exited_membership
                else 'insufficient_active_members'
            ),
        )

    return {
        'confirm_payment': action(confirmation_reason is None, confirmation_reason),
        'view_rotation': action(
            rotation['status'] != 'integrity_error',
            'rotation_integrity' if rotation['status'] == 'integrity_error' else None,
        ),
        'view_transaction_history': action(True),
        'leave_group': action(True),
        'archive_group': archive_action,
        'restore_group': restore_action,
    }


def generate_canonical_group_key(participant_ids):
    """Return the deterministic identity key for a participant set.

    ``Group.build_group_key`` is the canonical implementation used by the
    model. This service keeps key generation reusable by callers in later
    group workflows without duplicating the normalization or sorting rules.
    """

    return Group.canonical_group_key(participant_ids)


def _uninitialized_rotation_state():
    """Return the explicit state used until a rotation is initialized."""

    from apps.rotations.services import uninitialized_rotation_state

    return uninitialized_rotation_state()


def _get_rotation_state(group):
    """Read rotation state without making group resolution create records."""

    from apps.rotations.services import get_group_rotation_state

    return get_group_rotation_state(group)


def initialize_group_rotation(group, *, dry_run=False):
    """Delegate rotation initialization without coupling groups to its models."""

    from apps.rotations.services import initialize_group_rotation as initialize

    return initialize(group, dry_run=dry_run)


def _identify_existing_group_for_normalized_participants(user, normalized_participants):
    """Identify an existing group after participant validation has completed."""

    normalized_ids = tuple(
        sorted(
            (uuid.UUID(str(participant.id)) for participant in normalized_participants),
            key=str,
        )
    )
    canonical_key = generate_canonical_group_key(normalized_ids)

    membership_queryset = GroupMembership.objects.select_related('user').order_by(
        'joined_at',
        'id',
    )
    group = (
        Group.objects.select_related(
            'created_by',
            'first_payer',
            'rotation__current_membership__user',
        )
        .prefetch_related(
            Prefetch(
                'memberships',
                queryset=membership_queryset,
            )
        )
        .filter(group_key=canonical_key)
        .first()
    )

    if group is None:
        return GroupLookupResult(
            status=GroupLookupStatus.NOT_FOUND,
            group=None,
            participant_ids=normalized_ids,
            rotation=_uninitialized_rotation_state(),
        )

    memberships = list(group.memberships.all())
    stored_ids = {
        uuid.UUID(str(membership.user_id))
        for membership in memberships
    }
    normalized_id_set = set(normalized_ids)
    if stored_ids != normalized_id_set:
        return GroupLookupResult(
            status=GroupLookupStatus.NOT_FOUND,
            group=None,
            participant_ids=normalized_ids,
            rotation=_uninitialized_rotation_state(),
        )

    current_membership = next(
        (
            membership
            for membership in memberships
            if membership.user_id == user.pk
        ),
        None,
    )
    if current_membership is None:
        return GroupLookupResult(
            status=GroupLookupStatus.NOT_FOUND,
            group=None,
            participant_ids=normalized_ids,
            rotation=_uninitialized_rotation_state(),
        )

    if current_membership.status == GroupMembership.Status.EXITED:
        return GroupLookupResult(
            status=GroupLookupStatus.PERMANENTLY_EXITED,
            group=None,
            participant_ids=normalized_ids,
            rotation=_uninitialized_rotation_state(),
        )

    group_status = (
        GroupLookupStatus.ARCHIVED
        if group.status == Group.Status.ARCHIVED
        else GroupLookupStatus.ACTIVE
    )
    return GroupLookupResult(
        status=group_status,
        group=group,
        participant_ids=normalized_ids,
        rotation=_get_rotation_state(group),
    )


def identify_existing_group(user, participant_ids):
    """Identify an accessible existing group without changing any records.

    Participant validation supplies the authenticated user exactly once and
    enforces the Phase 6.2 active-user and accepted-friend rules. The
    canonical key is then used for the indexed unique group lookup. All
    membership rows, including permanently exited rows, are compared with the
    normalized participant set so a key alone can never identify the wrong
    historical group.

    A group is returned only when the authenticated user has an active
    membership. Archived groups remain readable by active members. Exited
    members receive an explicit ``permanently_exited`` state without group
    data, and unrelated or inconsistent records resolve as ``not_found`` to
    avoid disclosing unrelated group information.
    """

    normalized_participants = validate_and_normalize_participants(
        user,
        participant_ids,
    )
    return identify_existing_group_from_normalized(user, normalized_participants)


def identify_existing_group_from_normalized(user, normalized_participants):
    """Identify an existing group from Phase 6.2-normalized user objects."""

    return _identify_existing_group_for_normalized_participants(
        user,
        normalized_participants,
    )


def create_group_if_missing_normalized(
    user,
    normalized_participants,
    *,
    name=None,
    existing=None,
):
    """Create an immutable group from an already validated participant set.

    The caller may provide the result of the preceding canonical lookup. This
    keeps the resolution endpoint from validating and looking up the same
    participant set twice while preserving the unique-key race recovery below.
    """

    normalized_name = Group.normalize_group_name(name)
    if normalized_name is not None and len(normalized_name) > 100:
        raise ValidationError({'name': 'Group name must be 100 characters or fewer.'})

    normalized_ids = tuple(
        sorted(
            (uuid.UUID(str(participant.id)) for participant in normalized_participants),
            key=str,
        )
    )

    if existing is None:
        existing = _identify_existing_group_for_normalized_participants(
            user,
            normalized_participants,
        )
    if existing.status in {
        GroupLookupStatus.ACTIVE,
        GroupLookupStatus.ARCHIVED,
        GroupLookupStatus.PERMANENTLY_EXITED,
    }:
        if existing.status != GroupLookupStatus.PERMANENTLY_EXITED:
            if (
                existing.status == GroupLookupStatus.ARCHIVED
                or is_group_available_for_new_payment_sessions(existing.group)
            ):
                initialized = initialize_group_rotation(existing.group)
                return GroupCreationResult(
                    group=initialized.group,
                    created=False,
                    status=existing.status,
                    participant_ids=existing.participant_ids,
                    rotation=initialized.state,
                )
        return GroupCreationResult(
            group=existing.group,
            created=False,
            status=existing.status,
            participant_ids=existing.participant_ids,
            rotation=existing.rotation,
        )

    canonical_key = generate_canonical_group_key(normalized_ids)
    try:
        with transaction.atomic():
            # Lock the complete participant set in canonical order. Identical
            # combinations serialize even when different members initiate the
            # request, so a waiter sees the committed group before choosing.
            list(
                User.objects
                .select_for_update()
                .filter(pk__in=normalized_ids)
                .order_by('pk')
                .values_list('pk', flat=True)
            )
            locked_lookup = _identify_existing_group_for_normalized_participants(
                user,
                normalized_participants,
            )
            if locked_lookup.status in {
                GroupLookupStatus.ACTIVE,
                GroupLookupStatus.ARCHIVED,
                GroupLookupStatus.PERMANENTLY_EXITED,
            }:
                if (
                    locked_lookup.status != GroupLookupStatus.PERMANENTLY_EXITED
                    and (
                        locked_lookup.status == GroupLookupStatus.ARCHIVED
                        or is_group_available_for_new_payment_sessions(locked_lookup.group)
                    )
                ):
                    initialized = initialize_group_rotation(locked_lookup.group)
                    return GroupCreationResult(
                        group=initialized.group,
                        created=False,
                        status=locked_lookup.status,
                        participant_ids=locked_lookup.participant_ids,
                        rotation=initialized.state,
                    )
                return GroupCreationResult(
                    group=locked_lookup.group,
                    created=False,
                    status=locked_lookup.status,
                    participant_ids=locked_lookup.participant_ids,
                    rotation=locked_lookup.rotation,
                )

            # The first payer is chosen only after the canonical lookup above
            # established that no group exists. The group-key uniqueness
            # constraint remains the concurrency arbiter; a losing request
            # returns the winner's persisted rotation below.
            first_payer = choice(tuple(normalized_participants))
            group = Group.objects.create(
                group_key=canonical_key,
                name=normalized_name,
                created_by=user,
                first_payer=first_payer,
            )
            GroupMembership.objects.bulk_create([
                GroupMembership(group=group, user=participant)
                for participant in normalized_participants
            ])
            initialized = initialize_group_rotation(group)
    except IntegrityError:
        raced = _identify_existing_group_for_normalized_participants(
            user,
            normalized_participants,
        )
        if raced.status in {
            GroupLookupStatus.ACTIVE,
            GroupLookupStatus.ARCHIVED,
            GroupLookupStatus.PERMANENTLY_EXITED,
        }:
            return GroupCreationResult(
                group=raced.group,
                created=False,
                status=raced.status,
                participant_ids=raced.participant_ids,
                rotation=raced.rotation,
            )
        raise

    return GroupCreationResult(
        group=group,
        created=True,
        status=GroupLookupStatus.ACTIVE,
        participant_ids=normalized_ids,
        rotation=initialized.state,
    )


def create_group_if_missing(user, participant_ids, first_payer_id=None, name=None):
    """Validate participants, then create or reuse their immutable group.

    ``first_payer_id`` remains accepted for old internal callers but is
    intentionally ignored; payer selection is always server controlled.
    """

    normalized_participants = validate_and_normalize_participants(
        user,
        participant_ids,
    )
    return create_group_if_missing_normalized(
        user,
        normalized_participants,
        name=name,
    )


def _normalize_lifecycle_operation(operation):
    try:
        return GroupLifecycleRequest.Operation(operation)
    except (TypeError, ValueError) as exc:
        raise LifecycleRequestError(
            LifecycleRequestReason.INVALID_OPERATION,
            'Lifecycle operation must be archive or restore.',
        ) from exc


def _expire_pending_lifecycle_request_locked(request, *, now):
    """Expire one pending request while its parent group lock is held."""

    if request.status != GroupLifecycleRequest.Status.PENDING:
        return None
    if request.expires_at > now:
        return None

    request.status = GroupLifecycleRequest.Status.EXPIRED
    request.resolved_at = now
    request.resolution_reason = 'expired'
    request.save(update_fields=(
        'status',
        'resolved_at',
        'resolution_reason',
    ))
    return request


def _get_locked_pending_lifecycle_request(group_id):
    """Lock a lifecycle request only after its parent group has been locked."""

    return (
        GroupLifecycleRequest.objects
        .select_for_update()
        .filter(
            group_id=group_id,
            status=GroupLifecycleRequest.Status.PENDING,
        )
        .order_by('-created_at', '-id')
        .first()
    )


def _capture_lifecycle_approvals(request, active_memberships, initiator_membership):
    """Create and validate the complete approval set atomically."""

    membership_ids = [membership.pk for membership in active_memberships]
    if len(membership_ids) != len(set(membership_ids)):
        raise LifecycleRequestError(
            LifecycleRequestReason.UNAUTHORIZED_MEMBERSHIP,
            'The active membership set is inconsistent.',
        )
    if initiator_membership.pk not in set(membership_ids):
        raise LifecycleRequestError(
            LifecycleRequestReason.UNAUTHORIZED_MEMBERSHIP,
            'The requesting membership is not in the captured active set.',
        )

    approvals = []
    for membership in active_memberships:
        approval = GroupLifecycleApproval(
            request=request,
            membership=membership,
            user_id_snapshot=membership.user_id,
            display_name_snapshot=membership.user.name,
            decision=GroupLifecycleApproval.Decision.PENDING,
        )
        approval.full_clean()
        approvals.append(approval)

    # Individual saves keep model validation active. The outer transaction
    # guarantees that a failure cannot leave a partial approval set.
    for approval in approvals:
        approval.save(force_insert=True)

    initiator_approval = (
        GroupLifecycleApproval.objects
        .select_for_update()
        .get(
            request_id=request.pk,
            membership_id=initiator_membership.pk,
        )
    )
    initiator_approval.decision = GroupLifecycleApproval.Decision.APPROVED
    initiator_approval.decided_at = timezone.now()
    initiator_approval.save(update_fields=('decision', 'decided_at'))
    return tuple(
        GroupLifecycleApproval.objects
        .filter(request_id=request.pk)
        .order_by('created_at', 'id')
    )


def create_lifecycle_request(*, group_id, requesting_user, operation):
    """Create or reuse a pending archive/restore approval request.

    The group is always locked before lifecycle requests, memberships, or
    approvals are locked. No lifecycle transition is executed here.
    """

    normalized_operation = _normalize_lifecycle_operation(operation)
    if not getattr(requesting_user, 'is_active', False):
        raise LifecycleRequestError(
            LifecycleRequestReason.UNAUTHORIZED_MEMBERSHIP,
            'An active membership is required for lifecycle requests.',
        )

    expired_previous_request = None
    try:
        with transaction.atomic():
            group = Group.objects.select_for_update().get(pk=group_id)
            if not GroupMembership.objects.filter(
                group_id=group.pk,
                user_id=requesting_user.pk,
                status=GroupMembership.Status.ACTIVE,
            ).exists():
                raise LifecycleRequestError(
                    LifecycleRequestReason.UNAUTHORIZED_MEMBERSHIP,
                    'Only an active group member can create a lifecycle request.',
                )

            pending = _get_locked_pending_lifecycle_request(group.pk)
            now = timezone.now()
            if pending is not None:
                expired_previous_request = _expire_pending_lifecycle_request_locked(
                    pending,
                    now=now,
                )
                if expired_previous_request is None:
                    if pending.operation != normalized_operation:
                        raise LifecycleRequestError(
                            LifecycleRequestReason.PENDING_REQUEST_CONFLICT,
                            'A different lifecycle request is already pending.',
                        )
                    return LifecycleRequestResult(
                        request=pending,
                        created=False,
                    )

            memberships = list(
                GroupMembership.objects
                .select_for_update()
                .select_related('user')
                .filter(group_id=group.pk)
                .order_by('joined_at', 'id')
            )
            initiator_membership = next(
                (
                    membership
                    for membership in memberships
                    if membership.user_id == requesting_user.pk
                    and membership.status == GroupMembership.Status.ACTIVE
                ),
                None,
            )
            if initiator_membership is None:
                raise LifecycleRequestError(
                    LifecycleRequestReason.UNAUTHORIZED_MEMBERSHIP,
                    'Only an active group member can create a lifecycle request.',
                )

            if normalized_operation == GroupLifecycleRequest.Operation.ARCHIVE:
                if group.status != Group.Status.ACTIVE:
                    raise LifecycleRequestError(
                        LifecycleRequestReason.INVALID_LIFECYCLE_STATE,
                        'Archive requests require an active group.',
                    )
            elif group.status != Group.Status.ARCHIVED:
                raise LifecycleRequestError(
                    LifecycleRequestReason.INVALID_LIFECYCLE_STATE,
                    'Restore requests require an archived group.',
                )
            if (
                normalized_operation == GroupLifecycleRequest.Operation.RESTORE
                and any(
                    membership.status == GroupMembership.Status.EXITED
                    for membership in memberships
                )
            ):
                raise LifecycleRequestError(
                    LifecycleRequestReason.RESTORE_BLOCKED_BY_EXIT,
                    'Restore is unavailable after permanent membership exit.',
                )

            active_memberships = [
                membership
                for membership in memberships
                if membership.status == GroupMembership.Status.ACTIVE
            ]
            if len(active_memberships) < 2:
                raise LifecycleRequestError(
                    LifecycleRequestReason.INSUFFICIENT_ACTIVE_MEMBERS,
                    'At least two active members are required for lifecycle approval.',
                )

            request = GroupLifecycleRequest(
                group=group,
                requested_by_membership=initiator_membership,
                operation=normalized_operation,
                expires_at=now + timedelta(hours=24),
            )
            request.save(force_insert=True)
            request.refresh_from_db()
            _capture_lifecycle_approvals(
                request,
                active_memberships,
                initiator_membership,
            )
            return LifecycleRequestResult(
                request=request,
                created=True,
                expired_previous_request=expired_previous_request,
            )
    except Group.DoesNotExist as exc:
        raise LifecycleRequestError(
            LifecycleRequestReason.GROUP_NOT_FOUND,
            'The requested group does not exist.',
        ) from exc
    except IntegrityError as exc:
        raise LifecycleRequestError(
            LifecycleRequestReason.PENDING_REQUEST_CONFLICT,
            'The lifecycle request conflicts with another pending request.',
        ) from exc


def expire_lifecycle_request(request_id):
    """Expire one pending request safely and idempotently."""

    group_id = (
        GroupLifecycleRequest.objects
        .filter(pk=request_id)
        .values_list('group_id', flat=True)
        .first()
    )
    if group_id is None:
        raise LifecycleRequestError(
            LifecycleRequestReason.REQUEST_NOT_FOUND,
            'The lifecycle request does not exist.',
        )
    try:
        with transaction.atomic():
            Group.objects.select_for_update().get(pk=group_id)
            request = (
                GroupLifecycleRequest.objects
                .select_for_update()
                .get(pk=request_id)
            )
            if request.status != GroupLifecycleRequest.Status.PENDING:
                return LifecycleExpirationResult(
                    request=request,
                    expired=False,
                    already_terminal=True,
                )
            now = timezone.now()
            if request.expires_at > now:
                return LifecycleExpirationResult(request=request, expired=False)
            _expire_pending_lifecycle_request_locked(request, now=now)
            request.refresh_from_db()
            return LifecycleExpirationResult(request=request, expired=True)
    except Group.DoesNotExist as exc:
        raise LifecycleRequestError(
            LifecycleRequestReason.REQUEST_NOT_FOUND,
            'The lifecycle request does not exist.',
        ) from exc


# Internal compatibility alias without introducing another implementation.
expire_group_lifecycle_request = expire_lifecycle_request
expire_pending_lifecycle_request = expire_lifecycle_request


LIFECYCLE_REQUEST_OPERATIONS = frozenset(
    operation.value for operation in GroupLifecycleRequest.Operation
)
LIFECYCLE_REQUEST_STATUSES = frozenset(
    status.value for status in GroupLifecycleRequest.Status
)


def get_lifecycle_request_queryset(
    user,
    group_id,
    *,
    operation=None,
    status=None,
):
    """Return lifecycle history only for an active member of the group.

    Authorization is resolved before this queryset is returned, so filtering,
    pagination, counting, and serialization cannot disclose another group's
    lifecycle history. Pending requests past their deadline remain unchanged;
    callers may project them as effectively expired at read time.
    """

    if not getattr(user, 'is_active', False):
        raise LifecycleRequestError(
            LifecycleRequestReason.UNAUTHORIZED_MEMBERSHIP,
            'An active group membership is required.',
        )
    try:
        normalized_group_id = uuid.UUID(str(getattr(group_id, 'pk', group_id)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise LifecycleRequestError(
            LifecycleRequestReason.GROUP_NOT_FOUND,
            'The requested group does not exist.',
        ) from exc

    if not GroupMembership.objects.filter(
        group_id=normalized_group_id,
        user_id=user.pk,
        status=GroupMembership.Status.ACTIVE,
    ).exists():
        raise LifecycleRequestError(
            LifecycleRequestReason.UNAUTHORIZED_MEMBERSHIP,
            'An active group membership is required.',
        )
    if operation is not None and operation not in LIFECYCLE_REQUEST_OPERATIONS:
        raise LifecycleRequestError(
            LifecycleRequestReason.INVALID_FILTER,
            'Operation must be archive or restore.',
        )
    if status is not None and status not in LIFECYCLE_REQUEST_STATUSES:
        raise LifecycleRequestError(
            LifecycleRequestReason.INVALID_FILTER,
            'Status is not a valid lifecycle request status.',
        )

    now = timezone.now()
    approval_queryset = (
        GroupLifecycleApproval.objects
        .select_related('membership__user')
        .order_by('created_at', 'id')
    )
    queryset = (
        GroupLifecycleRequest.objects
        .filter(group_id=normalized_group_id)
        .select_related('group', 'requested_by_membership__user')
        .prefetch_related(Prefetch('approvals', queryset=approval_queryset))
        .order_by('-created_at', '-id')
    )
    if operation is not None:
        queryset = queryset.filter(operation=operation)
    if status == GroupLifecycleRequest.Status.EXPIRED:
        queryset = queryset.filter(
            Q(status=GroupLifecycleRequest.Status.EXPIRED)
            | Q(
                status=GroupLifecycleRequest.Status.PENDING,
                expires_at__lte=now,
            )
        )
    elif status == GroupLifecycleRequest.Status.PENDING:
        queryset = queryset.filter(
            status=GroupLifecycleRequest.Status.PENDING,
            expires_at__gt=now,
        )
    elif status is not None:
        queryset = queryset.filter(status=status)
    return queryset


def _get_locked_lifecycle_context(group_id, request_id):
    """Lock a lifecycle request graph in the established parent-first order."""

    try:
        group = Group.objects.select_for_update().get(pk=group_id)
    except Group.DoesNotExist as exc:
        raise LifecycleRequestError(
            LifecycleRequestReason.GROUP_NOT_FOUND,
            'The requested group does not exist.',
        ) from exc

    request = (
        GroupLifecycleRequest.objects
        .select_for_update()
        .filter(pk=request_id, group_id=group.pk)
        .first()
    )
    if request is None:
        raise LifecycleRequestError(
            LifecycleRequestReason.REQUEST_NOT_FOUND,
            'The requested lifecycle request does not exist.',
        )

    memberships = tuple(
        GroupMembership.objects
        .select_for_update()
        .select_related('user')
        .filter(group_id=group.pk)
        .order_by('joined_at', 'id')
    )
    approvals = tuple(
        GroupLifecycleApproval.objects
        .select_for_update()
        .filter(request_id=request.pk)
        .order_by('created_at', 'id')
    )
    return _LockedLifecycleContext(
        group=group,
        request=request,
        memberships=memberships,
        approvals=approvals,
    )


def _get_decision_actor(context, user):
    """Return the caller's active membership and immutable approval snapshot."""

    if not getattr(user, 'is_active', False):
        raise LifecycleRequestError(
            LifecycleRequestReason.APPROVAL_NOT_ALLOWED,
            'An active group member is required for this lifecycle decision.',
        )

    membership = next(
        (
            membership for membership in context.memberships
            if membership.user_id == user.pk
        ),
        None,
    )
    if membership is None or membership.status != GroupMembership.Status.ACTIVE:
        raise LifecycleRequestError(
            LifecycleRequestReason.APPROVAL_NOT_ALLOWED,
            'Only an active group member may submit this lifecycle decision.',
        )

    approval = next(
        (
            approval for approval in context.approvals
            if approval.membership_id == membership.pk
        ),
        None,
    )
    if approval is None:
        raise LifecycleRequestError(
            LifecycleRequestReason.APPROVAL_NOT_ALLOWED,
            'The caller is not part of this lifecycle request.',
        )
    if approval.user_id_snapshot != membership.user_id:
        raise LifecycleRequestError(
            LifecycleRequestReason.APPROVAL_SNAPSHOT_INVALID,
            'The lifecycle approval snapshot is inconsistent.',
        )
    return membership, approval


def _expire_decision_request_if_needed(context, *, now):
    """Expire a pending request without forcing the caller's transaction to roll back."""

    if (
        context.request.status == GroupLifecycleRequest.Status.PENDING
        and context.request.expires_at <= now
    ):
        _expire_pending_lifecycle_request_locked(context.request, now=now)
        return True
    return False


def _validate_lifecycle_operation_state(context):
    """Validate the lifecycle state immediately before a decision or execution."""

    request = context.request
    group = context.group
    if request.operation == GroupLifecycleRequest.Operation.ARCHIVE:
        if group.status != Group.Status.ACTIVE:
            raise LifecycleRequestError(
                LifecycleRequestReason.INVALID_LIFECYCLE_STATE,
                'Archive requests require an active group.',
            )
        return

    if group.status != Group.Status.ARCHIVED:
        raise LifecycleRequestError(
            LifecycleRequestReason.INVALID_LIFECYCLE_STATE,
            'Restore requests require an archived group.',
        )
    if any(
        membership.status == GroupMembership.Status.EXITED
        for membership in context.memberships
    ):
        raise LifecycleRequestError(
            LifecycleRequestReason.RESTORE_BLOCKED_BY_EXIT,
            'Restore is unavailable after permanent membership exit.',
        )
    if len(context.memberships) < 2:
        raise LifecycleRequestError(
            LifecycleRequestReason.INSUFFICIENT_ACTIVE_MEMBERS,
            'At least two active memberships are required for restoration.',
        )


def _validate_approval_snapshot_for_execution(context):
    """Validate snapshot identity, completeness, current membership, and unanimity."""

    membership_by_id = {membership.pk: membership for membership in context.memberships}
    approval_membership_ids = [approval.membership_id for approval in context.approvals]
    if len(approval_membership_ids) != len(set(approval_membership_ids)):
        raise LifecycleRequestError(
            LifecycleRequestReason.APPROVAL_SNAPSHOT_INVALID,
            'The lifecycle approval snapshot contains duplicate memberships.',
        )

    if any(
        approval.request_id != context.request.pk
        or approval.membership_id not in membership_by_id
        or approval.user_id_snapshot != membership_by_id[approval.membership_id].user_id
        for approval in context.approvals
    ):
        raise LifecycleRequestError(
            LifecycleRequestReason.APPROVAL_SNAPSHOT_INVALID,
            'The lifecycle approval snapshot is inconsistent.',
        )

    active_membership_ids = {
        membership.pk
        for membership in context.memberships
        if membership.status == GroupMembership.Status.ACTIVE
    }
    if set(approval_membership_ids) != active_membership_ids:
        raise LifecycleRequestError(
            LifecycleRequestReason.APPROVAL_SNAPSHOT_INVALID,
            'The active membership set no longer matches the approval snapshot.',
        )
    if context.request.requested_by_membership_id not in set(approval_membership_ids):
        raise LifecycleRequestError(
            LifecycleRequestReason.APPROVAL_SNAPSHOT_INVALID,
            'The request initiator is missing from the approval snapshot.',
        )
    if any(
        approval.decision != GroupLifecycleApproval.Decision.APPROVED
        for approval in context.approvals
    ):
        return False
    return True


def _validate_restore_rotation_for_execution(context):
    """Validate, but never rebuild or mutate, the persisted restore rotation."""

    from apps.rotations.models import GroupRotation, RotationMember
    from apps.rotations.services import RotationInitializationError, validate_rotation_integrity

    rotation = (
        GroupRotation.objects
        .select_for_update()
        .filter(group_id=context.group.pk)
        .first()
    )
    if rotation is None:
        raise LifecycleRequestError(
            LifecycleRequestReason.ROTATION_INTEGRITY,
            'The archived group has no persisted rotation.',
        )
    rotation_members = list(
        RotationMember.objects
        .select_for_update()
        .filter(rotation_id=rotation.pk)
        .order_by('position', 'id')
    )
    try:
        validate_rotation_integrity(
            context.group,
            list(context.memberships),
            rotation,
            rotation_members,
        )
    except RotationInitializationError as exc:
        raise LifecycleRequestError(
            LifecycleRequestReason.ROTATION_INTEGRITY,
            'The persisted rotation cannot safely be restored.',
        ) from exc

    current_membership = next(
        (
            membership for membership in context.memberships
            if membership.pk == rotation.current_membership_id
        ),
        None,
    )
    if current_membership is None or current_membership.status != GroupMembership.Status.ACTIVE:
        raise LifecycleRequestError(
            LifecycleRequestReason.ROTATION_INTEGRITY,
            'The persisted current payer is not active.',
        )


def _execute_lifecycle_request_locked(context, *, now):
    """Execute a unanimously approved request inside the caller's transaction."""

    _validate_lifecycle_operation_state(context)
    if not _validate_approval_snapshot_for_execution(context):
        raise LifecycleRequestError(
            LifecycleRequestReason.APPROVAL_SNAPSHOT_INVALID,
            'All captured active memberships must approve before execution.',
        )
    if context.request.operation == GroupLifecycleRequest.Operation.RESTORE:
        _validate_restore_rotation_for_execution(context)

    if context.request.operation == GroupLifecycleRequest.Operation.ARCHIVE:
        context.group.status = Group.Status.ARCHIVED
    else:
        context.group.status = Group.Status.ACTIVE
    context.group.save(update_fields=('status', 'archived_at', 'updated_at'))

    context.request.status = GroupLifecycleRequest.Status.EXECUTED
    context.request.resolved_at = now
    context.request.executed_at = now
    context.request.resolution_reason = 'unanimous_approval'
    context.request.save(update_fields=(
        'status',
        'resolved_at',
        'executed_at',
        'resolution_reason',
    ))
    return context.request


def submit_lifecycle_approval(group_id, request_id, user):
    """Record one immutable approval and execute when the snapshot is unanimous."""

    expired = False
    with transaction.atomic():
        context = _get_locked_lifecycle_context(group_id, request_id)
        membership, approval = _get_decision_actor(context, user)

        if context.request.status != GroupLifecycleRequest.Status.PENDING:
            raise LifecycleRequestError(
                LifecycleRequestReason.REQUEST_EXPIRED
                if context.request.status == GroupLifecycleRequest.Status.EXPIRED
                else LifecycleRequestReason.REQUEST_TERMINAL,
                'This lifecycle request no longer accepts approvals.',
            )
        now = timezone.now()
        expired = _expire_decision_request_if_needed(context, now=now)
        if not expired:
            _validate_lifecycle_operation_state(context)
            if approval.decision == GroupLifecycleApproval.Decision.APPROVED:
                return LifecycleDecisionResult(
                    request=context.request,
                    approval=approval,
                    idempotent=True,
                )
            if approval.decision != GroupLifecycleApproval.Decision.PENDING:
                raise LifecycleRequestError(
                    LifecycleRequestReason.APPROVAL_ALREADY_RECORDED,
                    'This member already recorded a different decision.',
                )

            approval.decision = GroupLifecycleApproval.Decision.APPROVED
            approval.decided_at = now
            approval.save(update_fields=('decision', 'decided_at'))
            if all(
                item.decision == GroupLifecycleApproval.Decision.APPROVED
                for item in context.approvals
            ):
                executed_request = _execute_lifecycle_request_locked(
                    context,
                    now=now,
                )
                return LifecycleDecisionResult(
                    request=executed_request,
                    approval=approval,
                    changed=True,
                    executed=True,
                )
            return LifecycleDecisionResult(
                request=context.request,
                approval=approval,
                changed=True,
            )

    if expired:
        raise LifecycleRequestError(
            LifecycleRequestReason.REQUEST_EXPIRED,
            'The lifecycle request expired before this approval was recorded.',
        )


def reject_lifecycle_request(group_id, request_id, user):
    """Record an eligible rejection and terminally reject the request."""

    expired = False
    with transaction.atomic():
        context = _get_locked_lifecycle_context(group_id, request_id)
        membership, approval = _get_decision_actor(context, user)
        if (
            context.request.status == GroupLifecycleRequest.Status.REJECTED
            and approval.decision == GroupLifecycleApproval.Decision.REJECTED
        ):
            return LifecycleDecisionResult(
                request=context.request,
                approval=approval,
                idempotent=True,
            )
        if context.request.status != GroupLifecycleRequest.Status.PENDING:
            raise LifecycleRequestError(
                LifecycleRequestReason.REQUEST_EXPIRED
                if context.request.status == GroupLifecycleRequest.Status.EXPIRED
                else LifecycleRequestReason.REQUEST_TERMINAL,
                'This lifecycle request no longer accepts rejections.',
            )
        now = timezone.now()
        expired = _expire_decision_request_if_needed(context, now=now)
        if not expired:
            if approval.decision != GroupLifecycleApproval.Decision.PENDING:
                raise LifecycleRequestError(
                    LifecycleRequestReason.APPROVAL_ALREADY_RECORDED,
                    'This member already recorded a different decision.',
                )
            approval.decision = GroupLifecycleApproval.Decision.REJECTED
            approval.decided_at = now
            approval.save(update_fields=('decision', 'decided_at'))
            context.request.status = GroupLifecycleRequest.Status.REJECTED
            context.request.resolved_at = now
            context.request.resolution_reason = 'member_rejected'
            context.request.save(update_fields=(
                'status',
                'resolved_at',
                'resolution_reason',
            ))
            return LifecycleDecisionResult(
                request=context.request,
                approval=approval,
                changed=True,
            )

    if expired:
        raise LifecycleRequestError(
            LifecycleRequestReason.REQUEST_EXPIRED,
            'The lifecycle request expired before this rejection was recorded.',
        )


def cancel_lifecycle_request(group_id, request_id, user):
    """Cancel a pending request when requested by its active initiator."""

    expired = False
    with transaction.atomic():
        context = _get_locked_lifecycle_context(group_id, request_id)
        membership, approval = _get_decision_actor(context, user)
        if membership.pk != context.request.requested_by_membership_id:
            raise LifecycleRequestError(
                LifecycleRequestReason.NOT_INITIATOR,
                'Only the lifecycle request initiator may cancel it.',
            )
        if context.request.status == GroupLifecycleRequest.Status.CANCELLED:
            return LifecycleDecisionResult(
                request=context.request,
                approval=approval,
                idempotent=True,
            )
        if context.request.status != GroupLifecycleRequest.Status.PENDING:
            raise LifecycleRequestError(
                LifecycleRequestReason.REQUEST_EXPIRED
                if context.request.status == GroupLifecycleRequest.Status.EXPIRED
                else LifecycleRequestReason.REQUEST_TERMINAL,
                'This lifecycle request cannot be cancelled.',
            )
        now = timezone.now()
        expired = _expire_decision_request_if_needed(context, now=now)
        if not expired:
            context.request.status = GroupLifecycleRequest.Status.CANCELLED
            context.request.resolved_at = now
            context.request.resolution_reason = 'initiator_cancelled'
            context.request.save(update_fields=(
                'status',
                'resolved_at',
                'resolution_reason',
            ))
            return LifecycleDecisionResult(
                request=context.request,
                approval=approval,
                changed=True,
            )

    if expired:
        raise LifecycleRequestError(
            LifecycleRequestReason.REQUEST_EXPIRED,
            'The lifecycle request expired before cancellation was recorded.',
        )


# Explicit names keep internal callers on the same decision implementations.
approve_lifecycle_request = submit_lifecycle_approval
reject_group_lifecycle_request = reject_lifecycle_request
cancel_group_lifecycle_request = cancel_lifecycle_request


def leave_group(user, group_id):
    """Permanently end the authenticated user's active membership.

    The group row and the user's membership row are locked in one transaction.
    The group identity and every historical membership row remain untouched;
    only the caller's active membership transitions to ``exited``.
    """

    try:
        with transaction.atomic():
            group = Group.objects.select_for_update().get(pk=group_id)
            pending_request = _get_locked_pending_lifecycle_request(group.pk)
            membership = (
                GroupMembership.objects.select_for_update()
                .filter(group_id=group.pk, user_id=user.pk)
                .first()
            )
            if membership is None:
                return GroupLeaveResult(
                    status=GroupLeaveStatus.NOT_MEMBER,
                    group=None,
                    membership=None,
                )
            if membership.status == GroupMembership.Status.EXITED:
                if pending_request is not None:
                    now = timezone.now()
                    if pending_request.expires_at <= now:
                        _expire_pending_lifecycle_request_locked(
                            pending_request,
                            now=now,
                        )
                    else:
                        pending_request.status = GroupLifecycleRequest.Status.CANCELLED
                        pending_request.resolved_at = now
                        pending_request.resolution_reason = 'membership_exit'
                        pending_request.save(update_fields=(
                            'status',
                            'resolved_at',
                            'resolution_reason',
                        ))
                return GroupLeaveResult(
                    status=GroupLeaveStatus.ALREADY_EXITED,
                    group=None,
                    membership=membership,
                )

            now = timezone.now()
            stale_request = False
            if pending_request is not None and pending_request.expires_at <= now:
                _expire_pending_lifecycle_request_locked(
                    pending_request,
                    now=now,
                )
                stale_request = True

            membership.status = GroupMembership.Status.EXITED
            membership.save(update_fields=('status', 'exited_at'))
            if pending_request is not None and not stale_request:
                pending_request.status = GroupLifecycleRequest.Status.CANCELLED
                pending_request.resolved_at = now
                pending_request.resolution_reason = 'membership_exit'
                pending_request.save(update_fields=(
                    'status',
                    'resolved_at',
                    'resolution_reason',
                ))
            return GroupLeaveResult(
                status=GroupLeaveStatus.EXITED,
                group=group,
                membership=membership,
            )
    except Group.DoesNotExist:
        return GroupLeaveResult(
            status=GroupLeaveStatus.GROUP_NOT_FOUND,
            group=None,
            membership=None,
        )


find_existing_group = identify_existing_group
get_existing_group = identify_existing_group
create_or_get_group = create_group_if_missing
get_or_create_group = create_group_if_missing


def validate_and_normalize_participants(user, participant_ids):
    """Validate and return the users selected for a future group operation.

    ``participant_ids`` must be a list of UUIDs. The authenticated user is
    included exactly once in the returned list, and every other user must be
    an active, accepted friend of that user. The returned list is ordered with
    the authenticated user first, followed by the submitted participants.

    This service only validates and reads data. It does not build a group key,
    create a group, or create membership records.
    """

    if not isinstance(participant_ids, list):
        raise ValidationError({'participants': 'Participants must be provided as a list.'})

    try:
        authenticated_user_id = uuid.UUID(str(user.pk))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValidationError({'participants': 'The authenticated user is invalid.'}) from exc

    normalized_submitted_ids = []
    seen_ids = set()
    for index, participant_id in enumerate(participant_ids):
        try:
            normalized_id = uuid.UUID(str(participant_id))
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValidationError({
                'participants': f'Participant at index {index} must be a valid UUID.'
            }) from exc

        if normalized_id in seen_ids:
            raise ValidationError({
                'participants': f'Duplicate participant ID at index {index}.'
            })

        seen_ids.add(normalized_id)
        normalized_submitted_ids.append(normalized_id)

    selected_ids = [authenticated_user_id]
    selected_ids.extend(
        participant_id
        for participant_id in normalized_submitted_ids
        if participant_id != authenticated_user_id
    )

    if len(selected_ids) < 2:
        raise ValidationError({
            'participants': 'At least two unique participants are required.'
        })

    users_by_id = User.objects.filter(
        pk__in=selected_ids,
        is_active=True,
    ).in_bulk(field_name='id')
    missing_ids = [participant_id for participant_id in selected_ids if participant_id not in users_by_id]
    if missing_ids:
        raise ValidationError({
            'participants': 'All participants must exist and be active.'
        })

    eligible_friend_ids = set(
        get_eligible_group_participants(user)
        .filter(pk__in=selected_ids[1:])
        .values_list('pk', flat=True)
    )
    ineligible_ids = [
        participant_id
        for participant_id in selected_ids[1:]
        if participant_id not in eligible_friend_ids
    ]
    if ineligible_ids:
        raise ValidationError({
            'participants': 'Every selected participant must be an active, accepted friend.'
        })

    return [users_by_id[participant_id] for participant_id in selected_ids]


# Keep the public naming flexible for callers in later group phases while
# keeping one implementation and one validation contract.
normalize_group_participants = validate_and_normalize_participants
validate_group_participants = validate_and_normalize_participants
