"""Pure payment request validation and idempotency helpers.

This module deliberately performs no payment creation and no rotation mutation.
Phase 8.4 must call the idempotency lookup only after acquiring the existing
group-first locks inside its outer database transaction.
"""

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Prefetch

from apps.groups.models import Group, GroupMembership
from apps.accounts.image_processing import profile_image_url
from apps.groups.services import is_group_available_for_new_payment_sessions
from apps.rotations.models import GroupRotation, RotationMember
from apps.rotations.services import (
    RotationAdvancementError,
    RotationInitializationError,
    advance_rotation,
    validate_rotation_integrity,
)

from .models import (
    IDEMPOTENCY_KEY_PATTERN,
    Payment,
    PaymentParticipantSnapshot,
    normalize_payment_amount,
    normalize_payment_notes,
)


MAX_ROTATION_VERSION = 2_147_483_646
EXPECTED_VERSION_PATTERN = re.compile(r'^[0-9]+$')
PAYMENT_REQUEST_FIELDS = frozenset({
    'amount',
    'notes',
    'idempotency_key',
    'expected_rotation_version',
})
REQUIRED_PAYMENT_REQUEST_FIELDS = frozenset({
    'amount',
    'idempotency_key',
    'expected_rotation_version',
})


class PaymentRequestValidationError(ValidationError):
    """Structured validation failure for a payment confirmation request."""

    def __init__(self, detail, reason='invalid_payment_request'):
        self.reason = reason
        super().__init__(detail)


class IdempotencyStatus:
    """Stable internal outcomes for a group-scoped idempotency lookup."""

    NEW_REQUEST = 'new_request'
    AUTHORIZED_REPLAY = 'authorized_replay'
    CONFLICT = 'idempotency_conflict'
    UNAUTHORIZED = 'unauthorized_replay'


class IdempotencyReason:
    KEY_NOT_FOUND = 'key_not_found'
    REQUEST_MISMATCH = 'request_mismatch'
    REQUESTER_NOT_ORIGINAL_PAYER = 'requester_not_original_payer'


class PaymentConfirmationReason:
    INVALID_REQUEST = 'invalid_request'
    GROUP_NOT_FOUND = 'group_not_found'
    NOT_MEMBER = 'not_member'
    MEMBERSHIP_INACTIVE = 'membership_inactive'
    GROUP_UNAVAILABLE = 'group_unavailable'
    ROTATION_UNINITIALIZED = 'rotation_uninitialized'
    ROTATION_INTEGRITY = 'rotation_integrity'
    CURRENT_PAYER_MISMATCH = 'current_payer_mismatch'
    CURRENT_PAYER_INACTIVE = 'current_payer_inactive'
    STALE_VERSION = 'stale_version'
    IDEMPOTENCY_CONFLICT = 'idempotency_conflict'
    UNAUTHORIZED_REPLAY = 'unauthorized_replay'
    DATABASE_CONFLICT = 'database_conflict'
    ADVANCEMENT_MISMATCH = 'advancement_mismatch'


class PaymentConfirmationError(ValidationError):
    """Expected validation, authorization or consistency failure."""

    def __init__(self, reason, message, detail=None):
        self.reason = reason
        self.detail = detail
        super().__init__(message)


class PaymentHistoryAccessError(ValidationError):
    """The requester cannot access payment history for the requested group."""

    def __init__(self, message='The requested group was not found.'):
        self.reason = 'group_not_found'
        super().__init__(message)


@dataclass(frozen=True)
class NormalizedPaymentRequest:
    """Canonical request data consumed by the future confirmation service."""

    amount: Decimal
    notes: str | None
    idempotency_key: str
    expected_rotation_version: int
    currency: str = 'INR'


@dataclass(frozen=True)
class IdempotencyResult:
    """Non-mutating result of comparing a request with an existing payment."""

    status: str
    payment: Payment | None = None
    reason: str | None = None
    conflicting_fields: tuple[str, ...] = ()

    @property
    def is_new_request(self):
        return self.status == IdempotencyStatus.NEW_REQUEST

    @property
    def is_replay(self):
        return self.status == IdempotencyStatus.AUTHORIZED_REPLAY

    @property
    def is_conflict(self):
        return self.status == IdempotencyStatus.CONFLICT

    @property
    def is_unauthorized(self):
        return self.status == IdempotencyStatus.UNAUTHORIZED


