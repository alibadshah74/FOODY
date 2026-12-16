import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Barrier
from unittest import skip
from unittest.mock import Mock, patch

from django.conf import settings
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.friendships.models import Friendship
from apps.rotations.models import GroupRotation, RotationMember
from apps.rotations.services import (
    RotationAdvancementError,
    advance_rotation,
    initialize_group_rotation,
)
from apps.transactions.models import Payment, PaymentParticipantSnapshot
from apps.transactions.services import (
    PaymentConfirmationError,
    confirm_payment,
    normalize_payment_request,
)

from .admin import (
    GroupAdmin,
    GroupLifecycleApprovalAdmin,
    GroupLifecycleRequestAdmin,
    GroupMembershipAdmin,
)
from .models import (
    Group,
    GroupLifecycleApproval,
    GroupLifecycleRequest,
    GroupMembership,
)
from .services import (
    GroupLeaveStatus,
    GroupLookupStatus,
    LifecycleDecisionResult,
    LifecycleRequestError,
    LifecycleRequestReason,
    cancel_lifecycle_request,
    generate_canonical_group_key,
    get_eligible_group_participants,
    create_group_if_missing,
    create_lifecycle_request,
    expire_lifecycle_request,
    has_permanently_exited_memberships,
    identify_existing_group,
    is_group_available_for_new_payment_sessions,
    leave_group,
    reject_lifecycle_request,
    submit_lifecycle_approval,
    validate_and_normalize_participants,
)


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

    def test_group_stores_first_payer(self):
        self.group.first_payer = self.other_user
        self.group.save()
        self.group.refresh_from_db()
        self.assertEqual(self.group.first_payer_id, self.other_user.id)

    def test_optional_name_normalizes_and_preserves_identity(self):
        original_key = self.group.group_key
        self.group.name = '  Chai Circle  '
        self.group.save()
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, 'Chai Circle')
        self.assertEqual(self.group.group_key, original_key)

        self.group.name = 'x' * 101
        with self.assertRaises(ValidationError):
            self.group.save()

    def test_build_group_key_is_order_independent_and_deduplicated(self):
        first = Group.build_group_key([self.creator.id, self.other_user.id])
        second = Group.build_group_key([self.other_user.id, self.creator.id, self.creator.id])

        self.assertEqual(first, second)
        self.assertEqual(first.split(':'), sorted(first.split(':')))

    def test_canonical_service_matches_model_key_implementation(self):
        participant_ids = [self.other_user.id, self.creator.id]

        self.assertEqual(
            generate_canonical_group_key(participant_ids),
            Group.canonical_group_key(participant_ids),
        )

    def test_canonical_key_is_order_independent_for_multiple_group_sizes(self):
        participant_ids = [uuid.uuid4() for _ in range(8)]

        for size in (2, 3, 4, 8):
            with self.subTest(size=size):
                first_order = participant_ids[:size]
                second_order = list(reversed(first_order))
                self.assertEqual(
                    generate_canonical_group_key(first_order),
                    generate_canonical_group_key(second_order),
                )

    def test_canonical_key_normalizes_uuid_representations(self):
        participant_id = uuid.uuid4()
        alternate_representation = f'{{{str(participant_id).upper()}}}'

        self.assertEqual(
            generate_canonical_group_key([participant_id]),
            generate_canonical_group_key([alternate_representation]),
        )

    def test_canonical_key_is_deterministic_and_distinguishes_combinations(self):
        first_participants = [uuid.uuid4(), uuid.uuid4(), uuid.uuid4()]
        second_participants = [*first_participants[:2], uuid.uuid4()]

        first_key = generate_canonical_group_key(first_participants)
        for _ in range(5):
            self.assertEqual(
                first_key,
                generate_canonical_group_key(list(reversed(first_participants))),
            )

        self.assertNotEqual(
            first_key,
            generate_canonical_group_key(second_participants),
        )

    def test_generated_key_works_with_existing_immutable_unique_group_identity(self):
        participant_ids = [self.creator.id, self.other_user.id]
        key = generate_canonical_group_key(participant_ids)
        group = Group.objects.create(
            group_key=key,
            created_by=self.creator,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Group.objects.create(
                    group_key=generate_canonical_group_key(list(reversed(participant_ids))),
                    created_by=self.other_user,
                )

        group.group_key = generate_canonical_group_key([self.creator.id])
        with self.assertRaises(ValidationError):
            group.save()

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
        self.assertIsInstance(membership.id, uuid.UUID)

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
        self.second_accepted_friend = User.objects.create(
            email='eligibility-accepted-two@example.com',
            name='Second Accepted Friend',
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
            sender=self.second_accepted_friend,
            receiver=self.user,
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

        self.assertEqual(
            list(participants),
            [self.accepted_friend, self.second_accepted_friend],
        )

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
            [self.second_accepted_friend],
        )


class GroupParticipantNormalizationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(
            email='normalization-user@example.com',
            name='Normalization User',
        )
        self.friend = User.objects.create(
            email='normalization-friend@example.com',
            name='Normalization Friend',
        )
        self.second_friend = User.objects.create(
            email='normalization-second-friend@example.com',
            name='Normalization Second Friend',
        )
        self.pending = User.objects.create(
            email='normalization-pending@example.com',
            name='Normalization Pending',
        )
        self.rejected = User.objects.create(
            email='normalization-rejected@example.com',
            name='Normalization Rejected',
        )
        self.inactive = User.objects.create(
            email='normalization-inactive@example.com',
            name='Normalization Inactive',
            is_active=False,
        )

        for friend in (self.friend, self.second_friend):
            Friendship.objects.create(
                sender=self.user,
                receiver=friend,
                status=Friendship.Status.ACCEPTED,
            )
        Friendship.objects.create(
            sender=self.user,
            receiver=self.pending,
            status=Friendship.Status.PENDING,
        )
        Friendship.objects.create(
            sender=self.user,
            receiver=self.rejected,
            status=Friendship.Status.REJECTED,
        )
        Friendship.objects.create(
            sender=self.user,
            receiver=self.inactive,
            status=Friendship.Status.ACCEPTED,
        )

    def test_valid_two_person_selection_includes_authenticated_user(self):
        participants = validate_and_normalize_participants(
            self.user,
            [str(self.friend.id)],
        )

        self.assertEqual(
            [participant.id for participant in participants],
            [self.user.id, self.friend.id],
        )

    def test_authenticated_user_in_submitted_selection_is_not_duplicated(self):
        participants = validate_and_normalize_participants(
            self.user,
            [str(self.user.id), str(self.friend.id)],
        )

        self.assertEqual(
            [participant.id for participant in participants],
            [self.user.id, self.friend.id],
        )

    def test_valid_larger_selection_does_not_require_mutual_friendships(self):
        with self.assertNumQueries(2):
            participants = validate_and_normalize_participants(
                self.user,
                [str(self.second_friend.id), str(self.friend.id)],
            )

        self.assertEqual(
            {participant.id for participant in participants},
            {self.user.id, self.friend.id, self.second_friend.id},
        )

    def test_duplicate_participants_are_rejected(self):
        with self.assertRaises(ValidationError):
            validate_and_normalize_participants(
                self.user,
                [str(self.friend.id), self.friend.id],
            )

    def test_selection_must_have_at_least_two_unique_participants(self):
        for selection in ([], [str(self.user.id)]):
            with self.subTest(selection=selection):
                with self.assertRaises(ValidationError):
                    validate_and_normalize_participants(self.user, selection)

    def test_invalid_input_types_and_malformed_uuids_are_rejected(self):
        for selection in (None, (), 'not-a-list', [None], ['not-a-uuid']):
            with self.subTest(selection=selection):
                with self.assertRaises(ValidationError):
                    validate_and_normalize_participants(self.user, selection)

    def test_nonexistent_and_inactive_users_are_rejected(self):
        for participant_id in (uuid.uuid4(), self.inactive.id):
            with self.subTest(participant_id=participant_id):
                with self.assertRaises(ValidationError):
                    validate_and_normalize_participants(self.user, [participant_id])

    def test_pending_rejected_and_removed_friendships_are_rejected(self):
        accepted_friendship = Friendship.objects.get(
            sender=self.user,
            receiver=self.friend,
        )
        accepted_friendship.delete()

        for participant in (self.friend, self.pending, self.rejected):
            with self.subTest(participant=participant.email):
                with self.assertRaises(ValidationError):
                    validate_and_normalize_participants(self.user, [participant.id])


class ExistingGroupIdentificationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(
            email='lookup-user@example.com',
            name='Lookup User',
        )
        self.friend = User.objects.create(
            email='lookup-friend@example.com',
            name='Lookup Friend',
        )
        self.second_friend = User.objects.create(
            email='lookup-second-friend@example.com',
            name='Lookup Second Friend',
        )
        self.other_friend = User.objects.create(
            email='lookup-other-friend@example.com',
            name='Lookup Other Friend',
        )
        self.outsider = User.objects.create(
            email='lookup-outsider@example.com',
            name='Lookup Outsider',
        )

        for friend in (self.friend, self.second_friend, self.other_friend):
            Friendship.objects.create(
                sender=self.user,
                receiver=friend,
                status=Friendship.Status.ACCEPTED,
            )
        for participant in (self.user, self.friend, self.second_friend):
            Friendship.objects.create(
                sender=self.outsider,
                receiver=participant,
                status=Friendship.Status.ACCEPTED,
            )

        self.participant_ids = [
            self.user.id,
            self.friend.id,
            self.second_friend.id,
        ]
        self.group = Group.objects.create(
            group_key=generate_canonical_group_key(self.participant_ids),
            created_by=self.user,
            first_payer=self.friend,
        )
        for participant in (self.user, self.friend, self.second_friend):
            GroupMembership.objects.create(
                group=self.group,
                user=participant,
            )

    def test_identifies_existing_active_group_regardless_of_selection_order(self):
        with self.assertNumQueries(4):
            result = identify_existing_group(
                self.user,
                [self.second_friend.id, self.friend.id],
            )

        self.assertEqual(result.status, GroupLookupStatus.ACTIVE)
        self.assertTrue(result.found)
        self.assertTrue(result.accessible)
        self.assertEqual(result.group.id, self.group.id)
        self.assertEqual(set(result.participant_ids), set(self.participant_ids))

    def test_different_participant_combination_is_not_found(self):
        result = identify_existing_group(
            self.user,
            [self.friend.id, self.other_friend.id],
        )

        self.assertEqual(result.status, GroupLookupStatus.NOT_FOUND)
        self.assertIsNone(result.group)
        self.assertFalse(result.found)

    def test_nonexistent_group_is_not_found(self):
        result = identify_existing_group(self.user, [self.friend.id])

        self.assertEqual(result.status, GroupLookupStatus.NOT_FOUND)
        self.assertIsNone(result.group)

    def test_archived_group_is_returned_as_archived_for_active_member(self):
        self.group.status = Group.Status.ARCHIVED
        self.group.save()

        result = identify_existing_group(
            self.user,
            [self.friend.id, self.second_friend.id],
        )

        self.assertEqual(result.status, GroupLookupStatus.ARCHIVED)
        self.assertEqual(result.group.id, self.group.id)

    def test_permanently_exited_member_cannot_access_group_data(self):
        membership = GroupMembership.objects.get(
            group=self.group,
            user=self.user,
        )
        membership.status = GroupMembership.Status.EXITED
        membership.save()

        result = identify_existing_group(
            self.user,
            [self.second_friend.id, self.friend.id],
        )

        self.assertEqual(result.status, GroupLookupStatus.PERMANENTLY_EXITED)
        self.assertIsNone(result.group)
        self.assertFalse(result.accessible)
        membership.refresh_from_db()
        self.assertIsNotNone(membership.exited_at)

    def test_unrelated_user_cannot_receive_group_data(self):
        result = identify_existing_group(
            self.outsider,
            [self.user.id, self.friend.id, self.second_friend.id],
        )

        self.assertEqual(result.status, GroupLookupStatus.NOT_FOUND)
        self.assertIsNone(result.group)

    def test_stored_participant_set_must_match_the_normalized_set(self):
        partial_group = Group.objects.create(
            group_key=generate_canonical_group_key([self.user.id, self.other_friend.id]),
            created_by=self.user,
        )
        GroupMembership.objects.create(group=partial_group, user=self.user)

        result = identify_existing_group(self.user, [self.other_friend.id])

        self.assertEqual(result.status, GroupLookupStatus.NOT_FOUND)
        self.assertIsNone(result.group)

    def test_lookup_preserves_group_first_payer_memberships_and_history(self):
        before_group = {
            'group_key': self.group.group_key,
            'first_payer_id': self.group.first_payer_id,
            'status': self.group.status,
        }
        before_memberships = list(
            GroupMembership.objects.filter(group=self.group)
            .order_by('user_id')
            .values_list('user_id', 'status', 'exited_at')
        )

        result = identify_existing_group(
            self.user,
            [self.second_friend.id, self.friend.id],
        )

        self.assertEqual(result.rotation['status'], 'uninitialized')
        self.assertFalse(result.rotation['initialized'])
        self.assertIsNone(result.rotation['data'])
        self.group.refresh_from_db()
        self.assertEqual(
            {
                'group_key': self.group.group_key,
                'first_payer_id': self.group.first_payer_id,
                'status': self.group.status,
            },
            before_group,
        )
        self.assertEqual(
            list(
                GroupMembership.objects.filter(group=self.group)
                .order_by('user_id')
                .values_list('user_id', 'status', 'exited_at')
            ),
            before_memberships,
        )


class GroupCreationServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(
            email='creation-user@example.com',
            name='Creation User',
        )
        self.friend = User.objects.create(
            email='creation-friend@example.com',
            name='Creation Friend',
        )
        self.second_friend = User.objects.create(
            email='creation-second-friend@example.com',
            name='Creation Second Friend',
        )
        self.outsider = User.objects.create(
            email='creation-outsider@example.com',
            name='Creation Outsider',
        )
        for friend in (self.friend, self.second_friend):
            Friendship.objects.create(
                sender=self.user,
                receiver=friend,
                status=Friendship.Status.ACCEPTED,
            )

    def _create_existing_group(self, status=Group.Status.ACTIVE, first_payer=None):
        participants = [self.user, self.friend, self.second_friend]
        group = Group.objects.create(
            group_key=generate_canonical_group_key(
                [participant.id for participant in participants]
            ),
            created_by=self.user,
            first_payer=first_payer or self.friend,
            status=status,
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=group, user=participant)
            for participant in participants
        ])
        return group

    def test_successfully_creates_group_and_all_memberships_atomically(self):
        result = create_group_if_missing(
            self.user,
            [self.second_friend.id, self.friend.id],
            str(self.second_friend.id).upper(),
        )

        self.assertTrue(result.created)
        self.assertEqual(result.status, GroupLookupStatus.ACTIVE)
        self.assertIsNotNone(result.group)
        self.assertEqual(
            result.group.group_key,
            generate_canonical_group_key([
                self.user.id,
                self.friend.id,
                self.second_friend.id,
            ]),
        )
        self.assertIn(result.group.first_payer_id, {self.user.id, self.friend.id, self.second_friend.id})
        self.assertEqual(
            set(
                GroupMembership.objects.filter(group=result.group)
                .values_list('user_id', flat=True)
            ),
            {self.user.id, self.friend.id, self.second_friend.id},
        )
        self.assertEqual(GroupRotation.objects.filter(group=result.group).count(), 1)
        self.assertEqual(
            RotationMember.objects.filter(rotation__group=result.group).count(),
            3,
        )

    def test_first_payer_is_randomly_chosen_from_all_validated_participants(self):
        participants = [self.user, self.friend, self.second_friend]
        with patch('apps.groups.services.choice', return_value=self.user) as choose:
            result = create_group_if_missing(self.user, [self.friend.id, self.second_friend.id])
        choose.assert_called_once()
        self.assertEqual(set(choose.call_args.args[0]), set(participants))
        self.assertEqual(result.group.first_payer_id, self.user.id)

    def test_random_choice_receives_every_participant_for_different_group_sizes(self):
        extra_friends = [
            User.objects.create(email=f'random-payer-{index}@example.com', name=f'Friend {index}')
            for index in range(3)
        ]
        for friend in extra_friends:
            Friendship.objects.create(
                sender=self.user,
                receiver=friend,
                status=Friendship.Status.ACCEPTED,
            )

        all_friends = [self.friend, self.second_friend, *extra_friends]
        for size in (2, 3, 4, 5):
            friend_subset = all_friends[:size - 1]
            eligible = [self.user, *friend_subset]
            with self.subTest(group_size=size), patch(
                'apps.groups.services.choice',
                side_effect=lambda candidates: candidates[-1],
            ) as choose:
                created = create_group_if_missing(
                    self.user,
                    [friend.id for friend in friend_subset],
                )
                candidates = choose.call_args.args[0]
                self.assertEqual(set(candidates), set(eligible))
                self.assertIn(created.group.first_payer_id, {user.id for user in eligible})

    def test_existing_group_is_returned_without_overwriting_first_payer(self):
        existing = self._create_existing_group(first_payer=self.friend)

        result = create_group_if_missing(
            self.user,
            [self.second_friend.id, self.friend.id],
            self.second_friend.id,
        )

        self.assertFalse(result.created)
        self.assertEqual(result.group.id, existing.id)
        existing.refresh_from_db()
        self.assertEqual(existing.first_payer_id, self.friend.id)
        self.assertEqual(Group.objects.count(), 1)
        self.assertEqual(GroupMembership.objects.filter(group=existing).count(), 3)
        self.assertEqual(GroupRotation.objects.filter(group=existing).count(), 1)

    def test_group_name_is_saved_without_changing_participant_identity(self):
        result = create_group_if_missing(
            self.user,
            [self.second_friend.id, self.friend.id],
            self.second_friend.id,
            name='  Friday Chai Circle  ',
        )

        self.assertTrue(result.created)
        self.assertEqual(result.group.name, 'Friday Chai Circle')
        same_participants = create_group_if_missing(
            self.user,
            [self.friend.id, self.second_friend.id],
            self.friend.id,
            name='A different label',
        )

        self.assertFalse(same_participants.created)
        self.assertEqual(same_participants.group.id, result.group.id)
        result.group.refresh_from_db()
        self.assertEqual(result.group.name, 'Friday Chai Circle')
        self.assertEqual(Group.objects.count(), 1)

    def test_archived_group_is_returned_and_never_recreated(self):
        existing = self._create_existing_group(
            status=Group.Status.ARCHIVED,
            first_payer=self.friend,
        )

        result = create_group_if_missing(
            self.user,
            [self.friend.id, self.second_friend.id],
            self.second_friend.id,
        )

        self.assertFalse(result.created)
        self.assertEqual(result.status, GroupLookupStatus.ARCHIVED)
        self.assertEqual(result.group.id, existing.id)
        self.assertEqual(Group.objects.count(), 1)

    def test_membership_failure_rolls_back_the_group_creation(self):
        with patch.object(
            GroupMembership.objects,
            'bulk_create',
            side_effect=RuntimeError('membership write failed'),
        ):
            with self.assertRaises(RuntimeError):
                create_group_if_missing(
                    self.user,
                    [self.friend.id, self.second_friend.id],
                    self.friend.id,
                )

        self.assertEqual(Group.objects.count(), 0)
        self.assertEqual(GroupMembership.objects.count(), 0)

    def test_rotation_failure_rolls_back_group_and_memberships(self):
        with patch(
            'apps.groups.services.initialize_group_rotation',
            side_effect=RuntimeError('rotation initialization failed'),
        ):
            with self.assertRaises(RuntimeError):
                create_group_if_missing(
                    self.user,
                    [self.friend.id, self.second_friend.id],
                    self.friend.id,
                )

        self.assertEqual(Group.objects.count(), 0)
        self.assertEqual(GroupMembership.objects.count(), 0)
        self.assertEqual(GroupRotation.objects.count(), 0)


class ConcurrentGroupCreationServiceTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.user = User.objects.create(
            email='concurrent-group-user@example.com',
            name='Concurrent Group User',
        )
        self.friend = User.objects.create(
            email='concurrent-group-friend@example.com',
            name='Concurrent Group Friend',
        )
        self.second_friend = User.objects.create(
            email='concurrent-group-second@example.com',
            name='Concurrent Group Second',
        )
        for friend in (self.friend, self.second_friend):
            Friendship.objects.create(
                sender=self.user,
                receiver=friend,
                status=Friendship.Status.ACCEPTED,
            )

    def test_concurrent_creation_returns_one_created_group_and_one_existing_group(self):
        barrier = Barrier(2)
        participant_ids = [self.friend.id, self.second_friend.id]
        first_payers = [self.friend.id, self.second_friend.id]

        def create_from_worker(first_payer_id):
            close_old_connections()
            try:
                worker_user = User.objects.get(pk=self.user.id)
                barrier.wait(timeout=10)
                result = create_group_if_missing(
                    worker_user,
                    participant_ids,
                    first_payer_id,
                )
                return result.created, result.group.id if result.group else None
            finally:
                close_old_connections()

        choice_calls = []

        def choose_candidate(candidates):
            choice_calls.append(tuple(candidate.pk for candidate in candidates))
            return candidates[0]

        with patch('apps.groups.services.choice', side_effect=choose_candidate):
            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(executor.map(create_from_worker, first_payers))

        self.assertCountEqual([created for created, _ in results], [True, False])
        self.assertEqual(len({group_id for _, group_id in results}), 1)
        self.assertEqual(Group.objects.count(), 1)
        self.assertEqual(len(choice_calls), 1)
        self.assertEqual(GroupMembership.objects.count(), 3)
        self.assertEqual(GroupRotation.objects.count(), 1)
        self.assertEqual(RotationMember.objects.count(), 3)
        group = Group.objects.get()
        self.assertIn(group.first_payer_id, {self.user.id, self.friend.id, self.second_friend.id})
        self.assertIn(group.first_payer_id, set(participant_ids) | {self.user.id})


class GroupResolutionApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create(
            email='resolve-api-user@example.com',
            name='Resolve API User',
        )
        self.friend = User.objects.create(
            email='resolve-api-friend@example.com',
            name='Resolve API Friend',
        )
        self.second_friend = User.objects.create(
            email='resolve-api-second@example.com',
            name='Resolve API Second',
        )
        self.outsider = User.objects.create(
            email='resolve-api-outsider@example.com',
            name='Resolve API Outsider',
        )
        for friend in (self.friend, self.second_friend):
            Friendship.objects.create(
                sender=self.user,
                receiver=friend,
                status=Friendship.Status.ACCEPTED,
            )
        Friendship.objects.create(
            sender=self.friend,
            receiver=self.second_friend,
            status=Friendship.Status.ACCEPTED,
        )

    def _authenticate_with_cookie(self):
        token = AccessToken.for_user(self.user)
        token['session_version'] = str(self.user.auth_session_version)
        self.client.cookies[settings.AUTH_COOKIE_NAME] = str(token)

    def _csrf_token(self):
        response = self.client.get('/api/v1/accounts/csrf/')
        self.assertEqual(response.status_code, 200)
        return response.data['data']['csrf_token']

    def _resolve(self, payload, csrf=True):
        self._authenticate_with_cookie()
        headers = {'HTTP_X_CSRFTOKEN': self._csrf_token()} if csrf else {}
        return self.client.post(
            '/api/v1/groups/resolve/',
            payload,
            format='json',
            **headers,
        )

    def _create_existing_group(self, status=Group.Status.ACTIVE):
        participants = [self.user, self.friend, self.second_friend]
        group = Group.objects.create(
            group_key=generate_canonical_group_key(
                [participant.id for participant in participants]
            ),
            created_by=self.user,
            first_payer=self.friend,
            status=status,
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=group, user=participant)
            for participant in participants
        ])
        initialize_group_rotation(group)
        return group

    def test_requires_cookie_authentication(self):
        response = self.client.post(
            '/api/v1/groups/resolve/',
            {'participant_ids': [str(self.friend.id)]},
            format='json',
        )

        self.assertEqual(response.status_code, 401)
        self.assertFalse(response.data['success'])

    def test_cookie_authentication_requires_csrf(self):
        response = self._resolve(
            {'participant_ids': [str(self.friend.id)]},
            csrf=False,
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.data['success'])

    def test_preview_without_create_does_not_create_group(self):
        response = self._resolve({
            'participant_ids': [
                str(self.second_friend.id),
                str(self.friend.id),
            ],
        })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['success'])
        data = response.data['data']
        self.assertEqual(data['resolution_status'], 'NEW')
        self.assertIsNone(data['group_id'])
        self.assertFalse(Group.objects.exists())
        self.assertFalse(GroupMembership.objects.exists())

    def test_create_without_first_payer_automatically_creates_group_and_returns_201(self):
        with patch('apps.groups.services.choice', return_value=self.second_friend):
            response = self._resolve({
            'participant_ids': [str(self.friend.id), str(self.second_friend.id)],
            'create': True,
        })

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data['success'])
        data = response.data['data']
        self.assertEqual(data['resolution_status'], 'CREATED')
        self.assertEqual(data['lifecycle_status'], Group.Status.ACTIVE)
        self.assertEqual(data['first_payer']['id'], str(self.second_friend.id))
        self.assertEqual(len(data['participants']), 3)
        self.assertEqual(data['rotation']['status'], 'initialized')
        self.assertTrue(data['rotation']['initialized'])
        self.assertEqual(data['rotation']['data']['version'], 1)
        self.assertEqual(Group.objects.count(), 1)
        self.assertEqual(
            data['rotation']['data']['current_payer_id'],
            str(self.second_friend.id),
        )
        self.assertEqual(GroupMembership.objects.count(), 3)

    def test_group_name_is_returned_and_persisted(self):
        response = self._resolve({
            'participant_ids': [str(self.friend.id), str(self.second_friend.id)],
            'name': '  Friday Chai Circle  ',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['name'], 'Friday Chai Circle')

        created_response = self._resolve({
            'participant_ids': [str(self.second_friend.id), str(self.friend.id)],
            'first_payer_id': str(self.friend.id),
            'name': 'Friday Chai Circle',
        })
        self.assertEqual(created_response.status_code, 201)
        self.assertEqual(Group.objects.get().name, 'Friday Chai Circle')

        existing_response = self._resolve({
            'participant_ids': [str(self.second_friend.id), str(self.friend.id)],
            'first_payer_id': str(self.friend.id),
            'name': 'Ignored replacement name',
        })
        self.assertEqual(existing_response.status_code, 200)
        self.assertEqual(existing_response.data['data']['name'], 'Friday Chai Circle')

    def test_group_name_length_is_validated_before_creation(self):
        response = self._resolve({
            'participant_ids': [str(self.friend.id), str(self.second_friend.id)],
            'name': 'x' * 101,
        })

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.data['success'])
        self.assertFalse(Group.objects.exists())

    def test_obsolete_first_payer_override_is_ignored(self):
        with patch('apps.groups.services.choice', return_value=self.friend):
            response = self._resolve({
                'participant_ids': [str(self.friend.id), str(self.second_friend.id)],
                'create': True,
                'first_payer_id': 'not-a-payer-uuid',
            })

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['data']['first_payer']['id'], str(self.friend.id))
        self.assertEqual(Group.objects.count(), 1)

    def test_existing_group_returns_200_without_overwriting_first_payer(self):
        group = self._create_existing_group()

        response = self._resolve({
            'participant_ids': [str(self.second_friend.id), str(self.friend.id)],
            'first_payer_id': str(self.second_friend.id),
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['resolution_status'], 'EXISTING')
        self.assertEqual(response.data['data']['group_id'], str(group.id))
        self.assertEqual(response.data['data']['first_payer']['id'], str(self.friend.id))
        group.refresh_from_db()
        self.assertEqual(group.first_payer_id, self.friend.id)
        self.assertEqual(Group.objects.count(), 1)

    def test_existing_group_resolution_preserves_advanced_rotation_state(self):
        group = self._create_existing_group()
        rotation = GroupRotation.objects.get(group=group)
        member_order = list(
            RotationMember.objects.filter(rotation=rotation)
            .order_by('position')
            .values_list('membership_id', 'position')
        )
        advanced = advance_rotation(
            group.id,
            rotation.version,
            rotation.current_membership_id,
        )

        response = self._resolve({
            'participant_ids': [
                str(self.second_friend.id),
                str(self.friend.id),
            ],
            'first_payer_id': str(self.second_friend.id),
        })

        self.assertEqual(response.status_code, 200)
        data = response.data['data']
        self.assertEqual(data['rotation']['data']['version'], advanced.rotation.version)
        self.assertEqual(
            data['rotation']['data']['current_membership_id'],
            str(advanced.rotation.current_membership_id),
        )
        self.assertEqual(
            list(
                RotationMember.objects.filter(rotation=rotation)
                .order_by('position')
                .values_list('membership_id', 'position')
            ),
            member_order,
        )

    def test_archived_group_returns_conflict_without_recreation(self):
        group = self._create_existing_group(status=Group.Status.ARCHIVED)

        response = self._resolve({
            'participant_ids': [str(self.friend.id), str(self.second_friend.id)],
        })

        self.assertEqual(response.status_code, 409)
        self.assertFalse(response.data['success'])
        self.assertEqual(
            response.data['error']['details']['resolution_status'],
            'ARCHIVED_REQUIRES_RESTORATION',
        )
        self.assertEqual(
            response.data['error']['details']['group_id'],
            str(group.id),
        )
        self.assertEqual(Group.objects.count(), 1)

    def test_exited_membership_returns_lifecycle_conflict(self):
        group = self._create_existing_group()
        membership = GroupMembership.objects.get(group=group, user=self.user)
        membership.status = GroupMembership.Status.EXITED
        membership.save()

        response = self._resolve({
            'participant_ids': [str(self.friend.id), str(self.second_friend.id)],
            'first_payer_id': str(self.friend.id),
        })

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.data['error']['details']['resolution_status'],
            'MEMBERSHIP_LIFECYCLE_CONFLICT',
        )
        self.assertIsNone(response.data['error']['details']['group_id'])
        self.assertEqual(Group.objects.count(), 1)

    def test_selected_exited_participant_returns_lifecycle_conflict(self):
        group = self._create_existing_group()
        membership = GroupMembership.objects.get(
            group=group,
            user=self.second_friend,
        )
        membership.status = GroupMembership.Status.EXITED
        membership.save()

        response = self._resolve({
            'participant_ids': [str(self.friend.id), str(self.second_friend.id)],
        })

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.data['error']['details']['resolution_status'],
            'MEMBERSHIP_LIFECYCLE_CONFLICT',
        )
        self.assertEqual(response.data['error']['details']['group_id'], str(group.id))

    def test_duplicate_participants_are_rejected(self):
        response = self._resolve({
            'participant_ids': [str(self.friend.id), str(self.friend.id)],
        })

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.data['success'])

class GroupLifecycleServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(
            email='lifecycle-service-user@example.com',
            name='Lifecycle Service User',
        )
        self.friend = User.objects.create(
            email='lifecycle-service-friend@example.com',
            name='Lifecycle Service Friend',
        )
        self.group = Group.objects.create(
            group_key=generate_canonical_group_key([self.user.id, self.friend.id]),
            created_by=self.user,
            first_payer=self.user,
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=self.group, user=self.user),
            GroupMembership(group=self.group, user=self.friend),
        ])

    def test_leave_service_uses_exit_timestamp_and_preserves_identity(self):
        original_key = self.group.group_key
        result = leave_group(self.user, self.group.id)

        self.assertEqual(result.status, GroupLeaveStatus.EXITED)
        self.assertIsNotNone(result.membership.exited_at)
        self.group.refresh_from_db()
        self.assertEqual(self.group.group_key, original_key)
        self.assertTrue(has_permanently_exited_memberships(self.group))
        self.assertFalse(is_group_available_for_new_payment_sessions(self.group))

    def test_nonmember_and_repeated_exit_are_distinct_states(self):
        nonmember = User.objects.create(
            email='lifecycle-service-outsider@example.com',
            name='Lifecycle Service Outsider',
        )
        nonmember_result = leave_group(nonmember, self.group.id)
        self.assertEqual(nonmember_result.status, GroupLeaveStatus.NOT_MEMBER)

        first_result = leave_group(self.user, self.group.id)
        repeated_result = leave_group(self.user, self.group.id)
        self.assertEqual(first_result.status, GroupLeaveStatus.EXITED)
        self.assertEqual(repeated_result.status, GroupLeaveStatus.ALREADY_EXITED)


class GroupLifecycleRequestServiceTests(TestCase):
    def setUp(self):
        self.users = [
            User.objects.create(
                email=f'lifecycle-request-user-{index}@example.com',
                name=f'Lifecycle Request User {index}',
            )
            for index in range(3)
        ]
        self.outsider = User.objects.create(
            email='lifecycle-request-outsider@example.com',
            name='Lifecycle Request Outsider',
        )
        self.group = Group.objects.create(
            group_key=generate_canonical_group_key([user.id for user in self.users]),
            created_by=self.users[0],
            first_payer=self.users[0],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=self.group, user=user)
            for user in self.users
        ])

    def _create(self, user=None, operation=GroupLifecycleRequest.Operation.ARCHIVE):
        return create_lifecycle_request(
            group_id=self.group.id,
            requesting_user=user or self.users[0],
            operation=operation,
        )

    def test_archive_captures_active_members_and_auto_approves_initiator(self):
        result = self._create()

        self.assertTrue(result.created)
        self.assertIsNone(result.expired_previous_request)
        request = GroupLifecycleRequest.objects.get(pk=result.request.pk)
        self.assertEqual(request.status, GroupLifecycleRequest.Status.PENDING)
        self.assertGreater(request.expires_at, timezone.now() + timedelta(hours=23))
        self.assertLess(request.expires_at, timezone.now() + timedelta(hours=25))
        self.group.refresh_from_db()
        self.assertEqual(self.group.status, Group.Status.ACTIVE)

        approvals = list(
            GroupLifecycleApproval.objects
            .filter(request=request)
            .select_related('membership')
            .order_by('created_at', 'id')
        )
        self.assertEqual(len(approvals), 3)
        self.assertEqual(
            {approval.membership_id for approval in approvals},
            set(GroupMembership.objects.filter(group=self.group).values_list('id', flat=True)),
        )
        initiator = next(
            approval for approval in approvals
            if approval.membership.user_id == self.users[0].id
        )
        self.assertEqual(initiator.decision, GroupLifecycleApproval.Decision.APPROVED)
        self.assertIsNotNone(initiator.decided_at)
        for approval in approvals:
            self.assertEqual(approval.user_id_snapshot, approval.membership.user_id)
            self.assertEqual(
                approval.display_name_snapshot,
                approval.membership.user.name,
            )
            if approval.pk != initiator.pk:
                self.assertEqual(approval.decision, GroupLifecycleApproval.Decision.PENDING)
                self.assertIsNone(approval.decided_at)

    def test_restore_requires_archived_group_and_preserves_group_state(self):
        self.group.status = Group.Status.ARCHIVED
        self.group.save()
        archived_at = self.group.archived_at

        result = self._create(operation=GroupLifecycleRequest.Operation.RESTORE)

        self.assertTrue(result.created)
        self.group.refresh_from_db()
        self.assertEqual(self.group.status, Group.Status.ARCHIVED)
        self.assertEqual(self.group.archived_at, archived_at)
        self.assertEqual(result.request.operation, GroupLifecycleRequest.Operation.RESTORE)

    def test_request_creation_does_not_mutate_rotation_or_payment_history(self):
        rotation = initialize_group_rotation(self.group).rotation
        payer_membership = GroupMembership.objects.get(
            group=self.group,
            user_id=rotation.current_membership.user_id,
        )
        payment = Payment.objects.create(
            group=self.group,
            payer_membership=payer_membership,
            amount=Decimal('25.00'),
            idempotency_key='lifecycle-history-guard',
            rotation_version_before=1,
            rotation_version_after=2,
        )
        before = {
            'group_status': self.group.status,
            'rotation_id': rotation.id,
            'rotation_version': rotation.version,
            'current_membership_id': rotation.current_membership_id,
            'payment_id': payment.id,
            'payment_count': Payment.objects.filter(group=self.group).count(),
        }

        result = self._create()

        self.assertTrue(result.created)
        self.group.refresh_from_db()
        rotation.refresh_from_db()
        self.assertEqual(self.group.status, before['group_status'])
        self.assertEqual(rotation.id, before['rotation_id'])
        self.assertEqual(rotation.version, before['rotation_version'])
        self.assertEqual(rotation.current_membership_id, before['current_membership_id'])
        self.assertEqual(Payment.objects.get(pk=before['payment_id']).id, before['payment_id'])
        self.assertEqual(
            Payment.objects.filter(group=self.group).count(),
            before['payment_count'],
        )

    def test_duplicate_same_operation_reuses_request_and_conflicting_operation_fails(self):
        first = self._create()
        before_approvals = GroupLifecycleApproval.objects.filter(
            request=first.request,
        ).count()

        with CaptureQueriesContext(connection) as queries:
            duplicate = self._create(user=self.users[1])

        self.assertFalse(duplicate.created)
        self.assertEqual(duplicate.request.pk, first.request.pk)
        self.assertEqual(
            GroupLifecycleApproval.objects.filter(request=first.request).count(),
            before_approvals,
        )
        self.assertLessEqual(len(queries), 8)
        with self.assertRaises(LifecycleRequestError) as raised:
            self._create(
                user=self.users[1],
                operation=GroupLifecycleRequest.Operation.RESTORE,
            )
        self.assertEqual(raised.exception.reason, LifecycleRequestReason.PENDING_REQUEST_CONFLICT)

    def test_authorization_operation_and_lifecycle_state_errors_are_distinct(self):
        with self.assertRaises(LifecycleRequestError) as raised:
            self._create(operation='delete')
        self.assertEqual(raised.exception.reason, LifecycleRequestReason.INVALID_OPERATION)

        with self.assertRaises(LifecycleRequestError) as raised:
            self._create(user=self.outsider)
        self.assertEqual(raised.exception.reason, LifecycleRequestReason.UNAUTHORIZED_MEMBERSHIP)

        GroupMembership.objects.filter(
            group=self.group,
            user=self.users[0],
        ).update(status=GroupMembership.Status.EXITED, exited_at=timezone.now())
        with self.assertRaises(LifecycleRequestError) as raised:
            self._create(user=self.users[0])
        self.assertEqual(raised.exception.reason, LifecycleRequestReason.UNAUTHORIZED_MEMBERSHIP)

        self.group.status = Group.Status.ARCHIVED
        self.group.save()
        with self.assertRaises(LifecycleRequestError) as raised:
            self._create(user=self.users[1], operation=GroupLifecycleRequest.Operation.ARCHIVE)
        self.assertEqual(raised.exception.reason, LifecycleRequestReason.INVALID_LIFECYCLE_STATE)

    def test_restore_is_blocked_after_exit_and_two_active_members_are_required(self):
        self.group.status = Group.Status.ARCHIVED
        self.group.save()
        GroupMembership.objects.filter(
            group=self.group,
            user=self.users[2],
        ).update(status=GroupMembership.Status.EXITED, exited_at=timezone.now())

        with self.assertRaises(LifecycleRequestError) as raised:
            self._create(user=self.users[0], operation=GroupLifecycleRequest.Operation.RESTORE)
        self.assertEqual(raised.exception.reason, LifecycleRequestReason.RESTORE_BLOCKED_BY_EXIT)

        self.group.status = Group.Status.ACTIVE
        self.group.save()
        GroupMembership.objects.filter(
            group=self.group,
            user=self.users[1],
        ).update(status=GroupMembership.Status.EXITED, exited_at=timezone.now())
        with self.assertRaises(LifecycleRequestError) as raised:
            self._create(user=self.users[0])
        self.assertEqual(raised.exception.reason, LifecycleRequestReason.INSUFFICIENT_ACTIVE_MEMBERS)

    def test_expiration_is_safe_idempotent_and_allows_a_new_request(self):
        first = self._create()
        first.request.refresh_from_db()
        expiry_time = first.request.expires_at + timedelta(seconds=1)

        with patch('apps.groups.services.timezone.now', return_value=expiry_time):
            expired = expire_lifecycle_request(first.request.id)
            self.assertTrue(expired.expired)
            self.assertFalse(expired.already_terminal)

        first.request.refresh_from_db()
        self.assertEqual(first.request.status, GroupLifecycleRequest.Status.EXPIRED)
        self.assertEqual(first.request.resolution_reason, 'expired')
        self.assertIsNotNone(first.request.resolved_at)
        self.assertEqual(
            GroupLifecycleApproval.objects.filter(request=first.request).count(),
            3,
        )

        repeated = expire_lifecycle_request(first.request.id)
        self.assertFalse(repeated.expired)
        self.assertTrue(repeated.already_terminal)

        second = self._create(user=self.users[1])
        self.assertTrue(second.created)
        self.assertIsNone(second.expired_previous_request)

    def test_creation_expires_stale_pending_request_before_creating_new_one(self):
        first = self._create()
        first.request.refresh_from_db()
        expiry_time = first.request.expires_at + timedelta(seconds=1)

        with patch('apps.groups.services.timezone.now', return_value=expiry_time):
            second = self._create(user=self.users[1])

        self.assertTrue(second.created)
        self.assertEqual(second.expired_previous_request.pk, first.request.pk)
        first.request.refresh_from_db()
        self.assertEqual(first.request.status, GroupLifecycleRequest.Status.EXPIRED)

    def test_expiration_exactly_at_deadline_transitions_to_expired(self):
        request = self._create().request
        request.refresh_from_db()

        with patch('apps.groups.services.timezone.now', return_value=request.expires_at):
            result = expire_lifecycle_request(request.id)

        self.assertTrue(result.expired)
        request.refresh_from_db()
        self.assertEqual(request.status, GroupLifecycleRequest.Status.EXPIRED)

    def test_independent_groups_have_independent_pending_requests(self):
        first = self._create()
        other_users = [
            User.objects.create(
                email=f'independent-lifecycle-user-{index}@example.com',
                name=f'Independent Lifecycle User {index}',
            )
            for index in range(3)
        ]
        second_group = Group.objects.create(
            group_key=generate_canonical_group_key([user.id for user in other_users]),
            created_by=other_users[0],
            first_payer=other_users[0],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=second_group, user=user)
            for user in other_users
        ])

        second = create_lifecycle_request(
            group_id=second_group.id,
            requesting_user=other_users[0],
            operation=GroupLifecycleRequest.Operation.ARCHIVE,
        )

        self.assertTrue(second.created)
        self.assertNotEqual(first.request.pk, second.request.pk)
        self.assertEqual(
            GroupLifecycleRequest.objects.filter(
                status=GroupLifecycleRequest.Status.PENDING,
            ).count(),
            2,
        )

    def test_expiration_does_not_change_nonexpired_or_terminal_requests(self):
        pending = self._create()
        not_expired = expire_lifecycle_request(pending.request.id)
        self.assertFalse(not_expired.expired)
        self.assertTrue(not_expired.not_expired)

        pending.request.status = GroupLifecycleRequest.Status.REJECTED
        pending.request.resolved_at = timezone.now()
        pending.request.resolution_reason = 'test'
        pending.request.save(update_fields=('status', 'resolved_at', 'resolution_reason'))
        terminal = expire_lifecycle_request(pending.request.id)
        self.assertTrue(terminal.already_terminal)
        pending.request.refresh_from_db()
        self.assertEqual(pending.request.resolution_reason, 'test')

    def test_request_creation_rolls_back_request_and_approvals_on_capture_failure(self):
        with patch(
            'apps.groups.services._capture_lifecycle_approvals',
            side_effect=RuntimeError('approval capture failed'),
        ):
            with self.assertRaises(RuntimeError):
                self._create()

        self.assertEqual(GroupLifecycleRequest.objects.count(), 0)
        self.assertEqual(GroupLifecycleApproval.objects.count(), 0)

    def test_missing_group_and_missing_request_have_stable_reasons(self):
        with self.assertRaises(LifecycleRequestError) as raised:
            create_lifecycle_request(
                group_id=uuid.uuid4(),
                requesting_user=self.users[0],
                operation=GroupLifecycleRequest.Operation.ARCHIVE,
            )
        self.assertEqual(raised.exception.reason, LifecycleRequestReason.GROUP_NOT_FOUND)

        with self.assertRaises(LifecycleRequestError) as raised:
            expire_lifecycle_request(uuid.uuid4())
        self.assertEqual(raised.exception.reason, LifecycleRequestReason.REQUEST_NOT_FOUND)


