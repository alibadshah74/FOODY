"""Transaction-safe rotation initialization and persisted rotation state."""

import uuid
from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Prefetch

from apps.groups.models import Group, GroupMembership
from apps.accounts.image_processing import profile_image_url

from .models import GroupRotation, RotationMember


class RotationInitializationError(ValidationError):
    """Expected group or rotation data that cannot be initialized safely."""

    def __init__(self, reason, message):
        self.reason = reason
        super().__init__(message)


class RotationInitializationReason:
    INSUFFICIENT_PARTICIPANTS = 'insufficient_participants'
    MISSING_FIRST_PAYER = 'missing_first_payer'
    INVALID_FIRST_PAYER = 'invalid_first_payer'
    EXITED_MEMBERSHIP = 'exited_membership'
    GROUP_KEY_MISMATCH = 'group_key_mismatch'
    MEMBERSHIP_INCONSISTENCY = 'membership_inconsistency'
    ROTATION_INCONSISTENCY = 'rotation_inconsistency'


class RotationAdvancementError(ValidationError):
    """Expected precondition or lifecycle failure during advancement."""

    def __init__(self, reason, message):
        self.reason = reason
        super().__init__(message)


class RotationAdvancementReason:
    GROUP_NOT_FOUND = 'group_not_found'
    GROUP_UNAVAILABLE = 'group_unavailable'
    ROTATION_UNINITIALIZED = 'rotation_uninitialized'
    ROTATION_INCONSISTENCY = 'rotation_inconsistency'
    STALE_VERSION = 'stale_version'
    CURRENT_MEMBERSHIP_MISMATCH = 'current_membership_mismatch'
    CURRENT_MEMBERSHIP_INACTIVE = 'current_membership_inactive'
    INSUFFICIENT_ELIGIBLE_MEMBERS = 'insufficient_eligible_members'
    INVALID_EXPECTED_VERSION = 'invalid_expected_version'
    INVALID_EXPECTED_MEMBERSHIP = 'invalid_expected_membership'


class RotationRetrievalError(ValidationError):
    """Persisted rotation data failed integrity validation during a read."""

    def __init__(self, reason, message):
        self.reason = reason
        super().__init__(message)


@dataclass(frozen=True)
class RotationInitializationResult:
    group: Group
    rotation: GroupRotation | None
    created: bool
    status: str
    reason: str | None = None

    @property
    def state(self):
        if self.rotation is None:
            return uninitialized_rotation_state()
        return serialize_rotation_state(self.rotation, group=self.group)


def uninitialized_rotation_state():
    """Return the stable response state for a group without a rotation."""

    return {
        'status': 'uninitialized',
        'initialized': False,
        'data': None,
    }


def _rotation_operational_state(group, rotation):
    """Describe whether persisted state is actionable for payment work."""

    from apps.groups.services import is_group_available_for_new_payment_sessions

    if group.status == Group.Status.ARCHIVED:
        return False, 'archived_group'
    if not is_group_available_for_new_payment_sessions(group):
        return False, 'permanently_exited_membership'

    memberships = getattr(group, '_prefetched_objects_cache', {}).get('memberships')
    if memberships is None:
        memberships = GroupMembership.objects.filter(group_id=group.pk)
    memberships = list(memberships)
    if len([
        membership
        for membership in memberships
        if membership.status == GroupMembership.Status.ACTIVE
    ]) < 2:
        return False, 'insufficient_active_members'

    current_membership = next(
        (
            membership
            for membership in memberships
            if membership.id == rotation.current_membership_id
        ),
        None,
    )
    if current_membership is None:
        return False, 'invalid_current_membership'
    if current_membership.status != GroupMembership.Status.ACTIVE:
        return False, 'inactive_current_membership'
    return True, None