@dataclass(frozen=True)
class PaymentConfirmationResult:
    """The committed payment outcome returned by the confirmation service."""

    payment: Payment
    participant_snapshots: tuple[PaymentParticipantSnapshot, ...]
    replayed: bool
    rotation_version_before: int
    rotation_version_after: int


@dataclass(frozen=True)
class _LockedPaymentContext:
    group: Group
    rotation: GroupRotation | None
    memberships: tuple[GroupMembership, ...]
    rotation_members: tuple[RotationMember, ...]


def _validation_messages(exc):
    messages = getattr(exc, 'messages', None)
    return messages or [str(exc)]


def _normalize_expected_rotation_version(value):
    if isinstance(value, bool) or isinstance(value, float):
        raise ValidationError('Expected rotation version must be a positive integer.')

    if isinstance(value, int):
        normalized = value
    elif isinstance(value, Decimal):
        if not value.is_finite() or value != value.to_integral_value():
            raise ValidationError('Expected rotation version must be a positive integer.')
        normalized = int(value)
    elif isinstance(value, str):
        candidate = value.strip()
        if EXPECTED_VERSION_PATTERN.fullmatch(candidate) is None:
            raise ValidationError('Expected rotation version must be a positive integer.')
        normalized = int(candidate)
    else:
        raise ValidationError('Expected rotation version must be a positive integer.')

    if normalized < 1 or normalized > MAX_ROTATION_VERSION:
        raise ValidationError(
            'Expected rotation version is outside the supported integer range.'
        )
    return normalized


def _validate_idempotency_key(value):
    if not isinstance(value, str) or not (1 <= len(value) <= 128):
        raise ValidationError(
            'Idempotency key must be 1-128 ASCII characters matching '
            '[A-Za-z0-9._~-]+.'
        )
    if IDEMPOTENCY_KEY_PATTERN.fullmatch(value) is None:
        raise ValidationError(
            'Idempotency key must be 1-128 ASCII characters matching '
            '[A-Za-z0-9._~-]+.'
        )
    return value


def normalize_payment_request(payload):
    """Validate and canonicalize a payment request without database writes."""

    if not isinstance(payload, Mapping):
        raise PaymentRequestValidationError(
            {'non_field_errors': ['Payment request must be an object.']},
        )

    errors = {}
    unexpected_fields = sorted(
        (str(field) for field in set(payload) - PAYMENT_REQUEST_FIELDS),
    )
    if unexpected_fields:
        errors['non_field_errors'] = [
            'Unexpected payment request fields are not accepted: '
            + ', '.join(unexpected_fields) + '.'
        ]

    missing_fields = sorted(REQUIRED_PAYMENT_REQUEST_FIELDS - set(payload))
    if missing_fields:
        for field in missing_fields:
            errors[field] = ['This field is required.']

    if errors:
        raise PaymentRequestValidationError(errors)

    try:
        amount = normalize_payment_amount(payload['amount'])
    except ValidationError as exc:
        errors['amount'] = _validation_messages(exc)
        amount = None

    try:
        idempotency_key = _validate_idempotency_key(payload['idempotency_key'])
    except ValidationError as exc:
        errors['idempotency_key'] = _validation_messages(exc)
        idempotency_key = None

    try:
        expected_rotation_version = _normalize_expected_rotation_version(
            payload['expected_rotation_version'],
        )
    except ValidationError as exc:
        errors['expected_rotation_version'] = _validation_messages(exc)
        expected_rotation_version = None

    notes = normalize_payment_notes(payload.get('notes'))
    if notes is not None and len(notes) > 500:
        errors['notes'] = ['Notes must be 500 characters or fewer.']

    if errors:
        raise PaymentRequestValidationError(errors)

    return NormalizedPaymentRequest(
        amount=amount,
        notes=notes,
        idempotency_key=idempotency_key,
        expected_rotation_version=expected_rotation_version,
        currency='INR',
    )


