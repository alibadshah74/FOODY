"""Immutable payment records and historical participant snapshots."""

import re
import uuid
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q

from apps.groups.models import Group, GroupMembership


MIN_PAYMENT_AMOUNT = Decimal('0.01')
MAX_PAYMENT_AMOUNT = Decimal('10000.00')
IDEMPOTENCY_KEY_PATTERN = re.compile(r'[A-Za-z0-9._~-]+')
DECIMAL_AMOUNT_PATTERN = re.compile(
    r'^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$'
)


class HistoricalQuerySet(models.QuerySet):
    """Prevent ordinary ORM bulk mutation of historical transaction rows."""

    def update(self, **kwargs):
        raise ValidationError('Historical transaction records cannot be updated.')

    def delete(self):
        raise ValidationError('Historical transaction records cannot be deleted.')

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError('Historical transaction records cannot be bulk updated.')


idempotency_key_validator = RegexValidator(
    regex=r'^[A-Za-z0-9._~-]+$',
    message=(
        'Idempotency keys may contain only ASCII letters, digits, dots, '
        'underscores, hyphens and tildes.'
    ),
)


def normalize_payment_notes(value):
    """Use one representation for omitted, blank and whitespace-only notes."""

    if value is None:
        return None
    normalized = str(value).strip()
    return normalized or None


# Kept as a private compatibility alias for the model's internal call sites.
_normalize_notes = normalize_payment_notes


def normalize_payment_amount(value):
    """Validate and canonicalize an INR amount without floating-point math."""

    if isinstance(value, bool) or isinstance(value, float):
        raise ValidationError('Amount must be supplied as a decimal value.')

    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, int):
        amount = Decimal(value)
    elif isinstance(value, str):
        raw_value = value.strip()
        if not raw_value or DECIMAL_AMOUNT_PATTERN.fullmatch(raw_value) is None:
            raise ValidationError('Amount must be a valid decimal value.')
        try:
            amount = Decimal(raw_value)
        except InvalidOperation as exc:
            raise ValidationError('Amount must be a valid decimal value.') from exc
    else:
        raise ValidationError('Amount must be supplied as a decimal value.')

    if not amount.is_finite():
        raise ValidationError('Amount must be finite.')
    if amount < MIN_PAYMENT_AMOUNT or amount > MAX_PAYMENT_AMOUNT:
        raise ValidationError('Amount must be between 0.01 and 10000.00 INR.')
    if amount.as_tuple().exponent < -2:
        raise ValidationError('Amount may have at most two decimal places.')

    try:
        return amount.quantize(Decimal('0.01'))
    except InvalidOperation as exc:
        raise ValidationError('Amount has unsupported decimal precision.') from exc