def serialize_rotation_state(rotation, group=None, rotation_members=None):
    """Serialize persisted rotation metadata without exposing model objects."""

    if rotation_members is None:
        members = list(
            RotationMember.objects.select_related('membership__user')
            .filter(rotation_id=rotation.pk)
            .order_by('position', 'id')
        )
    else:
        members = rotation_members
    data = {
        'id': str(rotation.id),
        'version': rotation.version,
        'current_membership_id': str(rotation.current_membership_id),
        'current_payer_id': str(rotation.current_membership.user_id),
        'initialized_at': rotation.initialized_at.isoformat(),
        'updated_at': rotation.updated_at.isoformat(),
        'members': [
            {
                'membership_id': str(member.membership_id),
                'user_id': str(member.membership.user_id),
                'display_name': member.membership.user.name,
                'profile_image': profile_image_url(member.membership.user),
                'position': member.position,
                'membership_status': member.membership.status,
            }
            for member in members
        ],
    }
    if group is not None:
        operational, blocked_reason = _rotation_operational_state(group, rotation)
        data.update({
            'operational': operational,
            'operational_blocked_reason': blocked_reason,
        })

    return {
        'status': 'initialized',
        'initialized': True,
        'data': data,
    }


def get_group_rotation_state(group):
    """Return persisted rotation information, or an explicit uninitialized state."""

    rotation = group._state.fields_cache.get('rotation')
    if rotation is None and 'rotation' not in group._state.fields_cache:
        rotation = (
            GroupRotation.objects.select_related('current_membership__user')
            .filter(group_id=group.pk)
            .first()
        )
    if rotation is None:
        return uninitialized_rotation_state()
    return serialize_rotation_state(rotation, group=group)


def _group_id(group):
    if isinstance(group, GroupRotation):
        group = group.group_id
    group_id = getattr(group, 'pk', group)
    try:
        return uuid.UUID(str(group_id))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValidationError({'group': 'A valid group ID is required.'}) from exc


def _expected_group_key(memberships):
    return Group.canonical_group_key(
        sorted(
            (membership.user_id for membership in memberships),
            key=str,
        )
    )


def _validate_group_for_new_rotation(group, memberships):
    """Validate the complete original membership set before first initialization."""

    if len(memberships) < 2:
        raise RotationInitializationError(
            RotationInitializationReason.INSUFFICIENT_PARTICIPANTS,
            'At least two original participants are required to initialize a rotation.',
        )

    membership_by_user = {}
    for membership in memberships:
        if membership.user_id in membership_by_user:
            raise RotationInitializationError(
                RotationInitializationReason.MEMBERSHIP_INCONSISTENCY,
                'A group cannot contain duplicate participant memberships.',
            )
        membership_by_user[membership.user_id] = membership
        if membership.status != GroupMembership.Status.ACTIVE:
            raise RotationInitializationError(
                RotationInitializationReason.EXITED_MEMBERSHIP,
                'Groups with exited memberships cannot initialize a rotation.',
            )

    if group.group_key != _expected_group_key(memberships):
        raise RotationInitializationError(
            RotationInitializationReason.GROUP_KEY_MISMATCH,
            'The stored group key does not match the original membership set.',
        )

    if group.first_payer_id is None:
        raise RotationInitializationError(
            RotationInitializationReason.MISSING_FIRST_PAYER,
            'A saved first payer is required to initialize a rotation.',
        )

    first_payer_membership = membership_by_user.get(group.first_payer_id)
    if first_payer_membership is None:
        raise RotationInitializationError(
            RotationInitializationReason.INVALID_FIRST_PAYER,
            'The saved first payer must belong to the original membership set.',
        )
    if first_payer_membership.status != GroupMembership.Status.ACTIVE:
        raise RotationInitializationError(
            RotationInitializationReason.INVALID_FIRST_PAYER,
            'The saved first payer must have an active membership.',
        )

    return membership_by_user, first_payer_membership


