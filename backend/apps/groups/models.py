import uuid

from django.apps import apps as django_apps
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class LifecycleRecordQuerySet(models.QuerySet):
    """Prevent unsupported bulk mutation of lifecycle history."""

    def update(self, **kwargs):
        raise ValidationError(
            'Lifecycle records must transition through their model save path.'
        )

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError(
            'Lifecycle records must transition through their model save path.'
        )

    def delete(self):
        raise ValidationError('Lifecycle records cannot be deleted.')


class LifecycleRecordManager(models.Manager.from_queryset(LifecycleRecordQuerySet)):
    """Manager preserving lifecycle queryset mutation protections."""


class Group(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        ARCHIVED = 'archived', 'Archived'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group_key = models.CharField(max_length=2048, unique=True)
    name = models.CharField(max_length=100, blank=True, null=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_foody_groups',
    )
    first_payer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='first_payer_foody_groups',
        blank=True,
        null=True,
    )
    status = models.CharField(
        max_length=8,
        choices=Status,
        default=Status.ACTIVE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    archived_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ('-created_at', '-id')
        constraints = [
            models.CheckConstraint(
                condition=Q(group_key__gt=''),
                name='groups_group_key_not_blank',
            ),
            models.CheckConstraint(
                condition=(
                    Q(status='active', archived_at__isnull=True)
                    | Q(status='archived', archived_at__isnull=False)
                ),
                name='groups_status_archived_at_consistent',
            ),
        ]
        indexes = [
            models.Index(
                fields=('created_by', 'status'),
                name='groups_creator_status',
            ),
            models.Index(
                fields=('status', 'created_at'),
                name='groups_status_created',
            ),
        ]

    @classmethod
    def build_group_key(cls, participant_ids):
        """Build a stable key from the unique UUIDs in a participant set."""

        normalized_ids = set()
        for participant_id in participant_ids:
            try:
                normalized_ids.add(str(uuid.UUID(str(participant_id))))
            except (AttributeError, TypeError, ValueError) as exc:
                raise ValueError('Group participant IDs must be valid UUIDs.') from exc

        if not normalized_ids:
            raise ValueError('A group must have at least one participant.')
        return ':'.join(sorted(normalized_ids))

    @classmethod
    def canonical_group_key(cls, participant_ids):
        """Explicit alias for callers constructing an immutable group identity."""

        return cls.build_group_key(participant_ids)

    @staticmethod
    def normalize_group_key(value):
        if not isinstance(value, str) or not value.strip():
            raise ValidationError({'group_key': 'Group key cannot be blank.'})
        return value.strip().lower()

    @staticmethod
    def normalize_group_name(value):
        """Normalize optional display metadata without changing group identity."""

        if value is None:
            return None
        if not isinstance(value, str):
            raise ValidationError({'name': 'Group name must be text.'})
        normalized = value.strip()
        return normalized or None

    def save(self, *args, **kwargs):
        normalized_group_key = self.normalize_group_key(self.group_key)
        normalized_name = self.normalize_group_name(self.name)
        if normalized_name is not None and len(normalized_name) > 100:
            raise ValidationError({'name': 'Group name must be 100 characters or fewer.'})
        if self.pk:
            try:
                existing = type(self).objects.only(
                    'group_key',
                    'created_by_id',
                    'first_payer_id',
                ).get(pk=self.pk)
            except type(self).DoesNotExist:
                existing = None
            if existing is not None and (
                existing.group_key != normalized_group_key
                or existing.created_by_id != self.created_by_id
            ):
                raise ValidationError(
                    'Group identity cannot be changed after creation.'
                )
            if existing is not None and existing.first_payer_id != self.first_payer_id:
                try:
                    rotation_model = django_apps.get_model('rotations', 'GroupRotation')
                except LookupError:
                    rotation_model = None
                if rotation_model is not None and rotation_model.objects.filter(
                    group_id=self.pk,
                ).exists():
                    raise ValidationError(
                        'The first payer cannot be changed after rotation initialization.'
                    )

        self.group_key = normalized_group_key
        self.name = normalized_name
        if self.status == self.Status.ARCHIVED and self.archived_at is None:
            self.archived_at = timezone.now()
        elif self.status == self.Status.ACTIVE:
            self.archived_at = None
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Groups are historical records and must be archived instead of deleted.')

    def __str__(self):
        return self.group_key


class GroupMembership(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        EXITED = 'exited', 'Exited'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group = models.ForeignKey(
        Group,
        on_delete=models.PROTECT,
        related_name='memberships',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='group_memberships',
    )
    status = models.CharField(
        max_length=6,
        choices=Status,
        default=Status.ACTIVE,
    )
    joined_at = models.DateTimeField(auto_now_add=True)
    exited_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ('joined_at', 'id')
        constraints = [
            models.UniqueConstraint(
                fields=('group', 'user'),
                name='groups_membership_group_user_unique',
            ),
            models.CheckConstraint(
                condition=(
                    Q(status='active', exited_at__isnull=True)
                    | Q(status='exited', exited_at__isnull=False)
                ),
                name='groups_membership_status_exited_at_consistent',
            ),
        ]
        indexes = [
            models.Index(
                fields=('group', 'status'),
                name='groups_membership_group_status',
            ),
            models.Index(
                fields=('user', 'status'),
                name='groups_membership_user_status',
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            try:
                existing = type(self).objects.only('group_id', 'user_id').get(pk=self.pk)
            except type(self).DoesNotExist:
                existing = None
            if existing is not None and (
                existing.group_id != self.group_id
                or existing.user_id != self.user_id
            ):
                raise ValidationError(
                    'Group membership identity cannot be reassigned.'
                )

        if self.status == self.Status.EXITED and self.exited_at is None:
            self.exited_at = timezone.now()
        elif self.status == self.Status.ACTIVE:
            self.exited_at = None
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError(
            'Group memberships are historical records and must be marked exited instead of deleted.'
        )

    def __str__(self):
        return f'{self.group} / {self.user}'


class GroupLifecycleRequest(models.Model):
    """Historical archive/restore request awaiting a later lifecycle service."""

    class Operation(models.TextChoices):
        ARCHIVE = 'archive', 'Archive'
        RESTORE = 'restore', 'Restore'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        REJECTED = 'rejected', 'Rejected'
        CANCELLED = 'cancelled', 'Cancelled'
        EXPIRED = 'expired', 'Expired'
        EXECUTED = 'executed', 'Executed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group = models.ForeignKey(
        Group,
        on_delete=models.PROTECT,
        related_name='lifecycle_requests',
    )
    requested_by_membership = models.ForeignKey(
        GroupMembership,
        on_delete=models.PROTECT,
        related_name='lifecycle_requests',
    )
    operation = models.CharField(max_length=7, choices=Operation.choices)
    status = models.CharField(
        max_length=9,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True, editable=False)
    expires_at = models.DateTimeField()
    resolved_at = models.DateTimeField(null=True, blank=True)
    executed_at = models.DateTimeField(null=True, blank=True)
    resolution_reason = models.CharField(max_length=100, null=True, blank=True)

    objects = LifecycleRecordManager()

    class Meta:
        ordering = ('-created_at', '-id')
        constraints = [
            models.CheckConstraint(
                condition=Q(operation__in=('archive', 'restore')),
                name='groups_lifecycle_req_operation_chk',
            ),
            models.CheckConstraint(
                condition=Q(status__in=(
                    'pending',
                    'rejected',
                    'cancelled',
                    'expired',
                    'executed',
                )),
                name='groups_lifecycle_req_status_chk',
            ),
            models.UniqueConstraint(
                fields=('group',),
                condition=Q(status='pending'),
                name='groups_lifecycle_pending_group_uniq',
            ),
            models.CheckConstraint(
                condition=Q(expires_at__gt=F('created_at')),
                name='groups_lifecycle_req_expiry_chk',
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status='pending')
                    | Q(resolved_at__isnull=True, executed_at__isnull=True)
                ),
                name='groups_lifecycle_pending_timestamps_chk',
            ),
            models.CheckConstraint(
                condition=(
                    Q(status='pending')
                    | Q(resolved_at__isnull=False)
                ),
                name='groups_lifecycle_terminal_resolved_chk',
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status__in=('executed',))
                    | Q(executed_at__isnull=False)
                ),
                name='groups_lifecycle_executed_at_chk',
            ),
            models.CheckConstraint(
                condition=(
                    Q(status__in=('executed',))
                    | Q(executed_at__isnull=True)
                ),
                name='groups_lifecycle_nonexecuted_at_chk',
            ),
            models.CheckConstraint(
                condition=(
                    Q(resolved_at__isnull=True)
                    | Q(resolved_at__gte=F('created_at'))
                ),
                name='groups_lifecycle_resolved_order_chk',
            ),
            models.CheckConstraint(
                condition=(
                    Q(executed_at__isnull=True)
                    | Q(executed_at__gte=F('created_at'))
                ),
                name='groups_lifecycle_executed_order_chk',
            ),
            models.CheckConstraint(
                condition=(
                    Q(executed_at__isnull=True)
                    | Q(resolved_at__isnull=True)
                    | Q(executed_at__gte=F('resolved_at'))
                ),
                name='groups_lifecycle_resolution_order_chk',
            ),
        ]
        indexes = [
            models.Index(
                fields=('group', '-created_at'),
                name='groups_lifecycle_req_group_idx',
            ),
            models.Index(
                fields=('expires_at',),
                condition=Q(status='pending'),
                name='grp_lc_req_expiry_idx',
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        membership = None
        if self.requested_by_membership_id:
            membership = (
                GroupMembership.objects
                .select_related('user')
                .filter(pk=self.requested_by_membership_id)
                .first()
            )
            if membership is not None and self.group_id != membership.group_id:
                errors['requested_by_membership'] = (
                    'The requesting membership must belong to the request group.'
                )
            if (
                self._state.adding
                and membership is not None
                and membership.status != GroupMembership.Status.ACTIVE
            ):
                errors['requested_by_membership'] = (
                    'A lifecycle request must be initiated by an active membership.'
                )

        if self.expires_at is not None and self.created_at is not None:
            if self.expires_at <= self.created_at:
                errors['expires_at'] = 'Expiration must be later than creation.'
        if self.resolved_at is not None and self.created_at is not None:
            if self.resolved_at < self.created_at:
                errors['resolved_at'] = 'Resolution cannot precede creation.'
        if self.executed_at is not None and self.created_at is not None:
            if self.executed_at < self.created_at:
                errors['executed_at'] = 'Execution cannot precede creation.'
        if (
            self.executed_at is not None
            and self.resolved_at is not None
            and self.executed_at < self.resolved_at
        ):
            errors['executed_at'] = 'Execution cannot precede resolution.'

        if self.status == self.Status.PENDING:
            if self.resolved_at is not None or self.executed_at is not None:
                errors['status'] = 'Pending requests cannot have terminal timestamps.'
        else:
            if self.resolved_at is None:
                errors['resolved_at'] = 'Terminal requests require a resolution timestamp.'
            if self.status == self.Status.EXECUTED and self.executed_at is None:
                errors['executed_at'] = 'Executed requests require an execution timestamp.'
            if self.status != self.Status.EXECUTED and self.executed_at is not None:
                errors['executed_at'] = 'Only executed requests may have an execution timestamp.'

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.pk:
            try:
                existing = type(self).objects.get(pk=self.pk)
            except type(self).DoesNotExist:
                existing = None
            if existing is not None:
                immutable_fields = (
                    'group_id',
                    'requested_by_membership_id',
                    'operation',
                    'created_at',
                    'expires_at',
                )
                for field in immutable_fields:
                    if getattr(self, field) != getattr(existing, field):
                        raise ValidationError(
                            f'Lifecycle request field {field} is immutable.'
                        )
                if existing.status != self.Status.PENDING:
                    mutable_terminal_fields = (
                        'status',
                        'resolved_at',
                        'executed_at',
                        'resolution_reason',
                    )
                    if any(
                        getattr(self, field) != getattr(existing, field)
                        for field in mutable_terminal_fields
                    ):
                        raise ValidationError(
                            'Terminal lifecycle requests cannot be rewritten.'
                        )

        self.full_clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Lifecycle requests cannot be deleted.')

    def __str__(self):
        return f'{self.group} {self.operation} request ({self.status})'


class GroupLifecycleApproval(models.Model):
    """Historical approval decision captured for one request membership."""

    class Decision(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.ForeignKey(
        GroupLifecycleRequest,
        on_delete=models.PROTECT,
        related_name='approvals',
    )
    membership = models.ForeignKey(
        GroupMembership,
        on_delete=models.PROTECT,
        related_name='lifecycle_approvals',
    )
    user_id_snapshot = models.UUIDField()
    display_name_snapshot = models.CharField(max_length=150)
    decision = models.CharField(
        max_length=8,
        choices=Decision.choices,
        default=Decision.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True, editable=False)
    decided_at = models.DateTimeField(null=True, blank=True)

    objects = LifecycleRecordManager()

    class Meta:
        ordering = ('created_at', 'id')
        constraints = [
            models.CheckConstraint(
                condition=Q(decision__in=('pending', 'approved', 'rejected')),
                name='groups_lifecycle_appr_decision_chk',
            ),
            models.UniqueConstraint(
                fields=('request', 'membership'),
                name='groups_lifecycle_appr_req_member_uniq',
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(decision='pending')
                    | Q(decided_at__isnull=True)
                ),
                name='groups_lifecycle_appr_pending_at_chk',
            ),
            models.CheckConstraint(
                condition=(
                    Q(decision='pending')
                    | Q(decided_at__isnull=False)
                ),
                name='groups_lifecycle_appr_decided_at_chk',
            ),
            models.CheckConstraint(
                condition=(
                    Q(decided_at__isnull=True)
                    | Q(decided_at__gte=F('created_at'))
                ),
                name='groups_lifecycle_appr_time_order_chk',
            ),
        ]
        indexes = [
            models.Index(
                fields=('request', 'decision'),
                name='grp_lc_appr_req_dec_idx',
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        request = None
        membership = None
        if self.request_id:
            request = (
                GroupLifecycleRequest.objects
                .filter(pk=self.request_id)
                .first()
            )
        if self.membership_id:
            membership = (
                GroupMembership.objects
                .select_related('user')
                .filter(pk=self.membership_id)
                .first()
            )
        if request is not None and membership is not None:
            if request.group_id != membership.group_id:
                errors['membership'] = (
                    'The approval membership must belong to the request group.'
                )
        if membership is not None and self.user_id_snapshot != membership.user_id:
            errors['user_id_snapshot'] = (
                'The user snapshot must match the approval membership.'
            )
        if self._state.adding and membership is not None:
            if membership.status != GroupMembership.Status.ACTIVE:
                errors['membership'] = (
                    'Approval rows must capture active memberships.'
                )
        if self.decided_at is not None and self.created_at is not None:
            if self.decided_at < self.created_at:
                errors['decided_at'] = 'A decision cannot precede approval creation.'

        if self.decision == self.Decision.PENDING:
            if self.decided_at is not None:
                errors['decision'] = 'Pending approvals cannot have a decision timestamp.'
        elif self.decided_at is None:
            errors['decided_at'] = 'Finalized approvals require a decision timestamp.'

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.pk:
            try:
                existing = type(self).objects.get(pk=self.pk)
            except type(self).DoesNotExist:
                existing = None
            if existing is not None:
                immutable_fields = (
                    'request_id',
                    'membership_id',
                    'user_id_snapshot',
                    'display_name_snapshot',
                    'created_at',
                )
                for field in immutable_fields:
                    if getattr(self, field) != getattr(existing, field):
                        raise ValidationError(
                            f'Lifecycle approval field {field} is immutable.'
                        )
                if existing.decision != self.Decision.PENDING:
                    if (
                        self.decision != existing.decision
                        or self.decided_at != existing.decided_at
                    ):
                        raise ValidationError(
                            'Finalized lifecycle approvals cannot be rewritten.'
                        )

        self.full_clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Lifecycle approvals cannot be deleted.')

    def __str__(self):
        return f'{self.request} / {self.membership} ({self.decision})'
