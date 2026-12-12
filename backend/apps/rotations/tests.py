import uuid
import json
import time
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Barrier
from unittest.mock import patch

from django.contrib import admin
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.groups.models import Group, GroupMembership
from apps.groups.services import generate_canonical_group_key, leave_group

from apps.groups.admin import GroupAdmin

from .admin import GroupRotationAdmin, RotationMemberAdmin
from .models import GroupRotation, RotationMember
from .services import (
    RotationAdvancementError,
    RotationAdvancementReason,
    RotationInitializationError,
    advance_rotation,
    get_next_membership,
    initialize_group_rotation,
)


class RotationModelTestCase(TestCase):
    def setUp(self):
        self.creator = User.objects.create(
            email='rotation-creator@example.com',
            name='Rotation Creator',
        )
        self.member = User.objects.create(
            email='rotation-member@example.com',
            name='Rotation Member',
        )
        self.other_member = User.objects.create(
            email='rotation-other@example.com',
            name='Rotation Other',
        )
        self.outsider = User.objects.create(
            email='rotation-outsider@example.com',
            name='Rotation Outsider',
        )
        self.group = self._create_group('rotation-group')
        self.memberships = self._add_memberships(
            self.group,
            (self.creator, self.member, self.other_member),
        )

    def _create_group(self, key):
        return Group.objects.create(group_key=key, created_by=self.creator)

    def _add_memberships(self, group, users):
        memberships = [
            GroupMembership(group=group, user=user)
            for user in users
        ]
        GroupMembership.objects.bulk_create(memberships)
        return {
            membership.user_id: membership
            for membership in GroupMembership.objects.filter(group=group)
        }

    def _create_rotation(self, current_membership=None):
        return GroupRotation.objects.create(
            group=self.group,
            current_membership=current_membership or self.memberships[self.creator.id],
        )


class GroupRotationModelTests(RotationModelTestCase):
    def test_valid_rotation_has_uuid_and_default_version(self):
        rotation = self._create_rotation()

        self.assertIsInstance(rotation.id, uuid.UUID)
        self.assertEqual(rotation.version, 1)
        self.assertIsNotNone(rotation.initialized_at)
        self.assertIsNotNone(rotation.updated_at)

    def test_current_payer_is_derived_from_current_membership(self):
        rotation = GroupRotation.objects.select_related(
            'current_membership__user',
        ).create(
            group=self.group,
            current_membership=self.memberships[self.member.id],
        )

        self.assertEqual(rotation.current_payer, self.member)
        self.assertEqual(rotation.current_payer_id, self.member.id)

    def test_only_one_rotation_can_belong_to_a_group(self):
        self._create_rotation()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._create_rotation()

    def test_database_rejects_zero_and_negative_versions(self):
        for version in (0, -1):
            with self.subTest(version=version):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        GroupRotation.objects.bulk_create([
                            GroupRotation(
                                group=self.group,
                                current_membership=self.memberships[self.creator.id],
                                version=version,
                            ),
                        ])

    def test_current_membership_must_belong_to_rotation_group(self):
        other_group = self._create_group('rotation-other-group')
        other_membership = self._add_memberships(
            other_group,
            (self.outsider,),
        )[self.outsider.id]

        with self.assertRaises(ValidationError):
            self._create_rotation(current_membership=other_membership)

    def test_rotation_group_is_immutable(self):
        rotation = self._create_rotation()
        other_group = self._create_group('rotation-reassignment-group')
        rotation.group = other_group

        with self.assertRaises(ValidationError):
            rotation.save()

    def test_initialized_timestamp_is_immutable(self):
        rotation = self._create_rotation()
        original_timestamp = rotation.initialized_at
        rotation.initialized_at = original_timestamp.replace(year=original_timestamp.year - 1)

        with self.assertRaises(ValidationError):
            rotation.save()

    def test_rotation_delete_is_blocked(self):
        rotation = self._create_rotation()

        with self.assertRaises(ValidationError):
            rotation.delete()

    def test_existing_group_without_rotation_and_nullable_first_payer_remain_valid(self):
        group = self._create_group('uninitialized-group')

        self.assertIsNone(group.first_payer_id)
        self.assertFalse(GroupRotation.objects.filter(group=group).exists())

    def test_initialized_rotation_protects_first_payer(self):
        group = self.group
        group.first_payer = self.creator
        group.save()
        self._create_rotation()

        group.first_payer = self.member
        with self.assertRaises(ValidationError):
            group.save()

        group.refresh_from_db()
        self.assertEqual(group.first_payer_id, self.creator.id)

    def test_archived_group_can_have_a_historical_rotation_snapshot(self):
        self.group.status = Group.Status.ARCHIVED
        self.group.save()

        rotation = self._create_rotation()

        self.group.refresh_from_db()
        self.assertEqual(self.group.status, Group.Status.ARCHIVED)
        self.assertEqual(rotation.group_id, self.group.id)