def _validate_existing_rotation(group, memberships, rotation, rotation_members):
    """Validate an existing rotation without repairing or rebuilding it."""

    membership_by_id = {membership.id: membership for membership in memberships}
    if len(memberships) < 2 or group.group_key != _expected_group_key(memberships):
        raise RotationInitializationError(
            RotationInitializationReason.ROTATION_INCONSISTENCY,
            'The group identity or original membership set is inconsistent.',
        )
    if group.first_payer_id is None:
        raise RotationInitializationError(
            RotationInitializationReason.ROTATION_INCONSISTENCY,
            'An initialized rotation requires a saved first payer.',
        )
    if rotation.version < 1 or len(rotation_members) != len(memberships):
        raise RotationInitializationError(
            RotationInitializationReason.ROTATION_INCONSISTENCY,
            'The persisted rotation is incomplete or has an invalid version.',
        )

    positions = sorted(member.position for member in rotation_members)
    if positions != list(range(len(memberships))):
        raise RotationInitializationError(
            RotationInitializationReason.ROTATION_INCONSISTENCY,
            'Rotation positions must be complete and contiguous.',
        )

    rotation_membership_ids = {member.membership_id for member in rotation_members}
    if rotation_membership_ids != set(membership_by_id):
        raise RotationInitializationError(
            RotationInitializationReason.ROTATION_INCONSISTENCY,
            'Rotation members must match the complete original membership set.',
        )

    position_zero = next(member for member in rotation_members if member.position == 0)
    if membership_by_id[position_zero.membership_id].user_id != group.first_payer_id:
        raise RotationInitializationError(
            RotationInitializationReason.ROTATION_INCONSISTENCY,
            'The first payer must remain at rotation position zero.',
        )
    if rotation.current_membership_id not in rotation_membership_ids:
        raise RotationInitializationError(
            RotationInitializationReason.ROTATION_INCONSISTENCY,
            'The current membership must be part of the persisted rotation.',
        )


validate_rotation_integrity = _validate_existing_rotation


def _initialize_locked(group_id, dry_run=False):
    """Initialize one group while holding locks in the approved order."""

    group = Group.objects.select_for_update().get(pk=group_id)

    # Group -> GroupRotation -> GroupMembership -> RotationMember.
    rotation = (
        GroupRotation.objects.select_for_update()
        .filter(group_id=group.pk)
        .first()
    )
    memberships = list(
        GroupMembership.objects.select_for_update()
        .filter(group_id=group.pk)
        .order_by('user_id', 'id')
    )

    if rotation is not None:
        rotation_members = list(
            RotationMember.objects.select_for_update()
            .filter(rotation_id=rotation.pk)
            .order_by('position', 'id')
        )
        _validate_existing_rotation(group, memberships, rotation, rotation_members)
        persisted_rotation = (
            GroupRotation.objects.select_related('current_membership__user')
            .get(pk=rotation.pk)
        )
        return RotationInitializationResult(
            group=group,
            rotation=persisted_rotation,
            created=False,
            status='already_initialized',
        )

    membership_by_user, first_payer_membership = _validate_group_for_new_rotation(
        group,
        memberships,
    )
    ordered_memberships = [first_payer_membership]
    ordered_memberships.extend(
        membership
        for user_id, membership in sorted(
            membership_by_user.items(),
            key=lambda item: str(item[0]),
        )
        if user_id != group.first_payer_id
    )

    if dry_run:
        return RotationInitializationResult(
            group=group,
            rotation=None,
            created=False,
            status='would_initialize',
        )

    try:
        # Keep the uniqueness-conflict recovery inside a savepoint. The outer
        # group transaction remains usable if another trusted writer won a
        # legitimate race before the group lock was acquired.
        with transaction.atomic():
            rotation = GroupRotation.objects.create(
                group=group,
                current_membership=first_payer_membership,
                version=1,
            )
    except IntegrityError:
        raced_rotation = (
            GroupRotation.objects.select_for_update()
            .filter(group_id=group.pk)
            .first()
        )
        if raced_rotation is None:
            raise
        raced_members = list(
            RotationMember.objects.select_for_update()
            .filter(rotation_id=raced_rotation.pk)
            .order_by('position', 'id')
        )
        _validate_existing_rotation(group, memberships, raced_rotation, raced_members)
        persisted_rotation = (
            GroupRotation.objects.select_related('current_membership__user')
            .get(pk=raced_rotation.pk)
        )
        return RotationInitializationResult(
            group=group,
            rotation=persisted_rotation,
            created=False,
            status='already_initialized',
        )
    RotationMember.objects.bulk_create([
        RotationMember(
            rotation=rotation,
            membership=membership,
            position=position,
        )
        for position, membership in enumerate(ordered_memberships)
    ])

    persisted_rotation = (
        GroupRotation.objects.select_related('current_membership__user')
        .get(pk=rotation.pk)
    )
    return RotationInitializationResult(
        group=group,
        rotation=persisted_rotation,
        created=True,
        status='initialized',
    )