class Payment(models.Model):
    """A confirmed, immutable payment associated with one rotation turn."""

    class Status(models.TextChoices):
        CONFIRMED = 'confirmed', 'Confirmed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group = models.ForeignKey(
        Group,
        on_delete=models.PROTECT,
        related_name='payments',
    )
    payer_membership = models.ForeignKey(
        GroupMembership,
        on_delete=models.PROTECT,
        related_name='payer_payments',
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )
    currency = models.CharField(
        max_length=3,
        default='INR',
    )
    notes = models.TextField(
        max_length=500,
        blank=True,
        null=True,
    )
    status = models.CharField(
        max_length=9,
        choices=Status.choices,
        default=Status.CONFIRMED,
    )
    idempotency_key = models.CharField(
        max_length=128,
        validators=[idempotency_key_validator],
    )
    rotation_version_before = models.PositiveIntegerField()
    rotation_version_after = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True, editable=False)

    objects = HistoricalQuerySet.as_manager()

    class Meta:
        ordering = ('-created_at', '-id')
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(amount__gte=MIN_PAYMENT_AMOUNT)
                    & Q(amount__lte=MAX_PAYMENT_AMOUNT)
                ),
                name='tx_payment_amount_range_chk',
            ),
            models.CheckConstraint(
                condition=Q(currency='INR'),
                name='tx_payment_currency_inr_chk',
            ),
            models.CheckConstraint(
                condition=Q(status='confirmed'),
                name='tx_payment_status_confirmed_chk',
            ),
            models.CheckConstraint(
                condition=Q(rotation_version_before__gte=1),
                name='tx_payment_version_before_chk',
            ),
            models.CheckConstraint(
                condition=Q(rotation_version_after__gte=2),
                name='tx_payment_version_after_chk',
            ),
            models.CheckConstraint(
                condition=Q(rotation_version_after=F('rotation_version_before') + 1),
                name='tx_payment_version_step_chk',
            ),
            models.CheckConstraint(
                condition=Q(idempotency_key__gt=''),
                name='tx_payment_idem_nonempty_chk',
            ),
            models.UniqueConstraint(
                fields=('group', 'idempotency_key'),
                name='tx_payment_group_idem_uniq',
            ),
            models.UniqueConstraint(
                fields=('group', 'rotation_version_before'),
                name='tx_payment_group_version_uniq',
            ),
        ]
        indexes = [
            models.Index(
                fields=('group', '-created_at', '-id'),
                name='tx_payment_group_created_idx',
            ),
            models.Index(
                fields=('group', 'payer_membership', '-created_at'),
                name='tx_payment_payer_created_idx',
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}

        self.notes = normalize_payment_notes(self.notes)
        if self.notes is not None and len(self.notes) > 500:
            errors['notes'] = 'Notes must be 500 characters or fewer.'

        if self.amount is not None:
            try:
                self.amount = normalize_payment_amount(self.amount)
            except ValidationError as exc:
                errors['amount'] = exc.messages

        if self.currency != 'INR':
            errors['currency'] = 'Only INR payments are supported.'

        if self.status != self.Status.CONFIRMED:
            errors['status'] = 'Only confirmed payments are supported.'

        if not isinstance(self.idempotency_key, str) or not (
            1 <= len(self.idempotency_key) <= 128
        ) or IDEMPOTENCY_KEY_PATTERN.fullmatch(self.idempotency_key) is None:
            errors['idempotency_key'] = (
                'Idempotency key must be 1-128 ASCII characters matching '
                '[A-Za-z0-9._~-]+.'
            )

        if self.rotation_version_before is not None:
            if isinstance(self.rotation_version_before, bool) or self.rotation_version_before < 1:
                errors['rotation_version_before'] = 'The prior rotation version must be at least 1.'
        if self.rotation_version_after is not None:
            if isinstance(self.rotation_version_after, bool) or self.rotation_version_after < 2:
                errors['rotation_version_after'] = 'The resulting rotation version must be at least 2.'
        if (
            self.rotation_version_before is not None
            and self.rotation_version_after is not None
            and self.rotation_version_after != self.rotation_version_before + 1
        ):
            errors['rotation_version_after'] = (
                'The resulting rotation version must be exactly one greater '
                'than the prior version.'
            )

        if self.group_id and self.payer_membership_id:
            membership_group_id = (
                GroupMembership.objects
                .filter(pk=self.payer_membership_id)
                .values_list('group_id', flat=True)
                .first()
            )
            if membership_group_id is not None and membership_group_id != self.group_id:
                errors['payer_membership'] = (
                    'The payer membership must belong to the payment group.'
                )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.notes = normalize_payment_notes(self.notes)
        if self.pk:
            try:
                existing = type(self).objects.only(
                    'group_id',
                    'payer_membership_id',
                    'amount',
                    'currency',
                    'notes',
                    'status',
                    'idempotency_key',
                    'rotation_version_before',
                    'rotation_version_after',
                    'created_at',
                ).get(pk=self.pk)
            except type(self).DoesNotExist:
                existing = None
            if existing is not None:
                immutable_fields = (
                    'group_id',
                    'payer_membership_id',
                    'amount',
                    'currency',
                    'notes',
                    'status',
                    'idempotency_key',
                    'rotation_version_before',
                    'rotation_version_after',
                    'created_at',
                )
                for field in immutable_fields:
                    if getattr(self, field) != getattr(existing, field):
                        raise ValidationError(
                            f'Confirmed payment field {field} is immutable.'
                        )

        self.full_clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Confirmed payments cannot be deleted.')

    def __str__(self):
        return f'{self.amount} {self.currency} payment for {self.group}'


class PaymentParticipantSnapshot(models.Model):
    """Immutable participant identity and position at payment confirmation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.ForeignKey(
        Payment,
        on_delete=models.PROTECT,
        related_name='participant_snapshots',
    )
    membership = models.ForeignKey(
        GroupMembership,
        on_delete=models.PROTECT,
        related_name='payment_participant_snapshots',
    )
    user_id_snapshot = models.UUIDField(editable=False)
    display_name_snapshot = models.CharField(max_length=150, editable=False)
    rotation_position = models.PositiveIntegerField()

    objects = HistoricalQuerySet.as_manager()

    class Meta:
        ordering = ('rotation_position', 'id')
        constraints = [
            models.UniqueConstraint(
                fields=('payment', 'membership'),
                name='tx_snapshot_payment_member_uniq',
            ),
            models.UniqueConstraint(
                fields=('payment', 'rotation_position'),
                name='tx_snapshot_payment_position_uniq',
            ),
            models.CheckConstraint(
                condition=Q(rotation_position__gte=0),
                name='tx_snapshot_position_nonnegative_chk',
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        payment_group_id = None
        membership_data = None

        if self.payment_id:
            payment_group_id = (
                Payment.objects
                .filter(pk=self.payment_id)
                .values_list('group_id', flat=True)
                .first()
            )
        if self.membership_id:
            membership_data = (
                GroupMembership.objects
                .filter(pk=self.membership_id)
                .values('group_id', 'user_id')
                .first()
            )

        if (
            payment_group_id is not None
            and membership_data is not None
            and payment_group_id != membership_data['group_id']
        ):
            errors['membership'] = (
                'The snapshot membership must belong to the payment group.'
            )
        if (
            membership_data is not None
            and self.user_id_snapshot != membership_data['user_id']
        ):
            errors['user_id_snapshot'] = (
                'The snapshot user ID must match the membership user.'
            )
        if (
            self.display_name_snapshot is not None
            and len(self.display_name_snapshot) > 150
        ):
            errors['display_name_snapshot'] = (
                'The snapshot display name must be 150 characters or fewer.'
            )
        if self.display_name_snapshot is not None and not self.display_name_snapshot.strip():
            errors['display_name_snapshot'] = 'The snapshot display name cannot be blank.'

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.pk:
            try:
                existing = type(self).objects.only(
                    'payment_id',
                    'membership_id',
                    'user_id_snapshot',
                    'display_name_snapshot',
                    'rotation_position',
                ).get(pk=self.pk)
            except type(self).DoesNotExist:
                existing = None
            if existing is not None:
                immutable_fields = (
                    'payment_id',
                    'membership_id',
                    'user_id_snapshot',
                    'display_name_snapshot',
                    'rotation_position',
                )
                for field in immutable_fields:
                    if getattr(self, field) != getattr(existing, field):
                        raise ValidationError(
                            f'Participant snapshot field {field} is immutable.'
                        )

        self.full_clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Participant snapshots cannot be deleted.')

    def __str__(self):
        return f'{self.payment} participant position {self.rotation_position}'