def _payment_queryset_for_replay():
    return Payment.objects.select_related(
        'group',
        'payer_membership__user',
    )


def _payment_with_snapshots(payment_id):
    return (
        _payment_queryset_for_replay()
        .prefetch_related(
            Prefetch(
                'participant_snapshots',
                queryset=PaymentParticipantSnapshot.objects.select_related(
                    'membership__user',
                ).order_by(
                    'rotation_position',
                    'id',
                ),
            ),
        )
        .get(pk=payment_id)
    )


def get_recent_payment_history_queryset(group_id, *, limit=5):
    """Return a bounded confirmed-payment read queryset with snapshots."""

    if not isinstance(limit, int) or limit < 1:
        raise ValueError('limit must be a positive integer.')

    return (
        Payment.objects
        .filter(
            group_id=group_id,
            status=Payment.Status.CONFIRMED,
        )
        .select_related('group')
        .prefetch_related(
            Prefetch(
                'participant_snapshots',
                queryset=(
                    PaymentParticipantSnapshot.objects
                    .select_related('membership__user')
                    .only(
                        'id',
                        'payment_id',
                        'membership_id',
                        'user_id_snapshot',
                        'display_name_snapshot',
                        'rotation_position',
                        'membership__user__id',
                        'membership__user__profile_image',
                    )
                    .order_by('rotation_position', 'id')
                ),
            ),
        )
        .order_by('-created_at', '-id')[:limit]
    )


def payment_details_data(
    payment,
    snapshots=None,
    *,
    replayed=None,
    rotation_version_before=None,
    rotation_version_after=None,
):
    """Build the shared immutable snapshot-based payment representation."""

    if snapshots is None:
        snapshots = tuple(payment.participant_snapshots.all())
    payer_snapshot = next(
        (
            snapshot
            for snapshot in snapshots
            if snapshot.membership_id == payment.payer_membership_id
        ),
        None,
    )
    if payer_snapshot is None:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.ROTATION_INTEGRITY,
            'The payer is missing from the participant snapshot set.',
        )

    data = {
        'id': payment.pk,
        'group_id': payment.group_id,
        'amount': payment.amount,
        'currency': payment.currency,
        'notes': payment.notes,
        'status': payment.status,
        'payer': {
            'membership_id': payer_snapshot.membership_id,
            'user_id': payer_snapshot.user_id_snapshot,
            'display_name': payer_snapshot.display_name_snapshot,
            'profile_image': profile_image_url(payer_snapshot.membership.user),
        },
        'participants': [
            {
                'membership_id': snapshot.membership_id,
                'user_id': snapshot.user_id_snapshot,
                'display_name': snapshot.display_name_snapshot,
                'profile_image': profile_image_url(snapshot.membership.user),
                'rotation_position': snapshot.rotation_position,
            }
            for snapshot in snapshots
        ],
        'rotation_version_before': (
            payment.rotation_version_before
            if rotation_version_before is None
            else rotation_version_before
        ),
        'rotation_version_after': (
            payment.rotation_version_after
            if rotation_version_after is None
            else rotation_version_after
        ),
        'created_at': payment.created_at,
    }
    if replayed is not None:
        data['replayed'] = replayed
    return data