def initialize_group_rotation(group, *, dry_run=False):
    """Atomically initialize or safely reuse the rotation for ``group``.

    Existing valid rotations are returned unchanged. Existing invalid rotations
    are reported and never repaired. ``dry_run`` performs all validation and
    locking but does not create database records.
    """

    with transaction.atomic():
        return _initialize_locked(_group_id(group), dry_run=dry_run)


# Explicit aliases keep later callers on one implementation and one contract.
initialize_rotation_for_group = initialize_group_rotation
ensure_group_rotation = initialize_group_rotation


@dataclass(frozen=True)
class RotationAdvancementResult:
    group: Group
    rotation: GroupRotation
    previous_membership: GroupMembership
    next_membership: GroupMembership

    @property
    def state(self):
        return serialize_rotation_state(self.rotation, group=self.group)


def _load_rotation_context(group, *, lock=False):
    """Load a group and its rotation graph in the approved lock order."""

    group_id = _group_id(group)
    group_queryset = Group.objects
    if lock:
        group_queryset = group_queryset.select_for_update()
    try:
        locked_group = group_queryset.get(pk=group_id)
    except Group.DoesNotExist as exc:
        raise RotationAdvancementError(
            RotationAdvancementReason.GROUP_NOT_FOUND,
            'The requested group does not exist.',
        ) from exc

    if locked_group.status != Group.Status.ACTIVE:
        raise RotationAdvancementError(
            RotationAdvancementReason.GROUP_UNAVAILABLE,
            'Archived groups cannot advance their rotations.',
        )

    rotation_queryset = GroupRotation.objects
    if lock:
        rotation_queryset = rotation_queryset.select_for_update()
    rotation = rotation_queryset.filter(group_id=locked_group.pk).first()
    if rotation is None:
        raise RotationAdvancementError(
            RotationAdvancementReason.ROTATION_UNINITIALIZED,
            'The group has no initialized rotation.',
        )

    membership_queryset = GroupMembership.objects.filter(
        group_id=locked_group.pk,
    ).order_by('user_id', 'id')
    if lock:
        membership_queryset = membership_queryset.select_for_update()
    memberships = list(membership_queryset)

    rotation_member_queryset = RotationMember.objects.filter(
        rotation_id=rotation.pk,
    ).order_by('position', 'id')
    if lock:
        rotation_member_queryset = rotation_member_queryset.select_for_update()
    rotation_members = list(rotation_member_queryset)
    return locked_group, rotation, memberships, rotation_members


def _validate_operational_group(group, memberships):
    """Apply payment-session eligibility rules to a locked group snapshot."""

    from apps.groups.services import is_group_available_for_new_payment_sessions

    if not is_group_available_for_new_payment_sessions(group):
        raise RotationAdvancementError(
            RotationAdvancementReason.GROUP_UNAVAILABLE,
            'The group is unavailable for new payment sessions.',
        )

    active_memberships = [
        membership
        for membership in memberships
        if membership.status == GroupMembership.Status.ACTIVE
    ]
    if len(active_memberships) < 2:
        raise RotationAdvancementError(
            RotationAdvancementReason.INSUFFICIENT_ELIGIBLE_MEMBERS,
            'At least two active group memberships are required to advance.',
        )


