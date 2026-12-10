import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Group(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        ARCHIVED = 'archived', 'Archived'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group_key = models.CharField(max_length=2048, unique=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_foody_groups',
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

    def save(self, *args, **kwargs):
        normalized_group_key = self.normalize_group_key(self.group_key)
        if self.pk:
            try:
                existing = type(self).objects.only('group_key', 'created_by_id').get(pk=self.pk)
            except type(self).DoesNotExist:
                existing = None
            if existing is not None and (
                existing.group_key != normalized_group_key
                or existing.created_by_id != self.created_by_id
            ):
                raise ValidationError(
                    'Group identity cannot be changed after creation.'
                )

        self.group_key = normalized_group_key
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

    id = models.BigAutoField(primary_key=True)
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