class LifecycleResolutionServiceTests(TestCase):
    def setUp(self):
        self.users = [
            User.objects.create(
                email=f'lifecycle-resolution-user-{index}@example.com',
                name=f'Lifecycle Resolution User {index}',
            )
            for index in range(3)
        ]
        self.outsider = User.objects.create(
            email='lifecycle-resolution-outsider@example.com',
            name='Lifecycle Resolution Outsider',
        )
        self.group = Group.objects.create(
            group_key=generate_canonical_group_key([user.id for user in self.users]),
            created_by=self.users[0],
            first_payer=self.users[0],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=self.group, user=user)
            for user in self.users
        ])
        initialize_group_rotation(self.group)

    def _request(self, operation=GroupLifecycleRequest.Operation.ARCHIVE):
        return create_lifecycle_request(
            group_id=self.group.id,
            requesting_user=self.users[0],
            operation=operation,
        ).request

    def _approve_remaining(self, request):
        first = submit_lifecycle_approval(self.group.id, request.id, self.users[1])
        second = submit_lifecycle_approval(self.group.id, request.id, self.users[2])
        return first, second

    def test_partial_approval_preserves_active_group_and_pending_request(self):
        request = self._request()

        result = submit_lifecycle_approval(self.group.id, request.id, self.users[1])

        self.assertTrue(result.changed)
        self.assertTrue(result.partial)
        self.assertFalse(result.executed)
        self.group.refresh_from_db()
        request.refresh_from_db()
        self.assertEqual(self.group.status, Group.Status.ACTIVE)
        self.assertEqual(request.status, GroupLifecycleRequest.Status.PENDING)
        self.assertEqual(
            GroupLifecycleApproval.objects.filter(
                request=request,
                decision=GroupLifecycleApproval.Decision.APPROVED,
            ).count(),
            2,
        )

    def test_unanimous_archive_approval_executes_once_and_preserves_rotation(self):
        request = self._request()
        rotation_before = GroupRotation.objects.get(group=self.group)
        current_before = rotation_before.current_membership_id
        version_before = rotation_before.version

        _, final = self._approve_remaining(request)

        self.assertTrue(final.executed)
        self.group.refresh_from_db()
        request.refresh_from_db()
        rotation_after = GroupRotation.objects.get(group=self.group)
        self.assertEqual(self.group.status, Group.Status.ARCHIVED)
        self.assertIsNotNone(self.group.archived_at)
        self.assertEqual(request.status, GroupLifecycleRequest.Status.EXECUTED)
        self.assertIsNotNone(request.resolved_at)
        self.assertIsNotNone(request.executed_at)
        self.assertEqual(request.resolution_reason, 'unanimous_approval')
        self.assertEqual(rotation_after.current_membership_id, current_before)
        self.assertEqual(rotation_after.version, version_before)
        self.assertEqual(
            GroupLifecycleApproval.objects.filter(
                request=request,
                decision=GroupLifecycleApproval.Decision.APPROVED,
            ).count(),
            3,
        )

        with self.assertRaises(LifecycleRequestError) as raised:
            submit_lifecycle_approval(self.group.id, request.id, self.users[2])
        self.assertEqual(raised.exception.reason, LifecycleRequestReason.REQUEST_TERMINAL)
        request.refresh_from_db()
        self.assertEqual(request.status, GroupLifecycleRequest.Status.EXECUTED)

    def test_archive_execution_preserves_confirmed_payment_snapshots(self):
        rotation = GroupRotation.objects.get(group=self.group)
        payer_membership = GroupMembership.objects.get(
            group=self.group,
            user_id=rotation.current_membership.user_id,
        )
        payment = Payment.objects.create(
            group=self.group,
            payer_membership=payer_membership,
            amount=Decimal('40.00'),
            idempotency_key='lifecycle-execution-history',
            rotation_version_before=1,
            rotation_version_after=2,
        )
        for rotation_member in RotationMember.objects.filter(rotation=rotation):
            membership = GroupMembership.objects.get(pk=rotation_member.membership_id)
            PaymentParticipantSnapshot.objects.create(
                payment=payment,
                membership=membership,
                user_id_snapshot=membership.user_id,
                display_name_snapshot=membership.user.name,
                rotation_position=rotation_member.position,
            )
        snapshots_before = list(
            PaymentParticipantSnapshot.objects.filter(payment=payment)
            .values_list(
                'membership_id',
                'user_id_snapshot',
                'display_name_snapshot',
                'rotation_position',
            )
            .order_by('rotation_position', 'id')
        )
        request = self._request()
        self._approve_remaining(request)

        self.assertEqual(Payment.objects.filter(group=self.group).count(), 1)
        self.assertEqual(
            list(
                PaymentParticipantSnapshot.objects.filter(payment=payment)
                .values_list(
                    'membership_id',
                    'user_id_snapshot',
                    'display_name_snapshot',
                    'rotation_position',
                )
                .order_by('rotation_position', 'id')
            ),
            snapshots_before,
        )

    def test_duplicate_approval_is_idempotent_without_changing_decision_timestamp(self):
        request = self._request()
        first = submit_lifecycle_approval(self.group.id, request.id, self.users[1])
        decided_at = first.approval.decided_at

        repeated = submit_lifecycle_approval(self.group.id, request.id, self.users[1])

        self.assertTrue(repeated.idempotent)
        self.assertFalse(repeated.changed)
        self.assertEqual(repeated.approval.decided_at, decided_at)
        self.assertEqual(
            GroupLifecycleApproval.objects.filter(request=request).count(),
            3,
        )

    def test_unauthorized_and_exited_members_cannot_approve(self):
        request = self._request()
        with self.assertRaises(LifecycleRequestError) as unauthorized:
            submit_lifecycle_approval(self.group.id, request.id, self.outsider)
        self.assertEqual(unauthorized.exception.reason, LifecycleRequestReason.APPROVAL_NOT_ALLOWED)

        leave_group(self.users[1], self.group.id)
        request.refresh_from_db()
        self.assertEqual(request.status, GroupLifecycleRequest.Status.CANCELLED)
        with self.assertRaises(LifecycleRequestError) as exited:
            submit_lifecycle_approval(self.group.id, request.id, self.users[1])
        self.assertEqual(exited.exception.reason, LifecycleRequestReason.APPROVAL_NOT_ALLOWED)

    def test_approval_at_expiration_boundary_commits_expiration_and_rejects_decision(self):
        request = self._request()
        request.refresh_from_db()

        with patch('apps.groups.services.timezone.now', return_value=request.expires_at):
            with self.assertRaises(LifecycleRequestError) as raised:
                submit_lifecycle_approval(self.group.id, request.id, self.users[1])

        self.assertEqual(raised.exception.reason, LifecycleRequestReason.REQUEST_EXPIRED)
        request.refresh_from_db()
        self.assertEqual(request.status, GroupLifecycleRequest.Status.EXPIRED)
        self.assertEqual(
            GroupLifecycleApproval.objects.get(
                request=request,
                membership__user=self.users[1],
            ).decision,
            GroupLifecycleApproval.Decision.PENDING,
        )

    def test_rejection_is_terminal_preserved_and_idempotent_for_same_member(self):
        request = self._request()

        rejected = reject_lifecycle_request(self.group.id, request.id, self.users[1])
        repeated = reject_lifecycle_request(self.group.id, request.id, self.users[1])

        self.assertTrue(rejected.changed)
        self.assertTrue(repeated.idempotent)
        self.group.refresh_from_db()
        request.refresh_from_db()
        self.assertEqual(self.group.status, Group.Status.ACTIVE)
        self.assertEqual(request.status, GroupLifecycleRequest.Status.REJECTED)
        self.assertEqual(request.resolution_reason, 'member_rejected')
        self.assertEqual(
            GroupLifecycleApproval.objects.get(
                request=request,
                membership__user=self.users[1],
            ).decision,
            GroupLifecycleApproval.Decision.REJECTED,
        )
        with self.assertRaises(LifecycleRequestError) as other:
            reject_lifecycle_request(self.group.id, request.id, self.users[2])
        self.assertEqual(other.exception.reason, LifecycleRequestReason.REQUEST_TERMINAL)

    def test_only_initiator_can_cancel_and_repeated_cancellation_is_idempotent(self):
        request = self._request()

        with self.assertRaises(LifecycleRequestError) as unauthorized:
            cancel_lifecycle_request(self.group.id, request.id, self.users[1])
        self.assertEqual(unauthorized.exception.reason, LifecycleRequestReason.NOT_INITIATOR)

        cancelled = cancel_lifecycle_request(self.group.id, request.id, self.users[0])
        repeated = cancel_lifecycle_request(self.group.id, request.id, self.users[0])

        self.assertTrue(cancelled.changed)
        self.assertTrue(repeated.idempotent)
        request.refresh_from_db()
        self.assertEqual(request.status, GroupLifecycleRequest.Status.CANCELLED)
        self.assertEqual(request.resolution_reason, 'initiator_cancelled')
        self.assertEqual(GroupLifecycleApproval.objects.filter(request=request).count(), 3)

    def test_restore_executes_without_reinitializing_or_advancing_rotation(self):
        self.group.status = Group.Status.ARCHIVED
        self.group.save()
        rotation_before = GroupRotation.objects.get(group=self.group)
        current_before = rotation_before.current_membership_id
        version_before = rotation_before.version
        request = self._request(GroupLifecycleRequest.Operation.RESTORE)

        _, final = self._approve_remaining(request)

        self.assertTrue(final.executed)
        self.group.refresh_from_db()
        rotation_after = GroupRotation.objects.get(group=self.group)
        self.assertEqual(self.group.status, Group.Status.ACTIVE)
        self.assertIsNone(self.group.archived_at)
        self.assertEqual(rotation_after.current_membership_id, current_before)
        self.assertEqual(rotation_after.version, version_before)

    def test_execution_failure_rolls_back_final_approval_and_lifecycle_transition(self):
        request = self._request()
        submit_lifecycle_approval(self.group.id, request.id, self.users[1])

        with patch(
            'apps.groups.services._execute_lifecycle_request_locked',
            side_effect=RuntimeError('execution failed'),
        ):
            with self.assertRaises(RuntimeError):
                submit_lifecycle_approval(self.group.id, request.id, self.users[2])

        self.group.refresh_from_db()
        request.refresh_from_db()
        self.assertEqual(self.group.status, Group.Status.ACTIVE)
        self.assertEqual(request.status, GroupLifecycleRequest.Status.PENDING)
        self.assertEqual(
            GroupLifecycleApproval.objects.get(
                request=request,
                membership__user=self.users[2],
            ).decision,
            GroupLifecycleApproval.Decision.PENDING,
        )


class ConcurrentLifecycleRequestServiceTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.users = [
            User.objects.create(
                email=f'concurrent-lifecycle-user-{index}@example.com',
                name=f'Concurrent Lifecycle User {index}',
            )
            for index in range(3)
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

    def test_concurrent_same_operation_creates_at_most_one_pending_request(self):
        barrier = Barrier(2)

        def create_from_worker(user_id):
            close_old_connections()
            try:
                worker_user = User.objects.get(pk=user_id)
                barrier.wait(timeout=10)
                result = create_lifecycle_request(
                    group_id=self.group.id,
                    requesting_user=worker_user,
                    operation=GroupLifecycleRequest.Operation.ARCHIVE,
                )
                return result.created, result.request.id
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(
                create_from_worker,
                [self.users[0].id, self.users[1].id],
            ))

        self.assertCountEqual([created for created, _ in results], [True, False])
        self.assertEqual(len({request_id for _, request_id in results}), 1)
        self.assertEqual(
            GroupLifecycleRequest.objects.filter(
                group=self.group,
                status=GroupLifecycleRequest.Status.PENDING,
            ).count(),
            1,
        )
        self.assertEqual(GroupLifecycleApproval.objects.count(), 3)

    def test_concurrent_nonexpired_expiration_and_creation_preserve_one_request(self):
        initial = create_lifecycle_request(
            group_id=self.group.id,
            requesting_user=self.users[0],
            operation=GroupLifecycleRequest.Operation.ARCHIVE,
        )
        barrier = Barrier(2)

        def expire_from_worker():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return expire_lifecycle_request(initial.request.id)
            finally:
                close_old_connections()

        def create_from_worker():
            close_old_connections()
            try:
                worker_user = User.objects.get(pk=self.users[1].id)
                barrier.wait(timeout=10)
                return create_lifecycle_request(
                    group_id=self.group.id,
                    requesting_user=worker_user,
                    operation=GroupLifecycleRequest.Operation.ARCHIVE,
                )
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            expiration_future = executor.submit(expire_from_worker)
            creation_future = executor.submit(create_from_worker)
            expiration = expiration_future.result()
            creation = creation_future.result()

        self.assertFalse(expiration.expired)
        self.assertTrue(expiration.not_expired)
        self.assertFalse(creation.created)
        self.assertEqual(creation.request.pk, initial.request.pk)
        self.assertEqual(
            GroupLifecycleRequest.objects.filter(
                group=self.group,
                status=GroupLifecycleRequest.Status.PENDING,
            ).count(),
            1,
        )
        self.assertEqual(GroupLifecycleApproval.objects.count(), 3)

    def test_concurrent_request_creation_and_membership_exit_serialize_on_group(self):
        barrier = Barrier(2)

        def create_from_worker():
            close_old_connections()
            try:
                worker_user = User.objects.get(pk=self.users[0].id)
                barrier.wait(timeout=10)
                return create_lifecycle_request(
                    group_id=self.group.id,
                    requesting_user=worker_user,
                    operation=GroupLifecycleRequest.Operation.ARCHIVE,
                )
            finally:
                close_old_connections()

        def exit_from_worker():
            close_old_connections()
            try:
                worker_user = User.objects.get(pk=self.users[1].id)
                barrier.wait(timeout=10)
                return leave_group(worker_user, self.group.id)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            creation_future = executor.submit(create_from_worker)
            exit_future = executor.submit(exit_from_worker)
            creation = creation_future.result()
            exit_result = exit_future.result()

        self.assertTrue(creation.created)
        self.assertEqual(exit_result.status, GroupLeaveStatus.EXITED)
        request = GroupLifecycleRequest.objects.get(group=self.group)
        approvals = list(
            GroupLifecycleApproval.objects
            .filter(request=request)
            .select_related('membership')
        )
        expected_approval_count = (
            3 if request.created_at <= exit_result.membership.exited_at else 2
        )
        self.assertEqual(len(approvals), expected_approval_count)
        self.assertTrue(all(approval.membership.group_id == self.group.id for approval in approvals))

    def test_simultaneous_final_approvals_execute_exactly_once(self):
        request = create_lifecycle_request(
            group_id=self.group.id,
            requesting_user=self.users[0],
            operation=GroupLifecycleRequest.Operation.ARCHIVE,
        ).request
        barrier = Barrier(2)

        def approve_from_worker(user_id):
            close_old_connections()
            try:
                worker_user = User.objects.get(pk=user_id)
                barrier.wait(timeout=10)
                result = submit_lifecycle_approval(self.group.id, request.id, worker_user)
                return result.executed, None
            except LifecycleRequestError as exc:
                return False, exc.reason
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(
                approve_from_worker,
                [self.users[1].id, self.users[2].id],
            ))

        self.assertEqual(sum(executed for executed, _ in results), 1)
        self.assertEqual(
            {reason for _, reason in results if reason is not None},
            set(),
        )
        request.refresh_from_db()
        self.group.refresh_from_db()
        self.assertEqual(request.status, GroupLifecycleRequest.Status.EXECUTED)
        self.assertEqual(self.group.status, Group.Status.ARCHIVED)
        self.assertEqual(
            GroupLifecycleRequest.objects.filter(
                group=self.group,
                status=GroupLifecycleRequest.Status.EXECUTED,
            ).count(),
            1,
        )

    def test_approval_and_rejection_serialize_with_rejection_preventing_execution(self):
        request = create_lifecycle_request(
            group_id=self.group.id,
            requesting_user=self.users[0],
            operation=GroupLifecycleRequest.Operation.ARCHIVE,
        ).request
        barrier = Barrier(2)

        def decide_from_worker(user_id, decision):
            close_old_connections()
            try:
                worker_user = User.objects.get(pk=user_id)
                barrier.wait(timeout=10)
                if decision == 'approve':
                    result = submit_lifecycle_approval(self.group.id, request.id, worker_user)
                else:
                    result = reject_lifecycle_request(self.group.id, request.id, worker_user)
                return 'ok', result.request.status
            except LifecycleRequestError as exc:
                return 'error', exc.reason
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(
                lambda args: decide_from_worker(*args),
                [(self.users[1].id, 'approve'), (self.users[2].id, 'reject')],
            ))

        request.refresh_from_db()
        self.group.refresh_from_db()
        self.assertEqual(request.status, GroupLifecycleRequest.Status.REJECTED)
        self.assertEqual(self.group.status, Group.Status.ACTIVE)
        self.assertIn(
            ('ok', GroupLifecycleRequest.Status.REJECTED),
            results,
        )

    def test_approval_and_membership_exit_cancel_pending_request_atomically(self):
        request = create_lifecycle_request(
            group_id=self.group.id,
            requesting_user=self.users[0],
            operation=GroupLifecycleRequest.Operation.ARCHIVE,
        ).request
        barrier = Barrier(2)

        def approve_from_worker():
            close_old_connections()
            try:
                worker_user = User.objects.get(pk=self.users[1].id)
                barrier.wait(timeout=10)
                return submit_lifecycle_approval(self.group.id, request.id, worker_user)
            except LifecycleRequestError as exc:
                return exc
            finally:
                close_old_connections()

        def exit_from_worker():
            close_old_connections()
            try:
                worker_user = User.objects.get(pk=self.users[2].id)
                barrier.wait(timeout=10)
                return leave_group(worker_user, self.group.id)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            approval_future = executor.submit(approve_from_worker)
            exit_future = executor.submit(exit_from_worker)
            approval_result = approval_future.result()
            exit_result = exit_future.result()

        self.assertEqual(exit_result.status, GroupLeaveStatus.EXITED)
        request.refresh_from_db()
        self.group.refresh_from_db()
        self.assertEqual(request.status, GroupLifecycleRequest.Status.CANCELLED)
        self.assertEqual(request.resolution_reason, 'membership_exit')
        self.assertEqual(self.group.status, Group.Status.ACTIVE)
        self.assertFalse(
            isinstance(approval_result, LifecycleDecisionResult)
            and approval_result.executed
        )

    def test_archive_execution_and_payment_confirmation_serialize_on_group(self):
        self.group.first_payer = self.users[0]
        self.group.save()
        initialize_group_rotation(self.group)
        request = create_lifecycle_request(
            group_id=self.group.id,
            requesting_user=self.users[0],
            operation=GroupLifecycleRequest.Operation.ARCHIVE,
        ).request
        submit_lifecycle_approval(self.group.id, request.id, self.users[1])
        payment_request = normalize_payment_request({
            'amount': '25.00',
            'idempotency_key': 'archive-payment-race',
            'expected_rotation_version': 1,
        })
        barrier = Barrier(2)

        def execute_from_worker():
            close_old_connections()
            try:
                worker_user = User.objects.get(pk=self.users[2].id)
                barrier.wait(timeout=10)
                return submit_lifecycle_approval(self.group.id, request.id, worker_user)
            except LifecycleRequestError as exc:
                return exc
            finally:
                close_old_connections()

        def payment_from_worker():
            close_old_connections()
            try:
                worker_user = User.objects.get(pk=self.users[0].id)
                barrier.wait(timeout=10)
                return confirm_payment(worker_user, self.group.id, payment_request)
            except PaymentConfirmationError as exc:
                return exc
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            execution_future = executor.submit(execute_from_worker)
            payment_future = executor.submit(payment_from_worker)
            execution_result = execution_future.result()
            payment_result = payment_future.result()

        request.refresh_from_db()
        self.group.refresh_from_db()
        self.assertEqual(request.status, GroupLifecycleRequest.Status.EXECUTED)
        self.assertEqual(self.group.status, Group.Status.ARCHIVED)
        self.assertTrue(
            isinstance(execution_result, LifecycleDecisionResult)
            and execution_result.executed
        )
        payment_count = Payment.objects.filter(group=self.group).count()
        self.assertIn(payment_count, (0, 1))
        if payment_count:
            self.assertIsInstance(payment_result.payment, Payment)
            rotation = GroupRotation.objects.get(group=self.group)
            self.assertEqual(rotation.version, 2)
        else:
            self.assertIsInstance(payment_result, PaymentConfirmationError)