def _find_current_rotation_member(rotation, rotation_members):
    for rotation_member in rotation_members:
        if rotation_member.membership_id == rotation.current_membership_id:
            return rotation_member
    raise RotationAdvancementError(
        RotationAdvancementReason.ROTATION_INCONSISTENCY,
        'The current membership is not present in the rotation order.',
    )


def _validate_advancement_integrity(group, memberships, rotation, rotation_members):
    try:
        validate_rotation_integrity(
            group,
            memberships,
            rotation,
            rotation_members,
        )
    except RotationInitializationError as exc:
        message = exc.messages[0] if exc.messages else 'Rotation integrity validation failed.'
        raise RotationAdvancementError(
            RotationAdvancementReason.ROTATION_INCONSISTENCY,
            message,
        ) from exc


def _next_rotation_member(rotation, rotation_members):
    current_member = _find_current_rotation_member(rotation, rotation_members)
    current_index = rotation_members.index(current_member)
    return rotation_members[(current_index + 1) % len(rotation_members)]


def _payer_summary(membership):
    return {
        'membership_id': str(membership.id),
        'user_id': str(membership.user_id),
        'display_name': membership.user.name,
        'profile_image': profile_image_url(membership.user),
        'membership_status': membership.status,
    }


def get_group_rotation_detail_state(group):
    """Return the read-only, member-authorized rotation API representation."""

    rotation = (
        GroupRotation.objects.select_related('current_membership__user')
        .prefetch_related(
            Prefetch(
                'members',
                queryset=RotationMember.objects.select_related(
                    'membership__user',
                ).order_by('position', 'id'),
            ),
        )
        .filter(group_id=group.pk)
        .first()
    )
    if rotation is None:
        return uninitialized_rotation_state()

    memberships = list(
        GroupMembership.objects.select_related('user')
        .filter(group_id=group.pk)
        .order_by('user_id', 'id')
    )
    rotation_members = list(
        rotation.members.all()
    )
    return build_group_rotation_detail_state(
        group,
        rotation=rotation,
        memberships=memberships,
        rotation_members=rotation_members,
    )


def build_group_rotation_detail_state(
    group,
    *,
    rotation,
    memberships,
    rotation_members,
):
    """Build the rotation read projection from already-loaded rows.

    Group listing uses this helper with bounded prefetches so it can reuse the
    detail endpoint's validation and operational semantics without issuing one
    rotation query per listed group.
    """

    try:
        validate_rotation_integrity(
            group,
            memberships,
            rotation,
            rotation_members,
        )
    except RotationInitializationError as exc:
        message = exc.messages[0] if exc.messages else 'Rotation integrity validation failed.'
        raise RotationRetrievalError(
            RotationInitializationReason.ROTATION_INCONSISTENCY,
            message,
        ) from exc

    group._prefetched_objects_cache = {
        **getattr(group, '_prefetched_objects_cache', {}),
        'memberships': memberships,
    }
    state = serialize_rotation_state(
        rotation,
        group=group,
        rotation_members=rotation_members,
    )
    data = state['data']
    first_payer_membership = next(
        (
            membership
            for membership in memberships
            if membership.user_id == group.first_payer_id
        ),
        None,
    )
    data['first_payer'] = (
        _payer_summary(first_payer_membership)
        if first_payer_membership is not None
        else None
    )
    data['historical_current_payer'] = _payer_summary(rotation.current_membership)
    if data['operational']:
        data['operational_current_payer'] = _payer_summary(rotation.current_membership)
        data['next_payer'] = _payer_summary(
            _next_rotation_member(rotation, rotation_members).membership,
        )
    else:
        data['operational_current_payer'] = None
        data['next_payer'] = None
    return state


def _normalize_expected_version(expected_version):
    if isinstance(expected_version, bool):
        raise RotationAdvancementError(
            RotationAdvancementReason.INVALID_EXPECTED_VERSION,
            'The expected rotation version must be a positive integer.',
        )
    try:
        normalized = int(expected_version)
    except (TypeError, ValueError) as exc:
        raise RotationAdvancementError(
            RotationAdvancementReason.INVALID_EXPECTED_VERSION,
            'The expected rotation version must be a positive integer.',
        ) from exc
    if normalized < 1:
        raise RotationAdvancementError(
            RotationAdvancementReason.INVALID_EXPECTED_VERSION,
            'The expected rotation version must be a positive integer.',
        )
    return normalized