def check_payment_idempotency(group, requester, request):
    """Compare a normalized request with a group-scoped existing payment.

    This helper is intentionally non-mutating and does not lock rows. Phase 8.4
    must call it only after locking the group, rotation and memberships in the
    established group-first order. The database uniqueness constraints remain
    the final protection against concurrent duplicate submissions.
    """

    if not isinstance(request, NormalizedPaymentRequest):
        raise TypeError('request must be a NormalizedPaymentRequest instance.')

    group_id = getattr(group, 'pk', group)
    payment = (
        _payment_queryset_for_replay()
        .filter(
            group_id=group_id,
            idempotency_key=request.idempotency_key,
        )
        .first()
    )
    if payment is None:
        return IdempotencyResult(
            status=IdempotencyStatus.NEW_REQUEST,
            reason=IdempotencyReason.KEY_NOT_FOUND,
        )

    requester_id = getattr(requester, 'pk', None)
    if not getattr(requester, 'is_active', False) or requester_id != payment.payer_membership.user_id:
        return IdempotencyResult(
            status=IdempotencyStatus.UNAUTHORIZED,
            reason=IdempotencyReason.REQUESTER_NOT_ORIGINAL_PAYER,
        )

    conflicting_fields = []
    if payment.amount != request.amount:
        conflicting_fields.append('amount')
    if payment.currency != request.currency:
        conflicting_fields.append('currency')
    if normalize_payment_notes(payment.notes) != request.notes:
        conflicting_fields.append('notes')
    if payment.rotation_version_before != request.expected_rotation_version:
        conflicting_fields.append('expected_rotation_version')

    if conflicting_fields:
        return IdempotencyResult(
            status=IdempotencyStatus.CONFLICT,
            reason=IdempotencyReason.REQUEST_MISMATCH,
            conflicting_fields=tuple(conflicting_fields),
        )

    return IdempotencyResult(
        status=IdempotencyStatus.AUTHORIZED_REPLAY,
        payment=_payment_with_snapshots(payment.pk),
    )


def get_payment_history_queryset(user, group_id):
    """Return an authorized, read-only payment history queryset.

    Active members can see the complete group history. An exited member can
    see only payments whose immutable participant snapshot contains that
    member's historical membership. Authorization is resolved before this
    queryset is returned, so pagination and counts cannot disclose another
    group's history.
    """

    if not getattr(user, 'is_active', False):
        raise PaymentHistoryAccessError()

    try:
        normalized_group_id = uuid.UUID(str(getattr(group_id, 'pk', group_id)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise PaymentHistoryAccessError() from exc

    membership = (
        GroupMembership.objects
        .filter(group_id=normalized_group_id, user_id=getattr(user, 'pk', None))
        .only('id', 'status')
        .first()
    )
    if membership is None:
        raise PaymentHistoryAccessError()

    payments = (
        Payment.objects
        .filter(
            group_id=normalized_group_id,
            status=Payment.Status.CONFIRMED,
        )
        .select_related('group')
        .prefetch_related(
            Prefetch(
                'participant_snapshots',
                queryset=(
                    PaymentParticipantSnapshot.objects
                    .select_related('membership__user')
                    .only(
                        'id',
                        'payment_id',
                        'membership_id',
                        'user_id_snapshot',
                        'display_name_snapshot',
                        'rotation_position',
                        'membership__user__id',
                        'membership__user__profile_image',
                    )
                    .order_by('rotation_position', 'id')
                ),
            ),
        )
        .order_by('-created_at', '-id')
    )

    if membership.status == GroupMembership.Status.ACTIVE:
        return payments

    if membership.status == GroupMembership.Status.EXITED:
        participated = PaymentParticipantSnapshot.objects.filter(
            payment__group_id=normalized_group_id,
            membership_id=membership.pk,
        ).exists()
        if participated:
            return payments.filter(
                participant_snapshots__membership_id=membership.pk,
            )

    raise PaymentHistoryAccessError()


normalize_payment_confirmation_request = normalize_payment_request
lookup_payment_idempotency = check_payment_idempotency


def _normalize_confirmation_group_id(group_id):
    raw_group_id = getattr(group_id, 'pk', group_id)
    try:
        return uuid.UUID(str(raw_group_id))
    except (AttributeError, TypeError, ValueError) as exc:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.GROUP_NOT_FOUND,
            'The requested group does not exist.',
        ) from exc


def _load_locked_payment_context(group_id):
    """Load all confirmation rows in the established group-first lock order."""

    normalized_group_id = _normalize_confirmation_group_id(group_id)
    try:
        group = Group.objects.select_for_update().get(pk=normalized_group_id)
    except Group.DoesNotExist as exc:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.GROUP_NOT_FOUND,
            'The requested group does not exist.',
        ) from exc

    rotation = (
        GroupRotation.objects.select_for_update()
        .filter(group_id=group.pk)
        .first()
    )
    memberships = tuple(
        GroupMembership.objects.select_for_update()
        .select_related('user')
        .filter(group_id=group.pk)
        .order_by('user_id', 'id')
    )
    rotation_members = ()
    if rotation is not None:
        rotation_members = tuple(
            RotationMember.objects.select_for_update()
            .filter(rotation_id=rotation.pk)
            .order_by('position', 'id')
        )

    group._prefetched_objects_cache = {
        **getattr(group, '_prefetched_objects_cache', {}),
        'memberships': list(memberships),
    }
    return _LockedPaymentContext(
        group=group,
        rotation=rotation,
        memberships=memberships,
        rotation_members=rotation_members,
    )