@skip('The public group-management API was removed; historical records remain supported.')
class LifecycleApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.users = [
            User.objects.create(
                email=f'lifecycle-api-user-{index}@example.com',
                name=f'Lifecycle API User {index}',
            )
            for index in range(3)
        ]
        self.outsider = User.objects.create(
            email='lifecycle-api-outsider@example.com',
            name='Lifecycle API Outsider',
        )
        self.group = self._create_group(self.users)

    def _create_group(self, users, *, archived=False):
        group = Group.objects.create(
            group_key=generate_canonical_group_key([user.id for user in users]),
            created_by=users[0],
            first_payer=users[0],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=group, user=user)
            for user in users
        ])
        initialize_group_rotation(group)
        if archived:
            group.status = Group.Status.ARCHIVED
            group.save()
        return group

    def _authenticate(self, user):
        token = AccessToken.for_user(user)
        token['session_version'] = str(user.auth_session_version)
        self.client.cookies[settings.AUTH_COOKIE_NAME] = str(token)

    def _csrf_token(self):
        return self.client.get('/api/v1/accounts/csrf/').data['data']['csrf_token']

    def _post(self, path, user, *, csrf=True):
        self._authenticate(user)
        headers = {'HTTP_X_CSRFTOKEN': self._csrf_token()} if csrf else {}
        return self.client.post(path, format='json', **headers)

    def _get(self, path, user):
        self._authenticate(user)
        return self.client.get(path)

    def _archive(self, user=None):
        return self._post(
            f'/api/v1/groups/{self.group.id}/archive/',
            user or self.users[0],
        )

    def test_archive_request_creation_duplicate_and_response_projection(self):
        created = self._archive()

        self.assertEqual(created.status_code, 201)
        self.assertTrue(created.data['success'])
        request_data = created.data['data']
        self.assertEqual(request_data['operation'], 'archive')
        self.assertEqual(request_data['status'], 'pending')
        self.assertEqual(request_data['required_approvals'], 3)
        self.assertEqual(request_data['received_approvals'], 1)
        self.assertEqual(request_data['authenticated_user_decision'], 'approved')
        self.assertEqual(request_data['initiator']['display_name'], self.users[0].name)
        self.request_id = request_data['id']

        duplicate = self._archive(self.users[1])
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(duplicate.data['data']['id'], self.request_id)
        self.assertEqual(
            GroupLifecycleRequest.objects.filter(group=self.group).count(),
            1,
        )

    def test_list_detail_filters_pagination_and_gets_are_read_only(self):
        first = self._archive().data['data']
        before = {
            'status': GroupLifecycleRequest.objects.get(pk=first['id']).status,
            'request_count': GroupLifecycleRequest.objects.count(),
            'approval_count': GroupLifecycleApproval.objects.count(),
        }

        with CaptureQueriesContext(connection) as lifecycle_queries:
            listed = self._get(
                f'/api/v1/groups/{self.group.id}/lifecycle-requests/?page_size=1',
                self.users[1],
            )
        self.assertEqual(listed.status_code, 200)
        self.assertLessEqual(len(lifecycle_queries), 8)
        self.assertEqual(listed.data['data']['count'], 1)
        self.assertEqual(len(listed.data['data']['results']), 1)
        self.assertEqual(listed.data['data']['results'][0]['id'], first['id'])

        detailed = self._get(
            f'/api/v1/groups/{self.group.id}/lifecycle-requests/{first["id"]}/',
            self.users[1],
        )
        self.assertEqual(detailed.status_code, 200)
        self.assertEqual(detailed.data['data']['id'], first['id'])
        self.assertEqual(
            detailed.data['data']['authenticated_user_decision'],
            'pending',
        )
        self.assertEqual(
            before,
            {
                'status': GroupLifecycleRequest.objects.get(pk=first['id']).status,
                'request_count': GroupLifecycleRequest.objects.count(),
                'approval_count': GroupLifecycleApproval.objects.count(),
            },
        )

        filtered = self._get(
            f'/api/v1/groups/{self.group.id}/lifecycle-requests/?operation=restore',
            self.users[1],
        )
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.data['data']['count'], 0)

        invalid = self._get(
            f'/api/v1/groups/{self.group.id}/lifecycle-requests/?status=unsupported',
            self.users[1],
        )
        self.assertEqual(invalid.status_code, 400)

    def test_authorization_and_idor_return_not_found(self):
        created = self._archive().data['data']
        request_id = created['id']

        self.assertEqual(
            self._get(
                f'/api/v1/groups/{self.group.id}/lifecycle-requests/',
                self.outsider,
            ).status_code,
            404,
        )
        self.assertEqual(
            self._get(
                f'/api/v1/groups/{self.group.id}/lifecycle-requests/{request_id}/',
                self.outsider,
            ).status_code,
            404,
        )
        other_users = [
            User.objects.create(
                email=f'lifecycle-api-other-{index}@example.com',
                name=f'Lifecycle API Other {index}',
            )
            for index in range(3)
        ]
        other_group = self._create_group(other_users)
        self.assertEqual(
            self._get(
                f'/api/v1/groups/{other_group.id}/lifecycle-requests/{request_id}/',
                other_users[0],
            ).status_code,
            404,
        )

        leave_response = self._post(f'/api/v1/groups/{self.group.id}/leave/', self.users[1])
        self.assertEqual(leave_response.status_code, 200)
        self.assertEqual(
            self._get(
                f'/api/v1/groups/{self.group.id}/lifecycle-requests/',
                self.users[1],
            ).status_code,
            404,
        )

        self.client.cookies.clear()
        unauthenticated = self.client.get(
            f'/api/v1/groups/{self.group.id}/lifecycle-requests/',
        )
        self.assertEqual(unauthenticated.status_code, 401)

    def test_csrf_and_decision_endpoints_are_enforced(self):
        created = self._archive().data['data']
        request_id = created['id']
        missing_csrf = self._post(
            f'/api/v1/groups/{self.group.id}/lifecycle-requests/{request_id}/approve/',
            self.users[1],
            csrf=False,
        )
        self.assertEqual(missing_csrf.status_code, 403)

        approved = self._post(
            f'/api/v1/groups/{self.group.id}/lifecycle-requests/{request_id}/approve/',
            self.users[1],
        )
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.data['data']['status'], 'pending')
        repeated = self._post(
            f'/api/v1/groups/{self.group.id}/lifecycle-requests/{request_id}/approve/',
            self.users[1],
        )
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(
            repeated.data['data']['authenticated_user_decision'],
            'approved',
        )

    def test_unanimous_approval_executes_archive_and_restore_through_api(self):
        archive = self._archive().data['data']
        request_id = archive['id']
        self.assertEqual(
            self._post(
                f'/api/v1/groups/{self.group.id}/lifecycle-requests/{request_id}/approve/',
                self.users[1],
            ).status_code,
            200,
        )
        final = self._post(
            f'/api/v1/groups/{self.group.id}/lifecycle-requests/{request_id}/approve/',
            self.users[2],
        )
        self.assertEqual(final.status_code, 200)
        self.assertEqual(final.data['data']['status'], 'executed')
        self.group.refresh_from_db()
        self.assertEqual(self.group.status, Group.Status.ARCHIVED)

        restore = self._post(f'/api/v1/groups/{self.group.id}/restore/', self.users[0])
        self.assertEqual(restore.status_code, 201)
        restore_id = restore.data['data']['id']
        self.assertEqual(
            self._post(
                f'/api/v1/groups/{self.group.id}/lifecycle-requests/{restore_id}/approve/',
                self.users[1],
            ).status_code,
            200,
        )
        restored = self._post(
            f'/api/v1/groups/{self.group.id}/lifecycle-requests/{restore_id}/approve/',
            self.users[2],
        )
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.data['data']['status'], 'executed')
        self.group.refresh_from_db()
        self.assertEqual(self.group.status, Group.Status.ACTIVE)

    def test_rejection_cancellation_restore_block_and_effective_expiration(self):
        rejected = self._archive().data['data']
        rejection = self._post(
            f'/api/v1/groups/{self.group.id}/lifecycle-requests/{rejected["id"]}/reject/',
            self.users[1],
        )
        self.assertEqual(rejection.status_code, 200)
        self.assertEqual(rejection.data['data']['status'], 'rejected')

        cancelled = self._archive().data['data']
        forbidden_cancel = self._post(
            f'/api/v1/groups/{self.group.id}/lifecycle-requests/{cancelled["id"]}/cancel/',
            self.users[1],
        )
        self.assertEqual(forbidden_cancel.status_code, 403)
        cancelled_response = self._post(
            f'/api/v1/groups/{self.group.id}/lifecycle-requests/{cancelled["id"]}/cancel/',
            self.users[0],
        )
        self.assertEqual(cancelled_response.status_code, 200)
        self.assertEqual(cancelled_response.data['data']['status'], 'cancelled')

        stale = self._archive().data['data']
        request = GroupLifecycleRequest.objects.get(pk=stale['id'])
        with patch('apps.groups.views.timezone.now', return_value=request.expires_at):
            stale_list = self._get(
                f'/api/v1/groups/{self.group.id}/lifecycle-requests/?status=expired',
                self.users[0],
            )
        self.assertEqual(stale_list.status_code, 200)
        self.assertEqual(stale_list.data['data']['count'], 1)
        self.assertEqual(stale_list.data['data']['results'][0]['status'], 'expired')
        request.refresh_from_db()
        self.assertEqual(request.status, GroupLifecycleRequest.Status.PENDING)


class GroupListingApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create(
            email='group-list-user@example.com',
            name='Group List User',
        )
        self.friends = [
            User.objects.create(
                email=f'group-list-friend-{index}@example.com',
                name=f'Group List Friend {index}',
            )
            for index in range(1, 8)
        ]
        self.outsider = User.objects.create(
            email='group-list-outsider@example.com',
            name='Group List Outsider',
        )

    def _authenticate(self):
        token = AccessToken.for_user(self.user)
        token['session_version'] = str(self.user.auth_session_version)
        self.client.cookies[settings.AUTH_COOKIE_NAME] = str(token)

    def _get(self, query=''):
        self._authenticate()
        return self.client.get(f'/api/v1/groups/{query}')

    def _create_group(
        self,
        friends,
        *,
        status=Group.Status.ACTIVE,
        initialize=True,
        name=None,
    ):
        participants = [self.user, *friends]
        group = Group.objects.create(
            group_key=generate_canonical_group_key(
                [participant.id for participant in participants]
            ),
            created_by=self.user,
            first_payer=self.user,
            status=status,
            name=name,
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=group, user=participant)
            for participant in participants
        ])
        if initialize:
            initialize_group_rotation(group)
        return group

    def test_requires_authentication_and_returns_empty_for_no_groups(self):
        unauthenticated = self.client.get('/api/v1/groups/')
        self.assertEqual(unauthenticated.status_code, 401)
        self.assertFalse(unauthenticated.data['success'])

        response = self._get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['count'], 0)
        self.assertEqual(response.data['data']['results'], [])

    def test_only_active_membership_groups_are_visible(self):
        operational = self._create_group([self.friends[0]], name='Operational')
        archived = self._create_group([self.friends[1]], status=Group.Status.ARCHIVED)
        blocked = self._create_group([self.friends[2], self.friends[3]])
        exited_only = self._create_group([self.friends[4]])
        unrelated = Group.objects.create(
            group_key=generate_canonical_group_key([self.outsider.id, self.friends[5].id]),
            created_by=self.outsider,
            first_payer=self.outsider,
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=unrelated, user=self.outsider),
            GroupMembership(group=unrelated, user=self.friends[5]),
        ])
        initialize_group_rotation(unrelated)

        GroupMembership.objects.filter(
            group=blocked,
            user=self.friends[2],
        ).update(status=GroupMembership.Status.EXITED, exited_at=timezone.now())
        GroupMembership.objects.filter(
            group=exited_only,
            user=self.user,
        ).update(status=GroupMembership.Status.EXITED, exited_at=timezone.now())
        exited_payment = Payment.objects.create(
            group=exited_only,
            payer_membership=GroupMembership.objects.get(
                group=exited_only,
                user=self.user,
            ),
            amount=Decimal('25.00'),
            idempotency_key='exited-history-only',
            rotation_version_before=1,
            rotation_version_after=2,
        )
        PaymentParticipantSnapshot.objects.create(
            payment=exited_payment,
            membership=GroupMembership.objects.get(
                group=exited_only,
                user=self.user,
            ),
            user_id_snapshot=self.user.id,
            display_name_snapshot=self.user.name,
            rotation_position=0,
        )

        response = self._get()

        self.assertEqual(response.status_code, 200)
        ids = {item['id'] for item in response.data['data']['results']}
        self.assertEqual(ids, {str(operational.id), str(archived.id), str(blocked.id)})
        self.assertNotIn(str(exited_only.id), ids)
        self.assertNotIn(str(unrelated.id), ids)

        blocked_data = next(
            item for item in response.data['data']['results']
            if item['id'] == str(blocked.id)
        )
        self.assertFalse(blocked_data['operational'])
        self.assertEqual(
            blocked_data['operational_blocked_reason'],
            'permanently_exited_membership',
        )
        self.assertIsNone(blocked_data['current_payer'])
        self.assertIsNone(blocked_data['next_payer'])
        self.assertIsNotNone(blocked_data['historical_current_payer'])

    def test_summary_exposes_name_rotation_and_duplicate_free_payment_statistics(self):
        group = self._create_group(
            [self.friends[0], self.friends[1]],
            name='  Chai Circle  ',
        )
        rotation = GroupRotation.objects.get(group=group)
        payer_membership = GroupMembership.objects.get(
            group=group,
            user_id=rotation.current_membership.user_id,
        )
        payment_time = timezone.now()
        Payment.objects.bulk_create([
            Payment(
                group=group,
                payer_membership=payer_membership,
                amount=Decimal('120.00'),
                currency='INR',
                status=Payment.Status.CONFIRMED,
                idempotency_key='listing-statistics-1',
                rotation_version_before=1,
                rotation_version_after=2,
                created_at=payment_time,
            ),
            Payment(
                group=group,
                payer_membership=payer_membership,
                amount=Decimal('80.50'),
                currency='INR',
                status=Payment.Status.CONFIRMED,
                idempotency_key='listing-statistics-2',
                rotation_version_before=2,
                rotation_version_after=3,
                created_at=payment_time,
            ),
        ])

        response = self._get()

        self.assertEqual(response.status_code, 200)
        data = response.data['data']['results'][0]
        self.assertEqual(data['id'], str(group.id))
        self.assertEqual(data['name'], 'Chai Circle')
        self.assertEqual(data['participant_count'], 3)
        self.assertEqual(data['active_participant_count'], 3)
        self.assertEqual(data['confirmed_payment_count'], 2)
        self.assertEqual(data['total_recorded_spending'], '200.50')
        self.assertEqual(data['currency'], 'INR')
        self.assertTrue(data['operational'])
        self.assertIsNotNone(data['current_payer'])
        self.assertIsNotNone(data['next_payer'])
        self.assertIsNone(data['historical_current_payer'])
        self.assertEqual(data['rotation_version'], 1)
        self.assertNotIn('group_key', str(data))
        self.assertNotIn('email', str(data))
        self.assertGreaterEqual(
            datetime.fromisoformat(data['last_activity_at'].replace('Z', '+00:00')),
            payment_time,
        )

    def test_filters_validate_and_apply_before_pagination(self):
        active = self._create_group([self.friends[0]])
        archived = self._create_group([self.friends[1]], status=Group.Status.ARCHIVED)
        blocked = self._create_group([self.friends[2], self.friends[3]])
        GroupMembership.objects.filter(
            group=blocked,
            user=self.friends[2],
        ).update(status=GroupMembership.Status.EXITED, exited_at=timezone.now())

        active_response = self._get('?status=active')
        self.assertEqual(
            {item['id'] for item in active_response.data['data']['results']},
            {str(active.id), str(blocked.id)},
        )
        archived_response = self._get('?status=archived')
        self.assertEqual(archived_response.data['data']['count'], 1)
        self.assertEqual(
            archived_response.data['data']['results'][0]['id'],
            str(archived.id),
        )

        operational_response = self._get('?operational=true&page_size=1')
        self.assertEqual(operational_response.data['data']['count'], 1)
        self.assertEqual(
            operational_response.data['data']['results'][0]['id'],
            str(active.id),
        )
        blocked_response = self._get('?operational=false')
        self.assertEqual(blocked_response.data['data']['count'], 2)
        combined_response = self._get('?status=archived&operational=false')
        self.assertEqual(combined_response.data['data']['count'], 1)

        for query_parameter in ('?status=invalid', '?operational=maybe'):
            invalid = self._get(query_parameter)
            self.assertEqual(invalid.status_code, 400)
            self.assertFalse(invalid.data['success'])
            self.assertEqual(invalid.data['error']['code'], 'validation_error')

    def test_pagination_ordering_and_page_size_are_deterministic(self):
        groups = [
            self._create_group([self.friends[index]])
            for index in range(3)
        ]
        timestamp = timezone.now()
        group_ids = [str(group.id) for group in groups]
        placeholders = ', '.join(['%s'] * len(group_ids))
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE {connection.ops.quote_name(Group._meta.db_table)} '
                f'SET created_at = %s WHERE id IN ({placeholders})',
                [timestamp, *group_ids],
            )

        first_page = self._get('?page=1&page_size=2')
        second_page = self._get('?page=2&page_size=2')
        returned_ids = [
            item['id'] for item in first_page.data['data']['results']
        ] + [
            item['id'] for item in second_page.data['data']['results']
        ]
        self.assertEqual(first_page.data['data']['count'], 3)
        self.assertEqual(len(first_page.data['data']['results']), 2)
        self.assertEqual(len(second_page.data['data']['results']), 1)
        self.assertEqual(returned_ids, sorted(returned_ids, reverse=True))
        self.assertIsNotNone(first_page.data['data']['next'])
        self.assertIsNone(first_page.data['data']['previous'])
        self.assertIsNotNone(second_page.data['data']['previous'])

        capped = self._get('?page_size=100')
        self.assertLessEqual(len(capped.data['data']['results']), 50)

    def test_corrupt_rotation_is_non_operational_without_exposing_payer_state(self):
        group = self._create_group([self.friends[0], self.friends[1]])
        rotation = GroupRotation.objects.get(group=group)
        member = RotationMember.objects.filter(rotation=rotation).order_by('position').first()
        with connection.cursor() as cursor:
            cursor.execute(
                f'DELETE FROM {connection.ops.quote_name(RotationMember._meta.db_table)} '
                'WHERE id = %s',
                [str(member.id)],
            )

        response = self._get()

        self.assertEqual(response.status_code, 200)
        data = response.data['data']['results'][0]
        self.assertFalse(data['operational'])
        self.assertEqual(data['operational_blocked_reason'], 'rotation_integrity')
        self.assertIsNone(data['current_payer'])
        self.assertIsNone(data['next_payer'])
        self.assertIsNone(data['historical_current_payer'])

    def test_listing_is_read_only_and_query_count_is_bounded(self):
        self._create_group([self.friends[0]])
        before = {
            'groups': Group.objects.count(),
            'memberships': GroupMembership.objects.count(),
            'rotations': GroupRotation.objects.count(),
            'rotation_members': RotationMember.objects.count(),
            'payments': Payment.objects.count(),
        }
        self._authenticate()
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get('/api/v1/groups/')

        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 8)
        self.assertEqual(
            before,
            {
                'groups': Group.objects.count(),
                'memberships': GroupMembership.objects.count(),
                'rotations': GroupRotation.objects.count(),
                'rotation_members': RotationMember.objects.count(),
                'payments': Payment.objects.count(),
            },
        )

        for friend in self.friends[1:4]:
            self._create_group([friend])
        with CaptureQueriesContext(connection) as more_group_queries:
            more_groups_response = self.client.get('/api/v1/groups/')

        self.assertEqual(more_groups_response.status_code, 200)
        self.assertLessEqual(len(more_group_queries), 8)
        self.assertEqual(len(more_group_queries), len(queries))


class GroupDetailsApiTests(GroupListingApiTests):
    def _details(self, group_id):
        self._authenticate()
        return self.client.get(f'/api/v1/groups/{group_id}/')

    def _create_payment_history(self, group, count=6):
        rotation = GroupRotation.objects.get(group=group)
        rotation_members = list(
            RotationMember.objects
            .select_related('membership__user')
            .filter(rotation=rotation)
            .order_by('position', 'id')
        )
        memberships = {
            member.membership.user_id: member.membership
            for member in rotation_members
        }
        version_offset = Payment.objects.filter(group=group).count()
        base_time = timezone.now() - timedelta(minutes=count)
        payments = []
        for index in range(count):
            payer = self.user if index % 3 == 0 else self.friends[0]
            payments.append(Payment(
                group=group,
                payer_membership=memberships[payer.id],
                amount=Decimal('10.00'),
                currency='INR',
                status=Payment.Status.CONFIRMED,
                idempotency_key=f'details-payment-{count}-{index}',
                rotation_version_before=version_offset + index + 1,
                rotation_version_after=version_offset + index + 2,
                created_at=base_time + timedelta(minutes=index),
            ))
        Payment.objects.bulk_create(payments)
        snapshots = []
        for payment in payments:
            for member in rotation_members:
                snapshots.append(PaymentParticipantSnapshot(
                    payment=payment,
                    membership=member.membership,
                    user_id_snapshot=member.membership.user_id,
                    display_name_snapshot=member.membership.user.name,
                    rotation_position=member.position,
                ))
        PaymentParticipantSnapshot.objects.bulk_create(snapshots)
        return payments

    def test_requires_authentication_and_hides_nonmember_and_invalid_groups(self):
        group = self._create_group([self.friends[0]])
        response = self.client.get(f'/api/v1/groups/{group.id}/')
        self.assertEqual(response.status_code, 401)

        unrelated = Group.objects.create(
            group_key=generate_canonical_group_key([
                self.outsider.id,
                self.friends[1].id,
            ]),
            created_by=self.outsider,
            first_payer=self.outsider,
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=unrelated, user=self.outsider),
            GroupMembership(group=unrelated, user=self.friends[1]),
        ])
        initialize_group_rotation(unrelated)

        self.assertEqual(self._details(unrelated.id).status_code, 404)
        self.assertEqual(self._details(uuid.uuid4()).status_code, 404)
        self.assertEqual(self._details('not-a-uuid').status_code, 404)

        exited = GroupMembership.objects.get(group=group, user=self.user)
        exited.status = GroupMembership.Status.EXITED
        exited.save()
        self.assertEqual(self._details(group.id).status_code, 404)

    def test_operational_details_include_members_rotation_statistics_and_recent_snapshots(self):
        group = self._create_group(
            [self.friends[0], self.friends[1]],
            name='  Library Friends  ',
        )
        payments = self._create_payment_history(group)
        original_user_name = self.user.name
        original_friend_name = self.friends[0].name
        self.user.name = 'Current Profile Name'
        self.user.save()
        self.friends[0].name = 'Updated Friend Profile Name'
        self.friends[0].save()

        response = self._details(group.id)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['success'])
        data = response.data['data']
        self.assertEqual(data['id'], str(group.id))
        self.assertEqual(data['name'], 'Library Friends')
        self.assertEqual(data['original_participant_count'], 3)
        self.assertEqual(data['active_participant_count'], 3)
        self.assertTrue(data['operational'])
        self.assertEqual(data['rotation']['status'], 'initialized')
        self.assertEqual(len(data['rotation']['data']['members']), 3)
        self.assertEqual(data['rotation']['data']['version'], 1)
        self.assertIsNotNone(data['rotation']['data']['first_payer'])
        self.assertIsNotNone(data['rotation']['data']['next_payer'])
        self.assertEqual(data['statistics']['confirmed_payment_count'], 6)
        self.assertEqual(data['statistics']['total_recorded_spending'], '60.00')
        self.assertEqual(data['statistics']['total_personally_paid'], '20.00')
        self.assertEqual(data['statistics']['currency'], 'INR')
        self.assertEqual(len(data['recent_transactions']), 5)
        self.assertEqual(
            data['recent_transactions'][0]['id'],
            str(payments[-1].id),
        )
        self.assertEqual(
            data['recent_transactions'][-1]['id'],
            str(payments[1].id),
        )
        user_payment = next(
            item for item in data['recent_transactions']
            if item['id'] == str(payments[3].id)
        )
        self.assertEqual(
            user_payment['payer']['display_name'],
            original_user_name,
        )
        self.assertIn(
            original_friend_name,
            [
                participant['display_name']
                for participant in data['recent_transactions'][0]['participants']
            ],
        )
        self.assertNotIn(
            'Updated Friend Profile Name',
            str(data['recent_transactions']),
        )
        self.assertEqual(len(data['members']), 3)
        self.assertTrue(all('joined_at' in member for member in data['members']))
        self.assertNotIn('email', str(data))
        self.assertNotIn('group_key', str(data))
        self.assertTrue(data['available_actions']['confirm_payment']['enabled'])
        self.assertTrue(data['available_actions']['archive_group']['enabled'])
        self.assertFalse(data['available_actions']['restore_group']['enabled'])
        self.assertEqual(
            data['links']['confirm_payment'],
            f'/api/v1/groups/{group.id}/sessions/',
        )

    def test_unnamed_group_and_empty_history_use_safe_zero_values(self):
        group = self._create_group([self.friends[0]])

        response = self._details(group.id)

        self.assertEqual(response.status_code, 200)
        data = response.data['data']
        self.assertIsNone(data['name'])
        self.assertEqual(data['original_participant_count'], 2)
        self.assertEqual(data['active_participant_count'], 2)
        self.assertEqual(data['statistics']['confirmed_payment_count'], 0)
        self.assertEqual(data['statistics']['total_recorded_spending'], '0.00')
        self.assertEqual(data['statistics']['total_personally_paid'], '0.00')
        self.assertEqual(data['recent_transactions'], [])
        self.assertIsNotNone(data['created_at'])
        self.assertIsNotNone(data['last_activity_at'])

    def test_available_actions_disable_confirmation_for_noncurrent_and_blocked_groups(self):
        group = self._create_group([self.friends[0], self.friends[1]])
        rotation = GroupRotation.objects.get(group=group)
        rotation.current_membership = GroupMembership.objects.get(
            group=group,
            user=self.friends[0],
        )
        rotation.save(update_fields=('current_membership', 'updated_at'))

        noncurrent = self._details(group.id)
        self.assertEqual(noncurrent.status_code, 200)
        self.assertFalse(noncurrent.data['data']['available_actions']['confirm_payment']['enabled'])
        self.assertEqual(
            noncurrent.data['data']['available_actions']['confirm_payment']['reason'],
            'not_current_payer',
        )

        blocked = self._create_group([self.friends[2], self.friends[3]])
        exited = GroupMembership.objects.get(group=blocked, user=self.friends[2])
        exited.status = GroupMembership.Status.EXITED
        exited.save()
        blocked_response = self._details(blocked.id)
        blocked_data = blocked_response.data['data']
        self.assertFalse(blocked_data['operational'])
        self.assertEqual(
            blocked_data['operational_blocked_reason'],
            'permanently_exited_membership',
        )
        self.assertIsNone(blocked_data['rotation']['data']['operational_current_payer'])
        self.assertIsNone(blocked_data['rotation']['data']['next_payer'])
        self.assertFalse(blocked_data['available_actions']['confirm_payment']['enabled'])

    def test_archived_uninitialized_and_corrupt_groups_are_safe_read_projections(self):
        archived = self._create_group([self.friends[0]], status=Group.Status.ARCHIVED)
        archived_response = self._details(archived.id)
        archived_data = archived_response.data['data']
        self.assertEqual(archived_response.status_code, 200)
        self.assertFalse(archived_data['operational'])
        self.assertEqual(archived_data['operational_blocked_reason'], 'archived_group')
        self.assertIsNone(archived_data['rotation']['data']['operational_current_payer'])
        self.assertIsNone(archived_data['rotation']['data']['next_payer'])
        self.assertIsNotNone(archived_data['rotation']['data']['historical_current_payer'])

        uninitialized = self._create_group(
            [self.friends[1], self.friends[2]],
            initialize=False,
        )
        uninitialized_data = self._details(uninitialized.id).data['data']
        self.assertFalse(uninitialized_data['operational'])
        self.assertEqual(
            uninitialized_data['operational_blocked_reason'],
            'rotation_uninitialized',
        )
        self.assertEqual(uninitialized_data['rotation']['status'], 'uninitialized')

        corrupt = self._create_group([self.friends[3], self.friends[4]])
        rotation = GroupRotation.objects.get(group=corrupt)
        member = RotationMember.objects.filter(rotation=rotation).first()
        with connection.cursor() as cursor:
            cursor.execute(
                f'DELETE FROM {connection.ops.quote_name(RotationMember._meta.db_table)} '
                'WHERE id = %s',
                [str(member.id)],
            )
        corrupt_data = self._details(corrupt.id).data['data']
        self.assertFalse(corrupt_data['operational'])
        self.assertEqual(corrupt_data['rotation']['status'], 'integrity_error')
        self.assertIsNone(corrupt_data['rotation']['data'])
        self.assertFalse(corrupt_data['available_actions']['confirm_payment']['enabled'])

    def test_exited_historical_participant_cannot_retrieve_group_details(self):
        group = self._create_group([self.friends[0]])
        rotation = GroupRotation.objects.get(group=group)
        membership = GroupMembership.objects.get(group=group, user=self.user)
        payment = Payment.objects.create(
            group=group,
            payer_membership=membership,
            amount=Decimal('20.00'),
            idempotency_key='details-exited-history',
            rotation_version_before=1,
            rotation_version_after=2,
        )
        PaymentParticipantSnapshot.objects.create(
            payment=payment,
            membership=membership,
            user_id_snapshot=self.user.id,
            display_name_snapshot=self.user.name,
            rotation_position=0,
        )
        membership.status = GroupMembership.Status.EXITED
        membership.save()

        self.assertEqual(self._details(group.id).status_code, 404)

    def test_details_are_read_only_and_query_count_is_bounded(self):
        group = self._create_group([self.friends[0], self.friends[1]])
        self._create_payment_history(group, count=1)
        before = {
            'groups': Group.objects.count(),
            'memberships': GroupMembership.objects.count(),
            'rotations': GroupRotation.objects.count(),
            'rotation_members': RotationMember.objects.count(),
            'payments': Payment.objects.count(),
            'snapshots': PaymentParticipantSnapshot.objects.count(),
        }
        self._authenticate()
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(f'/api/v1/groups/{group.id}/')
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 8)
        self.assertEqual(
            before,
            {
                'groups': Group.objects.count(),
                'memberships': GroupMembership.objects.count(),
                'rotations': GroupRotation.objects.count(),
                'rotation_members': RotationMember.objects.count(),
                'payments': Payment.objects.count(),
                'snapshots': PaymentParticipantSnapshot.objects.count(),
            },
        )

        self._create_payment_history(group, count=10)
        before_second = {
            'groups': Group.objects.count(),
            'memberships': GroupMembership.objects.count(),
            'rotations': GroupRotation.objects.count(),
            'rotation_members': RotationMember.objects.count(),
            'payments': Payment.objects.count(),
            'snapshots': PaymentParticipantSnapshot.objects.count(),
        }
        with CaptureQueriesContext(connection) as more_payment_queries:
            more_response = self.client.get(f'/api/v1/groups/{group.id}/')
        self.assertEqual(more_response.status_code, 200)
        self.assertLessEqual(len(more_payment_queries), 8)
        self.assertEqual(len(more_payment_queries), len(queries))
        self.assertEqual(
            before_second,
            {
                'groups': Group.objects.count(),
                'memberships': GroupMembership.objects.count(),
                'rotations': GroupRotation.objects.count(),
                'rotation_members': RotationMember.objects.count(),
                'payments': Payment.objects.count(),
                'snapshots': PaymentParticipantSnapshot.objects.count(),
            },
        )