def _normalize_expected_membership(expected_current_membership_id):
    try:
        return uuid.UUID(str(expected_current_membership_id))
    except (AttributeError, TypeError, ValueError) as exc:
        raise RotationAdvancementError(
            RotationAdvancementReason.INVALID_EXPECTED_MEMBERSHIP,
            'The expected current membership must be a valid UUID.',
        ) from exc


def get_next_rotation_member(group):
    """Return the next persisted rotation member without modifying state."""

    loaded_group, rotation, memberships, rotation_members = _load_rotation_context(group)
    _validate_advancement_integrity(
        loaded_group,
        memberships,
        rotation,
        rotation_members,
    )
    _validate_operational_group(loaded_group, memberships)
    return _next_rotation_member(rotation, rotation_members)


def get_next_membership(group):
    """Return the next active rotation membership without modifying state."""

    return get_next_rotation_member(group).membership


def get_next_payer(group):
    """Return the next payer membership used by future payment services."""

    return get_next_membership(group)


calculate_next_payer = get_next_payer
calculate_next_membership = get_next_membership


def advance_rotation(
    group_id,
    expected_version,
    expected_current_membership_id,
):
    """Advance one position using locked state and optimistic preconditions.

    The nested ``atomic()`` block is a savepoint when called from a Phase 8
    payment transaction; it never commits independently of an outer transaction.
    """

    normalized_version = _normalize_expected_version(expected_version)
    normalized_membership_id = _normalize_expected_membership(
        expected_current_membership_id,
    )

    with transaction.atomic():
        group, rotation, memberships, rotation_members = _load_rotation_context(
            group_id,
            lock=True,
        )
        _validate_operational_group(group, memberships)
        _validate_advancement_integrity(
            group,
            memberships,
            rotation,
            rotation_members,
        )

        if rotation.version != normalized_version:
            raise RotationAdvancementError(
                RotationAdvancementReason.STALE_VERSION,
                'The rotation version is stale; reload before advancing.',
            )
        if rotation.current_membership_id != normalized_membership_id:
            raise RotationAdvancementError(
                RotationAdvancementReason.CURRENT_MEMBERSHIP_MISMATCH,
                'The expected current membership does not match the persisted rotation.',
            )

        current_membership = next(
            (
                membership
                for membership in memberships
                if membership.id == rotation.current_membership_id
            ),
            None,
        )
        if current_membership is None:
            raise RotationAdvancementError(
                RotationAdvancementReason.ROTATION_INCONSISTENCY,
                'The persisted current membership is not in the group.',
            )
        if current_membership.status != GroupMembership.Status.ACTIVE:
            raise RotationAdvancementError(
                RotationAdvancementReason.CURRENT_MEMBERSHIP_INACTIVE,
                'An inactive current membership cannot advance the rotation.',
            )

        next_rotation_member = _next_rotation_member(rotation, rotation_members)
        next_membership = next(
            membership
            for membership in memberships
            if membership.id == next_rotation_member.membership_id
        )
        if next_membership.status != GroupMembership.Status.ACTIVE:
            raise RotationAdvancementError(
                RotationAdvancementReason.CURRENT_MEMBERSHIP_INACTIVE,
                'A rotation cannot skip an inactive membership.',
            )

        rotation.current_membership = next_membership
        rotation.version += 1
        rotation.save(update_fields=(
            'current_membership',
            'version',
            'updated_at',
        ))
        updated_rotation = (
            GroupRotation.objects.select_related('current_membership__user')
            .get(pk=rotation.pk)
        )
        return RotationAdvancementResult(
            group=group,
            rotation=updated_rotation,
            previous_membership=current_membership,
            next_membership=next_membership,
        )


