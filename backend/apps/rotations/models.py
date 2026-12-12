"""Normalized, historical payment rotation records.

Rotation initialization and advancement deliberately live in later phases.  The
models in this module provide the durable identity and position records those
services will use.
"""

import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.groups.models import Group, GroupMembership


class GroupRotation(models.Model):
    """The single durable circular rotation belonging to a group."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group = models.OneToOneField(
        Group,
        on_delete=models.PROTECT,
        related_name='rotation',
    )
    current_membership = models.ForeignKey(
        GroupMembership,
        on_delete=models.PROTECT,
        related_name='current_rotations',
    )
    version = models.PositiveIntegerField(default=1)
    initialized_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-initialized_at', '-id')
        constraints = [
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name='rotations_version_positive',
            ),
        ]

    @property
    def current_payer(self):
        """Return the user derived from the historical current membership."""

        return self.current_membership.user

    @property
    def current_payer_id(self):
        return self.current_membership.user_id

    def clean(self):
        super().clean()
        if self.current_membership_id and self.group_id:
            membership_group_id = GroupMembership.objects.filter(
                pk=self.current_membership_id,
            ).values_list('group_id', flat=True).first()
            if membership_group_id is not None and membership_group_id != self.group_id:
                raise ValidationError({
                    'current_membership': (
                        'The current membership must belong to the rotation group.'
                    ),
                })

    def save(self, *args, **kwargs):
        if self.pk:
            try:
                existing = type(self).objects.only(
                    'group_id',
                    'initialized_at',
                ).get(pk=self.pk)
            except type(self).DoesNotExist:
                existing = None
            if existing is not None:
                if existing.group_id != self.group_id:
                    raise ValidationError(
                        'A rotation cannot be reassigned to another group.'
                    )
                if existing.initialized_at != self.initialized_at:
                    raise ValidationError(
                        'A rotation initialization timestamp cannot be changed.'
                    )

        self.clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError(
            'Rotations are historical records and cannot be deleted.'
        )

    def __str__(self):
        return f'{self.group} rotation'


class RotationMember(models.Model):
    """A permanent position in a group's circular rotation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    rotation = models.ForeignKey(
        GroupRotation,
        on_delete=models.PROTECT,
        related_name='members',
    )
    membership = models.ForeignKey(
        GroupMembership,
        on_delete=models.PROTECT,
        related_name='rotation_members',
    )
    position = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('position', 'id')
        constraints = [
            models.UniqueConstraint(
                fields=('rotation', 'membership'),
                name='rotations_rotation_membership_unique',
            ),
            models.UniqueConstraint(
                fields=('rotation', 'position'),
                name='rotations_rotation_position_unique',
            ),
            models.CheckConstraint(
                condition=Q(position__gte=0),
                name='rotations_position_nonnegative',
            ),
        ]

    def clean(self):
        super().clean()
        if self.rotation_id and self.membership_id:
            rotation_group_id = GroupRotation.objects.filter(
                pk=self.rotation_id,
            ).values_list('group_id', flat=True).first()
            membership_group_id = GroupMembership.objects.filter(
                pk=self.membership_id,
            ).values_list('group_id', flat=True).first()
            if (
                rotation_group_id is not None
                and membership_group_id is not None
                and rotation_group_id != membership_group_id
            ):
                raise ValidationError({
                    'membership': (
                        'The rotation membership must belong to the rotation group.'
                    ),
                })

    def save(self, *args, **kwargs):
        if self.pk:
            try:
                existing = type(self).objects.only(
                    'rotation_id',
                    'membership_id',
                    'position',
                ).get(pk=self.pk)
            except type(self).DoesNotExist:
                existing = None
            if existing is not None:
                if existing.rotation_id != self.rotation_id:
                    raise ValidationError(
                        'A rotation member cannot be reassigned to another rotation.'
                    )
                if existing.membership_id != self.membership_id:
                    raise ValidationError(
                        'A rotation member cannot be reassigned to another membership.'
                    )
                if existing.position != self.position:
                    raise ValidationError(
                        'A historical rotation position cannot be changed.'
                    )

        self.clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError(
            'Rotation members are historical records and cannot be deleted.'
        )

    def __str__(self):
        return f'{self.rotation} position {self.position}'
