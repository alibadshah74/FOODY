import uuid

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.accounts.models import User
from apps.friendships.models import Friendship

from .admin import GroupAdmin, GroupMembershipAdmin
from .models import Group, GroupMembership
from .services import get_eligible_group_participants


class GroupModelTests(TestCase):
    def setUp(self):
        self.creator = User.objects.create(
            email='group-creator@example.com',
            name='Group Creator',
        )
        self.other_user = User.objects.create(
            email='group-other@example.com',
            name='Group Other',
        )
        self.group = Group.objects.create(
            group_key='  TEAM-ALPHA  ',
            created_by=self.creator,
        )

    def test_group_uses_uuid_and_normalizes_canonical_key(self):
        self.assertIsInstance(self.group.id, uuid.UUID)
        self.assertEqual(self.group.group_key, 'team-alpha')
        self.assertEqual(self.group.status, Group.Status.ACTIVE)
        self.assertIsNotNone(self.group.created_at)
        self.assertIsNotNone(self.group.updated_at)
        self.assertIsNone(self.group.archived_at)

    def test_build_group_key_is_order_independent_and_deduplicated(self):
        first = Group.build_group_key([self.creator.id, self.other_user.id])
        second = Group.build_group_key([self.other_user.id, self.creator.id, self.creator.id])

        self.assertEqual(first, second)
        self.assertEqual(first.split(':'), sorted(first.split(':')))

    def test_group_key_is_unique_at_database_level(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Group.objects.create(
                    group_key='TEAM-ALPHA',
                    created_by=self.other_user,
                )

    def test_group_identity_cannot_be_changed_after_creation(self):
        self.group.group_key = 'team-beta'
        with self.assertRaises(ValidationError):
            self.group.save()

        self.group.refresh_from_db()
        self.group.created_by = self.other_user
        with self.assertRaises(ValidationError):
            self.group.save()

    def test_archive_lifecycle_sets_and_clears_archive_timestamp(self):
        self.group.status = Group.Status.ARCHIVED
        self.group.save()
        self.group.refresh_from_db()
        self.assertIsNotNone(self.group.archived_at)

        self.group.status = Group.Status.ACTIVE
        self.group.save()
        self.group.refresh_from_db()
        self.assertIsNone(self.group.archived_at)

    def test_database_constraints_reject_invalid_group_identity_state(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Group.objects.bulk_create([
                    Group(
                        group_key='',
                        created_by=self.creator,
                    ),
                ])

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Group.objects.bulk_create([
                    Group(
                        group_key='archived-without-time',
                        created_by=self.creator,
                        status=Group.Status.ARCHIVED,
                    ),
                ])

    def test_group_is_historical_and_cannot_be_deleted(self):
        with self.assertRaises(ValidationError):
            self.group.delete()

    def test_group_admin_disables_deletion(self):
        group_admin = GroupAdmin(Group, admin.site)
        self.assertFalse(group_admin.has_delete_permission(None, self.group))
        self.assertIn('group_key', group_admin.get_readonly_fields(None, self.group))
        self.assertIn('created_by', group_admin.get_readonly_fields(None, self.group))


class GroupMembershipModelTests(TestCase):
    def setUp(self):
        self.creator = User.objects.create(
            email='membership-creator@example.com',
            name='Membership Creator',
        )
        self.member = User.objects.create(
            email='membership-member@example.com',
            name='Membership Member',
        )
        self.other_member = User.objects.create(
            email='membership-other@example.com',
            name='Membership Other',
        )
        self.group = Group.objects.create(
            group_key='membership-group',
            created_by=self.creator,
        )

    def test_membership_defaults_to_active_and_tracks_join_time(self):
        membership = GroupMembership.objects.create(
            group=self.group,
            user=self.member,
        )

        self.assertEqual(membership.status, GroupMembership.Status.ACTIVE)
        self.assertIsNotNone(membership.joined_at)
        self.assertIsNone(membership.exited_at)

    def test_group_and_user_membership_combination_is_unique(self):
        GroupMembership.objects.create(group=self.group, user=self.member)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GroupMembership.objects.create(
                    group=self.group,
                    user=self.member,
                )

    def test_exited_membership_tracks_exit_time(self):
        membership = GroupMembership.objects.create(
            group=self.group,
            user=self.member,
            status=GroupMembership.Status.EXITED,
        )

        self.assertIsNotNone(membership.exited_at)

    def test_membership_identity_cannot_be_reassigned(self):
        membership = GroupMembership.objects.create(
            group=self.group,
            user=self.member,
        )
        other_group = Group.objects.create(
            group_key='membership-other-group',
            created_by=self.creator,
        )

        membership.group = other_group
        with self.assertRaises(ValidationError):
            membership.save()

        membership.refresh_from_db()
        membership.user = self.other_member
        with self.assertRaises(ValidationError):
            membership.save()

    def test_membership_delete_is_blocked_for_history(self):
        membership = GroupMembership.objects.create(
            group=self.group,
            user=self.member,
        )

        with self.assertRaises(ValidationError):
            membership.delete()

    def test_database_constraint_rejects_inconsistent_exit_state(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GroupMembership.objects.bulk_create([
                    GroupMembership(
                        group=self.group,
                        user=self.member,
                        status=GroupMembership.Status.EXITED,
                    ),
                ])

    def test_group_membership_admin_disables_deletion(self):
        membership_admin = GroupMembershipAdmin(GroupMembership, admin.site)
        self.assertFalse(membership_admin.has_delete_permission(None, None))
        self.assertIn('group', membership_admin.get_readonly_fields(None, object()))
        self.assertIn('user', membership_admin.get_readonly_fields(None, object()))


class GroupParticipantEligibilityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(
            email='eligibility-user@example.com',
            name='Eligibility User',
        )
        self.accepted_friend = User.objects.create(
            email='eligibility-accepted@example.com',
            name='Accepted Friend',
        )
        self.pending_friend = User.objects.create(
            email='eligibility-pending@example.com',
            name='Pending Friend',
        )
        self.rejected_friend = User.objects.create(
            email='eligibility-rejected@example.com',
            name='Rejected Friend',
        )
        self.inactive_friend = User.objects.create(
            email='eligibility-inactive@example.com',
            name='Inactive Friend',
            is_active=False,
        )
        Friendship.objects.create(
            sender=self.user,
            receiver=self.accepted_friend,
            status=Friendship.Status.ACCEPTED,
        )
        Friendship.objects.create(
            sender=self.pending_friend,
            receiver=self.user,
            status=Friendship.Status.PENDING,
        )
        Friendship.objects.create(
            sender=self.user,
            receiver=self.rejected_friend,
            status=Friendship.Status.REJECTED,
        )
        Friendship.objects.create(
            sender=self.inactive_friend,
            receiver=self.user,
            status=Friendship.Status.ACCEPTED,
        )

    def test_only_active_accepted_friends_are_eligible(self):
        participants = get_eligible_group_participants(self.user)

        self.assertEqual(list(participants), [self.accepted_friend])

    def test_eligibility_excludes_the_authenticated_user(self):
        self.assertNotIn(
            self.user,
            get_eligible_group_participants(self.user),
        )

    def test_eligibility_is_recomputed_after_friendship_removal(self):
        friendship = Friendship.objects.get(
            sender=self.user,
            receiver=self.accepted_friend,
        )
        friendship.delete()

        self.assertEqual(
            list(get_eligible_group_participants(self.user)),
            [],
        )