class GroupLifecycleModelTests(TestCase):
    def setUp(self):
        self.users = [
            User.objects.create(
                email=f'lifecycle-model-{index}@example.com',
                name=f'Lifecycle Model User {index}',
            )
            for index in range(1, 5)
        ]
        self.group = Group.objects.create(
            group_key=generate_canonical_group_key(
                [user.id for user in self.users[:2]],
            ),
            created_by=self.users[0],
            first_payer=self.users[0],
        )
        self.other_group = Group.objects.create(
            group_key=generate_canonical_group_key(
                [user.id for user in self.users[2:]],
            ),
            created_by=self.users[2],
            first_payer=self.users[2],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=self.group, user=user)
            for user in self.users[:2]
        ] + [
            GroupMembership(group=self.other_group, user=user)
            for user in self.users[2:]
        ])
        self.memberships = {
            membership.user_id: membership
            for membership in GroupMembership.objects.filter(
                group__in=(self.group, self.other_group),
            )
        }

    def _request(self, **overrides):
        values = {
            'group': self.group,
            'requested_by_membership': self.memberships[self.users[0].id],
            'operation': GroupLifecycleRequest.Operation.ARCHIVE,
            'expires_at': timezone.now() + timedelta(hours=24),
        }
        values.update(overrides)
        return GroupLifecycleRequest.objects.create(**values)

    def _approval(self, request, membership=None, **overrides):
        membership = membership or self.memberships[self.users[0].id]
        values = {
            'request': request,
            'membership': membership,
            'user_id_snapshot': membership.user_id,
            'display_name_snapshot': membership.user.name,
        }
        values.update(overrides)
        return GroupLifecycleApproval.objects.create(**values)

    def test_request_has_uuid_identity_and_valid_operation_values(self):
        request = self._request(operation=GroupLifecycleRequest.Operation.RESTORE)

        self.assertIsInstance(request.id, uuid.UUID)
        self.assertEqual(request.operation, 'restore')
        self.assertEqual(request.status, 'pending')
        self.assertGreater(request.expires_at, request.created_at)
        self.assertIsNone(request.resolved_at)
        self.assertIsNone(request.executed_at)

    def test_request_status_timestamp_combinations_are_validated(self):
        expires_at = timezone.now() + timedelta(hours=24)
        invalid_pending = GroupLifecycleRequest(
            group=self.group,
            requested_by_membership=self.memberships[self.users[0].id],
            operation='archive',
            status='pending',
            expires_at=expires_at,
            resolved_at=timezone.now(),
        )
        with self.assertRaises(ValidationError):
            invalid_pending.full_clean()

        invalid_terminal = GroupLifecycleRequest(
            group=self.group,
            requested_by_membership=self.memberships[self.users[0].id],
            operation='archive',
            status='rejected',
            expires_at=expires_at,
        )
        with self.assertRaises(ValidationError):
            invalid_terminal.full_clean()

        created_at = timezone.now()
        invalid_database_row = GroupLifecycleRequest(
            group=self.group,
            requested_by_membership=self.memberships[self.users[0].id],
            operation='archive',
            status='pending',
            created_at=created_at,
            expires_at=created_at - timedelta(seconds=1),
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GroupLifecycleRequest.objects.bulk_create([invalid_database_row])

    def test_only_one_pending_request_per_group_but_groups_are_independent(self):
        first = self._request()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GroupLifecycleRequest.objects.bulk_create([
                    GroupLifecycleRequest(
                        group=self.group,
                        requested_by_membership=self.memberships[self.users[0].id],
                        operation='restore',
                        expires_at=timezone.now() + timedelta(hours=24),
                    )
                ])

        other = GroupLifecycleRequest.objects.create(
            group=self.other_group,
            requested_by_membership=self.memberships[self.users[2].id],
            operation='archive',
            expires_at=timezone.now() + timedelta(hours=24),
        )
        self.assertNotEqual(first.group_id, other.group_id)

        first.status = GroupLifecycleRequest.Status.REJECTED
        first.resolved_at = timezone.now()
        first.resolution_reason = 'rejected_for_test'
        first.save()
        replacement = self._request()
        self.assertNotEqual(first.id, replacement.id)

    def test_request_identity_is_immutable_and_terminal_state_is_not_rewritten(self):
        request = self._request()
        original_created_at = request.created_at
        original_expires_at = request.expires_at

        request.group = self.other_group
        with self.assertRaises(ValidationError):
            request.save()
        request.refresh_from_db()
        request.expires_at = original_expires_at - timedelta(hours=1)
        with self.assertRaises(ValidationError):
            request.save()
        request.refresh_from_db()

        request.status = GroupLifecycleRequest.Status.REJECTED
        request.resolved_at = timezone.now()
        request.resolution_reason = 'rejected_for_test'
        request.save()
        request.status = GroupLifecycleRequest.Status.PENDING
        with self.assertRaises(ValidationError):
            request.save()
        request.refresh_from_db()
        self.assertEqual(request.created_at, original_created_at)

    def test_approval_snapshot_cross_table_and_decision_rules(self):
        request = self._request()
        approval = self._approval(request)
        self.assertEqual(approval.user_id_snapshot, self.users[0].id)
        self.assertEqual(approval.display_name_snapshot, self.users[0].name)

        self.users[0].name = 'Changed Current Name'
        self.users[0].save()
        approval.refresh_from_db()
        self.assertEqual(approval.display_name_snapshot, 'Lifecycle Model User 1')

        duplicate = GroupLifecycleApproval(
            request=request,
            membership=approval.membership,
            user_id_snapshot=approval.user_id_snapshot,
            display_name_snapshot=approval.display_name_snapshot,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GroupLifecycleApproval.objects.bulk_create([duplicate])

        approval.decision = GroupLifecycleApproval.Decision.APPROVED
        approval.decided_at = timezone.now()
        approval.save()
        approval.display_name_snapshot = 'Rewritten Name'
        with self.assertRaises(ValidationError):
            approval.save()

    def test_cross_group_and_snapshot_identity_validation(self):
        request = self._request()
        other_membership = self.memberships[self.users[2].id]
        cross_group = GroupLifecycleApproval(
            request=request,
            membership=other_membership,
            user_id_snapshot=other_membership.user_id,
            display_name_snapshot=other_membership.user.name,
        )
        with self.assertRaises(ValidationError):
            cross_group.full_clean()

        mismatched_snapshot = GroupLifecycleApproval(
            request=request,
            membership=self.memberships[self.users[0].id],
            user_id_snapshot=self.users[1].id,
            display_name_snapshot=self.users[1].name,
        )
        with self.assertRaises(ValidationError):
            mismatched_snapshot.full_clean()

    def test_lifecycle_records_protect_delete_and_bulk_mutation_paths(self):
        request = self._request()
        approval = self._approval(request)

        with self.assertRaises(ValidationError):
            request.delete()
        with self.assertRaises(ValidationError):
            GroupLifecycleRequest.objects.filter(pk=request.pk).delete()
        with self.assertRaises(ValidationError):
            GroupLifecycleRequest.objects.filter(pk=request.pk).update(status='expired')
        with self.assertRaises(ValidationError):
            GroupLifecycleRequest.objects.bulk_update([request], ['resolution_reason'])
        with self.assertRaises(ValidationError):
            approval.delete()
        with self.assertRaises(ValidationError):
            GroupLifecycleApproval.objects.filter(pk=approval.pk).delete()

    def test_lifecycle_admin_is_read_only(self):
        request_admin = GroupLifecycleRequestAdmin(GroupLifecycleRequest, admin.site)
        approval_admin = GroupLifecycleApprovalAdmin(GroupLifecycleApproval, admin.site)
        admin_request = Mock()

        for model_admin, fields in (
            (
                request_admin,
                ('group', 'requested_by_membership', 'operation', 'status'),
            ),
            (
                approval_admin,
                ('request', 'membership', 'user_id_snapshot', 'decision'),
            ),
        ):
            with self.subTest(model_admin=model_admin.__class__.__name__):
                self.assertTrue(model_admin.has_view_permission(admin_request))
                self.assertFalse(model_admin.has_add_permission(admin_request))
                self.assertFalse(model_admin.has_change_permission(admin_request))
                self.assertFalse(model_admin.has_delete_permission(admin_request))
                readonly = model_admin.get_readonly_fields(admin_request)
                for field in fields:
                    self.assertIn(field, readonly)