class RotationMemberModelTests(RotationModelTestCase):
    def setUp(self):
        super().setUp()
        self.rotation = self._create_rotation()

    def test_valid_member_has_uuid_and_position_zero_is_allowed(self):
        rotation_member = RotationMember.objects.create(
            rotation=self.rotation,
            membership=self.memberships[self.creator.id],
            position=0,
        )

        self.assertIsInstance(rotation_member.id, uuid.UUID)
        self.assertEqual(rotation_member.position, 0)
        self.assertIsNotNone(rotation_member.created_at)

    def test_negative_position_is_rejected_by_database_constraint(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RotationMember.objects.bulk_create([
                    RotationMember(
                        rotation=self.rotation,
                        membership=self.memberships[self.creator.id],
                        position=-1,
                    ),
                ])

    def test_membership_and_position_are_each_unique_within_rotation(self):
        RotationMember.objects.create(
            rotation=self.rotation,
            membership=self.memberships[self.creator.id],
            position=0,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RotationMember.objects.create(
                    rotation=self.rotation,
                    membership=self.memberships[self.creator.id],
                    position=1,
                )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RotationMember.objects.create(
                    rotation=self.rotation,
                    membership=self.memberships[self.member.id],
                    position=0,
                )

    def test_membership_must_belong_to_rotation_group(self):
        other_group = self._create_group('member-other-group')
        other_membership = self._add_memberships(
            other_group,
            (self.outsider,),
        )[self.outsider.id]

        with self.assertRaises(ValidationError):
            RotationMember.objects.create(
                rotation=self.rotation,
                membership=other_membership,
                position=0,
            )

    def test_members_are_returned_in_position_order(self):
        RotationMember.objects.create(
            rotation=self.rotation,
            membership=self.memberships[self.other_member.id],
            position=2,
        )
        RotationMember.objects.create(
            rotation=self.rotation,
            membership=self.memberships[self.creator.id],
            position=0,
        )
        RotationMember.objects.create(
            rotation=self.rotation,
            membership=self.memberships[self.member.id],
            position=1,
        )

        self.assertEqual(
            list(self.rotation.members.values_list('position', flat=True)),
            [0, 1, 2],
        )

    def test_rotation_membership_and_position_are_immutable(self):
        rotation_member = RotationMember.objects.create(
            rotation=self.rotation,
            membership=self.memberships[self.creator.id],
            position=0,
        )
        other_group = self._create_group('member-reassignment-group')
        other_membership = self._add_memberships(
            other_group,
            (self.outsider,),
        )[self.outsider.id]
        other_rotation = GroupRotation.objects.create(
            group=other_group,
            current_membership=other_membership,
        )

        rotation_member.rotation = other_rotation
        with self.assertRaises(ValidationError):
            rotation_member.save()

        rotation_member.membership = other_membership
        with self.assertRaises(ValidationError):
            rotation_member.save()

        rotation_member.refresh_from_db()
        rotation_member.position = 1
        with self.assertRaises(ValidationError):
            rotation_member.save()

    def test_rotation_member_delete_is_blocked(self):
        rotation_member = RotationMember.objects.create(
            rotation=self.rotation,
            membership=self.memberships[self.creator.id],
            position=0,
        )

        with self.assertRaises(ValidationError):
            rotation_member.delete()

    def test_exited_membership_remains_in_historical_rotation(self):
        rotation_member = RotationMember.objects.create(
            rotation=self.rotation,
            membership=self.memberships[self.creator.id],
            position=0,
        )
        membership = self.memberships[self.creator.id]
        membership.status = GroupMembership.Status.EXITED
        membership.save()

        rotation_member.refresh_from_db()
        self.assertEqual(rotation_member.membership_id, membership.id)
        self.assertEqual(
            rotation_member.membership.status,
            GroupMembership.Status.EXITED,
        )
        self.assertEqual(self.rotation.current_payer_id, self.creator.id)


class RotationAdminTests(RotationModelTestCase):
    def test_rotation_admin_is_read_only(self):
        rotation_admin = GroupRotationAdmin(GroupRotation, admin.site)

        self.assertFalse(rotation_admin.has_add_permission(None))
        self.assertTrue(rotation_admin.has_change_permission(None))
        self.assertFalse(rotation_admin.has_delete_permission(None))
        self.assertIn('current_membership', rotation_admin.readonly_fields)
        self.assertIn('version', rotation_admin.readonly_fields)

    def test_group_admin_locks_first_payer_after_rotation_initialization(self):
        self.group.first_payer = self.creator
        self.group.save()
        self._create_rotation()

        group_admin = GroupAdmin(Group, admin.site)

        self.assertIn('first_payer', group_admin.get_readonly_fields(None, self.group))

    def test_rotation_member_admin_is_read_only(self):
        member_admin = RotationMemberAdmin(RotationMember, admin.site)

        self.assertFalse(member_admin.has_add_permission(None))
        self.assertTrue(member_admin.has_change_permission(None))
        self.assertFalse(member_admin.has_delete_permission(None))
        self.assertIn('position', member_admin.readonly_fields)


class RotationInitializationTests(TestCase):
    def setUp(self):
        self.users = [
            User.objects.create(
                email=f'initialization-{index}@example.com',
                name=f'Initialization User {index}',
            )
            for index in range(1, 6)
        ]

    def _create_group(self, size=2, first_payer_index=0, status=Group.Status.ACTIVE):
        participants = self.users[:size]
        group = Group.objects.create(
            group_key=generate_canonical_group_key(
                [participant.id for participant in participants]
            ),
            created_by=participants[0],
            first_payer=participants[first_payer_index],
            status=status,
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=group, user=participant)
            for participant in participants
        ])
        return group, participants

    def test_initializes_two_three_four_and_larger_rotations(self):
        for size in (2, 3, 4, 5):
            with self.subTest(size=size):
                group, participants = self._create_group(
                    size=size,
                    first_payer_index=size - 1,
                )
                result = initialize_group_rotation(group)

                self.assertTrue(result.created)
                self.assertEqual(result.rotation.version, 1)
                members = list(
                    RotationMember.objects.select_related('membership')
                    .filter(rotation=result.rotation)
                    .order_by('position')
                )
                expected = [
                    participants[-1],
                    *sorted(participants[:-1], key=lambda user: str(user.id)),
                ]
                self.assertEqual(
                    [member.membership.user_id for member in members],
                    [user.id for user in expected],
                )
                self.assertEqual(members[0].membership.user_id, group.first_payer_id)
                self.assertEqual(result.rotation.current_membership_id, members[0].membership_id)

    def test_initialization_is_idempotent_and_does_not_rebuild_members(self):
        group, _ = self._create_group(size=3, first_payer_index=1)
        first = initialize_group_rotation(group)
        member_ids = list(
            RotationMember.objects.filter(rotation=first.rotation)
            .order_by('position')
            .values_list('id', 'membership_id', 'position')
        )
        version = first.rotation.version

        second = initialize_group_rotation(group)

        self.assertFalse(second.created)
        self.assertEqual(second.rotation.id, first.rotation.id)
        self.assertEqual(second.rotation.version, version)
        self.assertEqual(
            list(
                RotationMember.objects.filter(rotation=second.rotation)
                .order_by('position')
                .values_list('id', 'membership_id', 'position')
            ),
            member_ids,
        )

    def test_missing_or_invalid_first_payer_is_reported(self):
        group, _ = self._create_group(size=2)
        group.first_payer = None
        group.save()

        with self.assertRaises(RotationInitializationError) as missing:
            initialize_group_rotation(group)
        self.assertEqual(missing.exception.reason, 'missing_first_payer')
        self.assertFalse(GroupRotation.objects.exists())

        group.first_payer = self.users[2]
        group.save()
        with self.assertRaises(RotationInitializationError) as invalid:
            initialize_group_rotation(group)
        self.assertEqual(invalid.exception.reason, 'invalid_first_payer')
        self.assertFalse(GroupRotation.objects.exists())

    def test_exited_membership_and_bad_identity_are_not_initialized(self):
        group, participants = self._create_group(size=2)
        membership = GroupMembership.objects.get(
            group=group,
            user=participants[1],
        )
        membership.status = GroupMembership.Status.EXITED
        membership.save()

        with self.assertRaises(RotationInitializationError) as exited:
            initialize_group_rotation(group)
        self.assertEqual(exited.exception.reason, 'exited_membership')
        self.assertFalse(GroupRotation.objects.exists())

        membership.status = GroupMembership.Status.ACTIVE
        membership.save()
        Group.objects.filter(pk=group.pk).update(group_key='not-the-canonical-key')
        group.refresh_from_db()
        with self.assertRaises(RotationInitializationError) as identity:
            initialize_group_rotation(group)
        self.assertEqual(identity.exception.reason, 'group_key_mismatch')
        self.assertFalse(GroupRotation.objects.exists())

    def test_archived_group_gets_a_snapshot_without_becoming_active(self):
        group, _ = self._create_group(size=2, status=Group.Status.ARCHIVED)

        result = initialize_group_rotation(group)

        group.refresh_from_db()
        self.assertTrue(result.created)
        self.assertEqual(group.status, Group.Status.ARCHIVED)
        self.assertIsNotNone(group.archived_at)

    def test_initialization_rolls_back_rotation_when_member_write_fails(self):
        group, _ = self._create_group(size=2)

        with patch.object(
            RotationMember.objects,
            'bulk_create',
            side_effect=RuntimeError('member write failed'),
        ):
            with self.assertRaises(RuntimeError):
                initialize_group_rotation(group)

        self.assertFalse(GroupRotation.objects.exists())
        self.assertFalse(RotationMember.objects.exists())

    def test_dry_run_does_not_create_records(self):
        group, _ = self._create_group(size=2)

        result = initialize_group_rotation(group, dry_run=True)

        self.assertEqual(result.status, 'would_initialize')
        self.assertFalse(GroupRotation.objects.exists())
        self.assertFalse(RotationMember.objects.exists())