def _confirmation_replay_result(idempotency_result):
    if idempotency_result.is_replay:
        payment = idempotency_result.payment
        snapshots = tuple(payment.participant_snapshots.all())
        return PaymentConfirmationResult(
            payment=payment,
            participant_snapshots=snapshots,
            replayed=True,
            rotation_version_before=payment.rotation_version_before,
            rotation_version_after=payment.rotation_version_after,
        )

    if idempotency_result.is_conflict:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.IDEMPOTENCY_CONFLICT,
            'The idempotency key was already used with different request data.',
            detail={
                'conflicting_fields': idempotency_result.conflicting_fields,
            },
        )

    if idempotency_result.is_unauthorized:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.UNAUTHORIZED_REPLAY,
            'This payment replay is not authorized.',
        )

    return None


def _validate_confirmation_request(request):
    if not isinstance(request, NormalizedPaymentRequest):
        raise PaymentConfirmationError(
            PaymentConfirmationReason.INVALID_REQUEST,
            'A normalized payment request is required.',
        )
    if request.currency != 'INR':
        raise PaymentConfirmationError(
            PaymentConfirmationReason.INVALID_REQUEST,
            'Only INR payments are supported.',
        )


def _validate_locked_new_payment(user, context, request):
    memberships_by_id = {
        membership.id: membership
        for membership in context.memberships
    }
    requester_id = getattr(user, 'pk', None)
    requester_membership = next(
        (
            membership
            for membership in context.memberships
            if membership.user_id == requester_id
        ),
        None,
    )
    if requester_membership is None:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.NOT_MEMBER,
            'Only a group member can confirm a payment.',
        )
    if requester_membership.status != GroupMembership.Status.ACTIVE:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.MEMBERSHIP_INACTIVE,
            'An inactive group membership cannot confirm a new payment.',
        )

    if not is_group_available_for_new_payment_sessions(context.group):
        raise PaymentConfirmationError(
            PaymentConfirmationReason.GROUP_UNAVAILABLE,
            'The group is unavailable for new payments.',
        )
    if context.rotation is None:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.ROTATION_UNINITIALIZED,
            'The group has no initialized rotation.',
        )

    try:
        validate_rotation_integrity(
            context.group,
            list(context.memberships),
            context.rotation,
            list(context.rotation_members),
        )
    except RotationInitializationError as exc:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.ROTATION_INTEGRITY,
            'The stored rotation state is inconsistent.',
        ) from exc

    active_memberships = [
        membership
        for membership in context.memberships
        if membership.status == GroupMembership.Status.ACTIVE
    ]
    if len(active_memberships) < 2:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.GROUP_UNAVAILABLE,
            'At least two active group memberships are required.',
        )

    current_membership = memberships_by_id.get(
        context.rotation.current_membership_id,
    )
    if current_membership is None:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.ROTATION_INTEGRITY,
            'The stored current payer is not part of the group rotation.',
        )
    if current_membership.status != GroupMembership.Status.ACTIVE:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.CURRENT_PAYER_INACTIVE,
            'The current payer membership is inactive.',
        )
    if current_membership.user_id != requester_id:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.CURRENT_PAYER_MISMATCH,
            'Only the current payer can confirm this payment.',
        )
    if context.rotation.version != request.expected_rotation_version:
        raise PaymentConfirmationError(
            PaymentConfirmationReason.STALE_VERSION,
            'The rotation version is stale; reload before confirming.',
        )

    return current_membership