class RotationBackfillCommandTests(TestCase):
    def setUp(self):
        self.users = [
            User.objects.create(
                email=f'backfill-{index}@example.com',
                name=f'Backfill User {index}',
            )
            for index in range(1, 5)
        ]

    def _create_group(
        self,
        status=Group.Status.ACTIVE,
        first_payer=True,
        participant_offset=0,
    ):
        participants = self.users[participant_offset:participant_offset + 2]
        group = Group.objects.create(
            group_key=generate_canonical_group_key(
                [user.id for user in participants]
            ),
            created_by=self.users[0],
            first_payer=participants[0] if first_payer else None,
            status=status,
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=group, user=user)
            for user in participants
        ])
        return group

    def test_dry_run_reports_without_writing(self):
        self._create_group()
        output = StringIO()

        call_command('backfill_rotations', '--dry-run', stdout=output)

        self.assertFalse(GroupRotation.objects.exists())
        summary = json.loads(output.getvalue())
        self.assertEqual(summary['groups_inspected'], 1)
        self.assertEqual(summary['rotations_initialized'], 1)

    def test_backfill_is_repeatable_and_handles_archived_and_invalid_groups(self):
        active = self._create_group(participant_offset=0)
        archived = self._create_group(
            status=Group.Status.ARCHIVED,
            participant_offset=1,
        )
        invalid = self._create_group(first_payer=False, participant_offset=2)
        output = StringIO()

        call_command('backfill_rotations', '--batch-size', '1', stdout=output)
        summary = __import__('json').loads(output.getvalue())

        self.assertEqual(summary['groups_inspected'], 3)
        self.assertEqual(summary['rotations_initialized'], 2)
        self.assertEqual(summary['archived_snapshots_initialized'], 1)
        self.assertEqual(summary['groups_skipped'], 1)
        self.assertEqual(GroupRotation.objects.count(), 2)
        self.assertEqual(Group.objects.get(pk=invalid.pk).first_payer_id, None)
        self.assertEqual(Group.objects.get(pk=active.pk).status, Group.Status.ACTIVE)
        self.assertEqual(Group.objects.get(pk=archived.pk).status, Group.Status.ARCHIVED)

        output = StringIO()
        call_command('backfill_rotations', stdout=output)
        repeat_summary = json.loads(output.getvalue())
        self.assertEqual(repeat_summary['already_initialized_groups'], 2)
        self.assertEqual(GroupRotation.objects.count(), 2)


class ConcurrentRotationInitializationTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.users = [
            User.objects.create(
                email=f'concurrent-rotation-{index}@example.com',
                name=f'Concurrent Rotation User {index}',
            )
            for index in range(1, 3)
        ]
        self.group = Group.objects.create(
            group_key=generate_canonical_group_key([user.id for user in self.users]),
            created_by=self.users[0],
            first_payer=self.users[1],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=self.group, user=user)
            for user in self.users
        ])

    def test_concurrent_initialization_creates_one_rotation_and_member_set(self):
        barrier = Barrier(2)

        def initialize_from_worker():
            close_old_connections()
            try:
                worker_group = Group.objects.get(pk=self.group.pk)
                barrier.wait(timeout=10)
                result = initialize_group_rotation(worker_group)
                return result.created, result.rotation.id
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: initialize_from_worker(), range(2)))

        self.assertCountEqual([created for created, _ in results], [True, False])
        self.assertEqual(len({rotation_id for _, rotation_id in results}), 1)
        self.assertEqual(GroupRotation.objects.count(), 1)
        self.assertEqual(RotationMember.objects.count(), 2)


class RotationAdvancementTests(TestCase):
    def setUp(self):
        self.users = [
            User.objects.create(
                email=f'advance-{index}@example.com',
                name=f'Advance User {index}',
            )
            for index in range(1, 6)
        ]

    def _create_initialized_group(self, size=4, offset=0, participants=None):
        participants = participants or self.users[offset:offset + size]
        group = Group.objects.create(
            group_key=generate_canonical_group_key(
                [participant.id for participant in participants]
            ),
            created_by=participants[0],
            first_payer=participants[0],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=group, user=participant)
            for participant in participants
        ])
        result = initialize_group_rotation(group)
        return group, result.rotation

    def test_next_membership_wraps_for_two_person_group(self):
        group, rotation = self._create_initialized_group(size=2)
        initial_membership_id = rotation.current_membership_id

        first_next = get_next_membership(group)
        self.assertNotEqual(first_next.id, initial_membership_id)
        first_advance = advance_rotation(
            group.id,
            rotation.version,
            rotation.current_membership_id,
        )
        second_advance = advance_rotation(
            group.id,
            first_advance.rotation.version,
            first_advance.rotation.current_membership_id,
        )

        self.assertEqual(
            second_advance.rotation.current_membership_id,
            initial_membership_id,
        )
        self.assertEqual(second_advance.rotation.version, 3)

    def test_three_four_and_larger_groups_follow_persisted_order(self):
        for size in (3, 4, 5):
            with self.subTest(size=size):
                group, rotation = self._create_initialized_group(size=size)
                ordered_ids = list(
                    RotationMember.objects.filter(rotation=rotation)
                    .order_by('position')
                    .values_list('membership_id', flat=True)
                )
                observed_ids = []
                for _ in range(size):
                    current = GroupRotation.objects.get(pk=rotation.pk)
                    result = advance_rotation(
                        group.id,
                        current.version,
                        current.current_membership_id,
                    )
                    observed_ids.append(result.rotation.current_membership_id)

                self.assertEqual(observed_ids, ordered_ids[1:] + ordered_ids[:1])

    def test_multiple_cycles_visit_each_member_once_and_preserve_order(self):
        group, rotation = self._create_initialized_group(size=4)
        original_order = list(
            RotationMember.objects.filter(rotation=rotation)
            .order_by('position')
            .values_list('membership_id', flat=True)
        )
        observed = []

        for _ in range(len(original_order) * 3):
            current = GroupRotation.objects.get(pk=rotation.pk)
            result = advance_rotation(
                group.id,
                current.version,
                current.current_membership_id,
            )
            observed.append(result.rotation.current_membership_id)

        self.assertEqual(
            observed[:len(original_order)],
            original_order[1:] + original_order[:1],
        )
        self.assertEqual(
            observed[len(original_order):2 * len(original_order)],
            observed[:len(original_order)],
        )
        self.assertEqual(
            list(
                RotationMember.objects.filter(rotation=rotation)
                .order_by('position')
                .values_list('membership_id', flat=True)
            ),
            original_order,
        )

    def test_next_payer_calculation_is_read_only(self):
        group, rotation = self._create_initialized_group(size=3)
        before = (
            rotation.current_membership_id,
            rotation.version,
            rotation.updated_at,
            list(
                RotationMember.objects.filter(rotation=rotation)
                .order_by('position')
                .values_list('membership_id', 'position')
            ),
        )

        next_membership = get_next_membership(group)

        rotation.refresh_from_db()
        after = (
            rotation.current_membership_id,
            rotation.version,
            rotation.updated_at,
            list(
                RotationMember.objects.filter(rotation=rotation)
                .order_by('position')
                .values_list('membership_id', 'position')
            ),
        )
        self.assertIsNotNone(next_membership)
        self.assertEqual(before, after)

    def test_version_and_current_membership_change_once(self):
        group, rotation = self._create_initialized_group(size=3)
        original_updated_at = rotation.updated_at
        time.sleep(0.01)

        result = advance_rotation(
            group.id,
            expected_version=rotation.version,
            expected_current_membership_id=rotation.current_membership_id,
        )

        self.assertEqual(result.rotation.version, rotation.version + 1)
        self.assertNotEqual(
            result.rotation.current_membership_id,
            rotation.current_membership_id,
        )
        self.assertGreater(result.rotation.updated_at, original_updated_at)

    def test_stale_version_and_mismatched_membership_do_not_advance(self):
        group, rotation = self._create_initialized_group(size=3)
        first = advance_rotation(
            group.id,
            rotation.version,
            rotation.current_membership_id,
        )
        persisted = GroupRotation.objects.get(pk=rotation.pk)

        with self.assertRaises(RotationAdvancementError) as stale:
            advance_rotation(
                group.id,
                rotation.version,
                rotation.current_membership_id,
            )
        self.assertEqual(stale.exception.reason, RotationAdvancementReason.STALE_VERSION)

        other_membership = (
            GroupMembership.objects.filter(group=group)
            .exclude(pk=persisted.current_membership_id)
            .first()
        )
        with self.assertRaises(RotationAdvancementError) as mismatch:
            advance_rotation(
                group.id,
                persisted.version,
                other_membership.id,
            )
        self.assertEqual(
            mismatch.exception.reason,
            RotationAdvancementReason.CURRENT_MEMBERSHIP_MISMATCH,
        )
        persisted.refresh_from_db()
        self.assertEqual(persisted.version, first.rotation.version)
        self.assertEqual(
            persisted.current_membership_id,
            first.rotation.current_membership_id,
        )

    def test_missing_archived_exited_and_insufficient_groups_are_rejected(self):
        participants = self.users[:2]
        group = Group.objects.create(
            group_key=generate_canonical_group_key([user.id for user in participants]),
            created_by=participants[0],
            first_payer=participants[0],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=group, user=user)
            for user in participants
        ])

        with self.assertRaises(RotationAdvancementError) as missing:
            get_next_membership(group)
        self.assertEqual(missing.exception.reason, RotationAdvancementReason.ROTATION_UNINITIALIZED)

        group, rotation = self._create_initialized_group(size=2, offset=2)
        group.status = Group.Status.ARCHIVED
        group.save()
        with self.assertRaises(RotationAdvancementError) as archived:
            advance_rotation(group.id, rotation.version, rotation.current_membership_id)
        self.assertEqual(archived.exception.reason, RotationAdvancementReason.GROUP_UNAVAILABLE)

        group, rotation = self._create_initialized_group(
            participants=[self.users[0], self.users[2]],
        )
        membership = GroupMembership.objects.filter(group=group).exclude(
            pk=rotation.current_membership_id,
        ).first()
        membership.status = GroupMembership.Status.EXITED
        membership.save()
        with self.assertRaises(RotationAdvancementError) as exited:
            advance_rotation(group.id, rotation.version, rotation.current_membership_id)
        self.assertEqual(exited.exception.reason, RotationAdvancementReason.GROUP_UNAVAILABLE)

    def test_invalid_current_membership_and_positions_are_rejected(self):
        group, rotation = self._create_initialized_group(size=2, offset=0)
        other_group, _ = self._create_initialized_group(size=2, offset=2)
        other_membership = GroupMembership.objects.filter(group=other_group).first()
        GroupRotation.objects.filter(pk=rotation.pk).update(
            current_membership_id=other_membership.id,
        )

        with self.assertRaises(RotationAdvancementError) as invalid_current:
            get_next_membership(group)
        self.assertEqual(
            invalid_current.exception.reason,
            RotationAdvancementReason.ROTATION_INCONSISTENCY,
        )

        # Restore the valid current membership, then corrupt a position through
        # a direct database update to verify the service rejects bad persisted data.
        GroupRotation.objects.filter(pk=rotation.pk).update(
            current_membership_id=rotation.current_membership_id,
        )
        RotationMember.objects.filter(
            rotation=rotation,
            position=1,
        ).update(position=99)
        with self.assertRaises(RotationAdvancementError) as invalid_position:
            get_next_membership(group)
        self.assertEqual(
            invalid_position.exception.reason,
            RotationAdvancementReason.ROTATION_INCONSISTENCY,
        )

    def test_outer_transaction_rollback_restores_rotation_state(self):
        group, rotation = self._create_initialized_group(size=3)
        original_membership_id = rotation.current_membership_id
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                advance_rotation(
                    group.id,
                    rotation.version,
                    rotation.current_membership_id,
                )
                raise RuntimeError('payment transaction failed')

        rotation.refresh_from_db()
        self.assertEqual(rotation.version, 1)
        self.assertEqual(
            rotation.current_membership_id,
            original_membership_id,
        )

    def test_failed_advancement_preserves_version_payer_and_timestamp(self):
        group, rotation = self._create_initialized_group(size=3)
        original = GroupRotation.objects.get(pk=rotation.pk)

        with patch.object(
            GroupRotation,
            'save',
            side_effect=RuntimeError('rotation write failed'),
        ):
            with self.assertRaises(RuntimeError):
                advance_rotation(
                    group.id,
                    original.version,
                    original.current_membership_id,
                )

        persisted = GroupRotation.objects.get(pk=rotation.pk)
        self.assertEqual(persisted.version, original.version)
        self.assertEqual(
            persisted.current_membership_id,
            original.current_membership_id,
        )
        self.assertEqual(persisted.updated_at, original.updated_at)


class ConcurrentRotationAdvancementTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.users = [
            User.objects.create(
                email=f'concurrent-advance-{index}@example.com',
                name=f'Concurrent Advance User {index}',
            )
            for index in range(1, 5)
        ]
        self.group, rotation = self._create_group(self.users[:2])
        self.rotation = rotation

    def _create_group(self, participants):
        group = Group.objects.create(
            group_key=generate_canonical_group_key([user.id for user in participants]),
            created_by=participants[0],
            first_payer=participants[0],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=group, user=user)
            for user in participants
        ])
        return group, initialize_group_rotation(group).rotation

    def test_same_expected_version_allows_exactly_one_advancement(self):
        barrier = Barrier(2)
        expected_version = self.rotation.version
        expected_membership_id = self.rotation.current_membership_id

        def advance_from_worker():
            close_old_connections()
            try:
                worker_group = Group.objects.get(pk=self.group.pk)
                barrier.wait(timeout=10)
                result = advance_rotation(
                    worker_group.id,
                    expected_version,
                    expected_membership_id,
                )
                return 'advanced', result.rotation.version
            except RotationAdvancementError as exc:
                return exc.reason, None
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: advance_from_worker(), range(2)))

        self.assertCountEqual(
            [status for status, _ in results],
            ['advanced', RotationAdvancementReason.STALE_VERSION],
        )
        final_rotation = GroupRotation.objects.get(pk=self.rotation.pk)
        self.assertEqual(final_rotation.version, 2)

    def test_independent_groups_advance_without_affecting_each_other(self):
        other_group, other_rotation = self._create_group(self.users[2:])
        barrier = Barrier(2)

        def advance(group, rotation):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                result = advance_rotation(
                    group.id,
                    rotation.version,
                    rotation.current_membership_id,
                )
                return result.rotation.version
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            versions = list(executor.map(
                lambda item: advance(*item),
                ((self.group, self.rotation), (other_group, other_rotation)),
            ))

        self.assertEqual(versions, [2, 2])
        self.assertEqual(GroupRotation.objects.get(pk=self.rotation.pk).version, 2)
        self.assertEqual(GroupRotation.objects.get(pk=other_rotation.pk).version, 2)

    def test_concurrent_exit_and_advancement_leave_a_consistent_blocked_group(self):
        barrier = Barrier(2)
        expected_version = self.rotation.version
        expected_membership_id = self.rotation.current_membership_id

        def advance_from_worker():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                result = advance_rotation(
                    self.group.id,
                    expected_version,
                    expected_membership_id,
                )
                return ('advance', 'advanced', result.rotation.version)
            except RotationAdvancementError as exc:
                return ('advance', exc.reason, None)
            finally:
                close_old_connections()

        def leave_from_worker():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                result = leave_group(self.users[0], self.group.id)
                return ('leave', result.status, None)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(
                lambda worker: worker(),
                (advance_from_worker, leave_from_worker),
            ))

        advance_result = next(result for result in results if result[0] == 'advance')
        leave_result = next(result for result in results if result[0] == 'leave')
        self.assertEqual(leave_result[1], 'exited')
        self.assertIn(
            advance_result[1],
            {'advanced', RotationAdvancementReason.GROUP_UNAVAILABLE},
        )
        self.assertEqual(
            GroupMembership.objects.get(
                group=self.group,
                user=self.users[0],
            ).status,
            GroupMembership.Status.EXITED,
        )
        with self.assertRaises(RotationAdvancementError) as blocked:
            get_next_membership(self.group)
        self.assertEqual(
            blocked.exception.reason,
            RotationAdvancementReason.GROUP_UNAVAILABLE,
        )


class RotationRetrievalApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.users = [
            User.objects.create(
                email=f'rotation-api-{index}@example.com',
                name=f'Rotation API User {index}',
            )
            for index in range(1, 4)
        ]
        self.group = Group.objects.create(
            group_key=generate_canonical_group_key([user.id for user in self.users]),
            created_by=self.users[0],
            first_payer=self.users[0],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=self.group, user=user)
            for user in self.users
        ])
        self.rotation = initialize_group_rotation(self.group).rotation

    def _authenticate(self, user=None):
        user = user or self.users[0]
        token = AccessToken.for_user(user)
        token['session_version'] = str(user.auth_session_version)
        self.client.cookies[settings.AUTH_COOKIE_NAME] = str(token)

    def test_active_member_retrieves_complete_operational_rotation(self):
        self._authenticate()

        response = self.client.get(f'/api/v1/groups/{self.group.id}/rotation/')

        self.assertEqual(response.status_code, 200)
        data = response.data['data']
        rotation = data['rotation']['data']
        self.assertEqual(data['group_id'], str(self.group.id))
        self.assertEqual(rotation['version'], 1)
        self.assertTrue(rotation['operational'])
        self.assertEqual(rotation['first_payer']['user_id'], str(self.users[0].id))
        self.assertEqual(
            rotation['historical_current_payer']['user_id'],
            str(self.users[0].id),
        )
        self.assertEqual(
            rotation['operational_current_payer']['user_id'],
            str(self.users[0].id),
        )
        self.assertEqual(len(rotation['members']), 3)
        self.assertEqual(
            [member['position'] for member in rotation['members']],
            [0, 1, 2],
        )
        self.assertEqual(
            rotation['next_payer']['membership_id'],
            str(get_next_membership(self.group).id),
        )
        self.assertNotIn('email', str(response.data))

    def test_get_does_not_require_csrf_or_modify_persisted_state(self):
        self._authenticate()
        before = (
            self.rotation.current_membership_id,
            self.rotation.version,
            self.rotation.updated_at,
            list(
                RotationMember.objects.filter(rotation=self.rotation)
                .order_by('position')
                .values_list('membership_id', 'position')
            ),
        )

        first = self.client.get(f'/api/v1/groups/{self.group.id}/rotation/')
        second = self.client.get(f'/api/v1/groups/{self.group.id}/rotation/')

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.rotation.refresh_from_db()
        after = (
            self.rotation.current_membership_id,
            self.rotation.version,
            self.rotation.updated_at,
            list(
                RotationMember.objects.filter(rotation=self.rotation)
                .order_by('position')
                .values_list('membership_id', 'position')
            ),
        )
        self.assertEqual(before, after)

    def test_retrieval_uses_bounded_queries_without_member_n_plus_one(self):
        self._authenticate()

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(f'/api/v1/groups/{self.group.id}/rotation/')

        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 8)

    def test_archived_group_returns_historical_but_blocked_rotation(self):
        self.group.status = Group.Status.ARCHIVED
        self.group.save()
        self._authenticate()

        response = self.client.get(f'/api/v1/groups/{self.group.id}/rotation/')

        self.assertEqual(response.status_code, 200)
        rotation = response.data['data']['rotation']['data']
        self.assertFalse(rotation['operational'])
        self.assertEqual(rotation['operational_blocked_reason'], 'archived_group')
        self.assertIsNotNone(rotation['historical_current_payer'])
        self.assertIsNone(rotation['operational_current_payer'])
        self.assertIsNone(rotation['next_payer'])

    def test_exit_blocks_operation_but_preserves_historical_current_payer(self):
        current_membership = GroupMembership.objects.get(
            pk=self.rotation.current_membership_id,
        )
        exiting_membership = GroupMembership.objects.exclude(
            pk=current_membership.pk,
        ).first()
        exiting_membership.status = GroupMembership.Status.EXITED
        exiting_membership.save()
        self._authenticate(current_membership.user)

        response = self.client.get(f'/api/v1/groups/{self.group.id}/rotation/')

        self.assertEqual(response.status_code, 200)
        rotation = response.data['data']['rotation']['data']
        self.assertFalse(rotation['operational'])
        self.assertEqual(
            rotation['operational_blocked_reason'],
            'permanently_exited_membership',
        )
        self.assertEqual(
            rotation['historical_current_payer']['user_id'],
            str(current_membership.user_id),
        )
        self.assertIsNone(rotation['operational_current_payer'])
        self.assertIsNone(rotation['next_payer'])

    def test_uninitialized_group_is_read_without_creating_rotation(self):
        group = Group.objects.create(
            group_key=generate_canonical_group_key([user.id for user in self.users[:2]]),
            created_by=self.users[0],
            first_payer=self.users[0],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=group, user=user)
            for user in self.users[:2]
        ])
        self._authenticate(self.users[0])

        response = self.client.get(f'/api/v1/groups/{group.id}/rotation/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['rotation']['status'], 'uninitialized')
        self.assertEqual(
            response.data['data']['first_payer']['user_id'],
            str(self.users[0].id),
        )
        self.assertFalse(GroupRotation.objects.filter(group=group).exists())

    def test_unauthorized_nonmember_and_exited_member_access_are_rejected(self):
        self.assertEqual(
            self.client.get(f'/api/v1/groups/{self.group.id}/rotation/').status_code,
            401,
        )

        outsider = User.objects.create(
            email='rotation-api-outsider@example.com',
            name='Rotation API Outsider',
        )
        self._authenticate(outsider)
        self.assertEqual(
            self.client.get(f'/api/v1/groups/{self.group.id}/rotation/').status_code,
            404,
        )

        exited = GroupMembership.objects.filter(group=self.group).first()
        exited.status = GroupMembership.Status.EXITED
        exited.save()
        self._authenticate(exited.user)
        self.assertEqual(
            self.client.get(f'/api/v1/groups/{self.group.id}/rotation/').status_code,
            404,
        )

    def test_mutation_methods_are_not_exposed(self):
        self._authenticate()
        path = f'/api/v1/groups/{self.group.id}/rotation/'
        csrf_token = self.client.get('/api/v1/accounts/csrf/').data['data']['csrf_token']
        headers = {'HTTP_X_CSRFTOKEN': csrf_token}

        self.assertEqual(self.client.post(path, **headers).status_code, 405)
        self.assertEqual(self.client.put(path, **headers).status_code, 405)
        self.assertEqual(self.client.patch(path, **headers).status_code, 405)
        self.assertEqual(self.client.delete(path, **headers).status_code, 405)

    def test_corrupt_rotation_returns_conflict_without_internal_details(self):
        RotationMember.objects.filter(rotation=self.rotation, position=2).update(position=99)
        self._authenticate()

        response = self.client.get(f'/api/v1/groups/{self.group.id}/rotation/')

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['error']['details']['reason'], 'rotation_integrity_failure')
        self.assertNotIn('IntegrityError', str(response.data))

    def test_invalid_group_identifier_is_not_resolved(self):
        self._authenticate()

        response = self.client.get('/api/v1/groups/not-a-uuid/rotation/')

        self.assertEqual(response.status_code, 404)

    def test_unsafe_cookie_authenticated_requests_still_require_csrf(self):
        self._authenticate()

        response = self.client.post(
            f'/api/v1/groups/{self.group.id}/rotation/',
            format='json',
        )

        self.assertEqual(response.status_code, 403)

    def test_no_public_rotation_mutation_route_exists(self):
        self._authenticate()

        response = self.client.post(
            '/api/v1/rotations/advance/',
            format='json',
        )

        self.assertEqual(response.status_code, 404)