def _create_payment_snapshots(payment, context):
    memberships_by_id = {
        membership.id: membership
        for membership in context.memberships
    }
    snapshots = []
    for rotation_member in context.rotation_members:
        membership = memberships_by_id.get(rotation_member.membership_id)
        if membership is None:
            raise PaymentConfirmationError(
                PaymentConfirmationReason.ROTATION_INTEGRITY,
                'The rotation contains an unknown participant membership.',
            )
        snapshots.append(
            PaymentParticipantSnapshot.objects.create(
                payment=payment,
                membership=membership,
                user_id_snapshot=membership.user_id,
                display_name_snapshot=membership.user.name,
                rotation_position=rotation_member.position,
            )
        )

    if not any(
        snapshot.membership_id == payment.payer_membership_id
        for snapshot in snapshots
    ):
        raise PaymentConfirmationError(
            PaymentConfirmationReason.ROTATION_INTEGRITY,
            'The payer is missing from the participant snapshot set.',
        )
    if len({snapshot.membership_id for snapshot in snapshots}) != len(snapshots):
        raise PaymentConfirmationError(
            PaymentConfirmationReason.ROTATION_INTEGRITY,
            'The participant snapshot set contains duplicate memberships.',
        )
    if len({snapshot.rotation_position for snapshot in snapshots}) != len(snapshots):
        raise PaymentConfirmationError(
            PaymentConfirmationReason.ROTATION_INTEGRITY,
            'The participant snapshot set contains duplicate positions.',
        )
    return tuple(snapshots)


def _payment_from_integrity_conflict(context, user, request):
    """Re-check idempotency after a savepoint-protected uniqueness failure."""

    result = check_payment_idempotency(context.group, user, request)
    replay = _confirmation_replay_result(result)
    if replay is not None:
        return replay
    raise PaymentConfirmationError(
        PaymentConfirmationReason.DATABASE_CONFLICT,
        'The payment conflicts with an existing group transaction.',
    )


def confirm_payment(user, group_id, normalized_request):
    """Atomically confirm one payment and advance the existing rotation once."""

    _validate_confirmation_request(normalized_request)
    with transaction.atomic():
        context = _load_locked_payment_context(group_id)

        idempotency_result = check_payment_idempotency(
            context.group,
            user,
            normalized_request,
        )
        replay = _confirmation_replay_result(idempotency_result)
        if replay is not None:
            return replay

        current_membership = _validate_locked_new_payment(
            user,
            context,
            normalized_request,
        )
        rotation_version_after = normalized_request.expected_rotation_version + 1
        try:
            with transaction.atomic():
                payment = Payment.objects.create(
                    group=context.group,
                    payer_membership=current_membership,
                    amount=normalized_request.amount,
                    currency=normalized_request.currency,
                    notes=normalized_request.notes,
                    status=Payment.Status.CONFIRMED,
                    idempotency_key=normalized_request.idempotency_key,
                    rotation_version_before=normalized_request.expected_rotation_version,
                    rotation_version_after=rotation_version_after,
                )
        except IntegrityError:
            return _payment_from_integrity_conflict(
                context,
                user,
                normalized_request,
            )

        snapshots = _create_payment_snapshots(payment, context)
        try:
            advancement = advance_rotation(
                context.group.pk,
                normalized_request.expected_rotation_version,
                current_membership.pk,
            )
        except RotationAdvancementError as exc:
            raise PaymentConfirmationError(
                getattr(exc, 'reason', PaymentConfirmationReason.ADVANCEMENT_MISMATCH),
                'The payment could not advance the group rotation.',
            ) from exc

        if (
            advancement.rotation.version != rotation_version_after
            or advancement.previous_membership.pk != current_membership.pk
            or advancement.rotation.current_membership_id != advancement.next_membership.pk
        ):
            raise PaymentConfirmationError(
                PaymentConfirmationReason.ADVANCEMENT_MISMATCH,
                'The payment and rotation advancement results were inconsistent.',
            )

        return PaymentConfirmationResult(
            payment=payment,
            participant_snapshots=snapshots,
            replayed=False,
            rotation_version_before=normalized_request.expected_rotation_version,
            rotation_version_after=rotation_version_after,
        )
