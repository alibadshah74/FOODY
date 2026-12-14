from datetime import timedelta
from decimal import Decimal
from unittest import skip

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.friendships.models import Friendship
from apps.groups.models import Group, GroupMembership
from apps.groups.services import generate_canonical_group_key
from apps.rotations.models import GroupRotation, RotationMember
from apps.rotations.services import initialize_group_rotation
from apps.transactions.models import Payment, PaymentParticipantSnapshot


class DashboardApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create(
            email='dashboard-user@example.com',
            name='Dashboard User',
        )
        self.friends = [
            User.objects.create(
                email=f'dashboard-friend-{index}@example.com',
                name=f'Dashboard Friend {index}',
            )
            for index in range(1, 16)
        ]

    def _authenticate(self, user=None):
        user = user or self.user
        token = AccessToken.for_user(user)
        token['session_version'] = str(user.auth_session_version)
        self.client.cookies[settings.AUTH_COOKIE_NAME] = str(token)

    def _dashboard(self, user=None):
        self._authenticate(user)
        return self.client.get('/api/v1/dashboard/')

    def _csrf_token(self):
        response = self.client.get('/api/v1/accounts/csrf/')
        self.assertEqual(response.status_code, 200)
        return response.data['data']['csrf_token']

    def _create_group(self, users, *, name=None, initialized=True):
        group = Group.objects.create(
            group_key=generate_canonical_group_key([user.id for user in users]),
            name=name,
            created_by=users[0],
            first_payer=users[0],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=group, user=user)
            for user in users
        ])
        if initialized:
            initialize_group_rotation(group)
        return group

    def _create_payment(self, group, payer, *, amount='10.00', index=0):
        memberships = {
            membership.user_id: membership
            for membership in GroupMembership.objects.filter(group=group)
        }
        version = Payment.objects.filter(group=group).count() + 1
        payment = Payment(
            group=group,
            payer_membership=memberships[payer.id],
            amount=Decimal(amount),
            currency='INR',
            notes=f'Dashboard payment {index}',
            status=Payment.Status.CONFIRMED,
            idempotency_key=f'dashboard-payment-{group.id}-{index}',
            rotation_version_before=version,
            rotation_version_after=version + 1,
            created_at=timezone.now() - timedelta(minutes=index),
        )
        Payment.objects.bulk_create([payment])
        snapshots = [
            PaymentParticipantSnapshot(
                payment=payment,
                membership=membership,
                user_id_snapshot=membership.user_id,
                display_name_snapshot=membership.user.name,
                rotation_position=position,
            )
            for position, membership in enumerate(
                GroupMembership.objects.filter(group=group).order_by('joined_at', 'id')
            )
        ]
        PaymentParticipantSnapshot.objects.bulk_create(snapshots)
        return payment

    def test_requires_authentication_and_returns_empty_dashboard(self):
        response = self.client.get('/api/v1/dashboard/')
        self.assertEqual(response.status_code, 401)

        response = self._dashboard()

        self.assertEqual(response.status_code, 200)
        data = response.data['data']
        self.assertEqual(data['user'], {
            'id': str(self.user.id),
            'display_name': 'Dashboard User',
            'profile_image': None,
        })
        self.assertEqual(data['stats']['total_groups'], 0)
        self.assertEqual(data['stats']['friends_count'], 0)
        self.assertEqual(data['stats']['total_confirmed_payments'], 0)
        self.assertEqual(data['stats']['total_recorded_spending'], '0.00')
        self.assertEqual(data['stats']['total_personally_paid'], '0.00')
        self.assertEqual(data['groups'], [])
        self.assertEqual(data['recent_transactions'], [])
        self.assertEqual(data['links']['groups'], '/api/v1/groups/')
        self.assertNotIn('email', str(data))

    def test_dashboard_counts_only_active_accepted_friendships_in_both_directions(self):
        Friendship.objects.create(
            sender=self.user,
            receiver=self.friends[0],
            status=Friendship.Status.ACCEPTED,
        )
        Friendship.objects.create(
            sender=self.friends[1],
            receiver=self.user,
            status=Friendship.Status.ACCEPTED,
        )
        Friendship.objects.create(
            sender=self.user,
            receiver=self.friends[2],
            status=Friendship.Status.PENDING,
        )
        Friendship.objects.create(
            sender=self.friends[3],
            receiver=self.user,
            status=Friendship.Status.REJECTED,
        )

        response = self._dashboard()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['stats']['friends_count'], 2)

    def test_dashboard_preserves_distinct_profile_image_urls_for_members_and_payers(self):
        self.user.profile_image.save(
            'dashboard-user.webp',
            ContentFile(b'dashboard-user-image'),
            save=True,
        )
        friend = self.friends[0]
        friend.profile_image.save(
            'dashboard-friend.webp',
            ContentFile(b'dashboard-friend-image'),
            save=True,
        )
        group = self._create_group([self.user, friend], name='Avatar Group')
        self._create_payment(group, self.user)

        response = self._dashboard()

        self.assertEqual(response.status_code, 200)
        data = response.data['data']
        expected_urls = {
            str(self.user.id): self.user.profile_image.url,
            str(friend.id): friend.profile_image.url,
        }
        self.assertEqual(data['user']['profile_image'], expected_urls[str(self.user.id)])
        summary = data['groups'][0]
        self.assertEqual(
            {member['user_id']: member['profile_image'] for member in summary['members']},
            expected_urls,
        )
        self.assertEqual(summary['current_payer']['profile_image'], expected_urls[str(self.user.id)])
        self.assertEqual(
            data['recent_transactions'][0]['payer']['profile_image'],
            expected_urls[str(self.user.id)],
        )

    def test_dashboard_isolated_to_active_memberships(self):
        visible = self._create_group([self.user, self.friends[0]], name='Visible')
        hidden = self._create_group([self.friends[1], self.friends[2]], name='Hidden')
        exited = self._create_group([self.user, self.friends[3]], name='Exited')
        membership = GroupMembership.objects.get(group=exited, user=self.user)
        membership.status = GroupMembership.Status.EXITED
        membership.save()
        self._create_payment(visible, self.user, amount='12.50', index=1)
        self._create_payment(hidden, self.friends[1], amount='99.00', index=2)
        self._create_payment(exited, self.user, amount='70.00', index=3)

        response = self._dashboard()

        self.assertEqual(response.status_code, 200)
        data = response.data['data']
        self.assertEqual(data['stats']['total_groups'], 1)
        self.assertEqual(data['stats']['total_confirmed_payments'], 1)
        self.assertEqual(data['stats']['total_recorded_spending'], '12.50')
        self.assertEqual(data['stats']['total_personally_paid'], '12.50')
        self.assertEqual([item['name'] for item in data['groups']], ['Visible'])
        self.assertNotIn(str(hidden.id), str(data))
        self.assertNotIn(str(exited.id), str(data))
        self.assertNotIn('idempotency_key', str(data))

    def test_statistics_cover_all_groups_while_summaries_are_limited_to_ten(self):
        groups = [
            self._create_group([self.user, friend], name=f'Group {index}')
            for index, friend in enumerate(self.friends[:12])
        ]
        for index, group in enumerate(groups[:11]):
            self._create_payment(group, self.user, amount='10.00', index=index)

        response = self._dashboard()

        self.assertEqual(response.status_code, 200)
        stats = response.data['data']['stats']
        self.assertEqual(stats['total_groups'], 12)
        self.assertEqual(stats['active_groups'], 12)
        self.assertEqual(stats['operational_groups'], 12)
        self.assertEqual(stats['my_turn_groups'], 12)
        self.assertEqual(stats['total_confirmed_payments'], 11)
        self.assertEqual(stats['total_recorded_spending'], '110.00')
        self.assertEqual(stats['total_personally_paid'], '110.00')
        self.assertEqual(len(response.data['data']['groups']), 10)

    def test_archived_uninitialized_and_corrupt_groups_are_non_operational(self):
        operational = self._create_group([self.user, self.friends[0]], name='Operational')
        archived = self._create_group([self.user, self.friends[1]], name='Archived')
        archived.status = Group.Status.ARCHIVED
        archived.save()
        uninitialized = self._create_group(
            [self.user, self.friends[2]],
            name='Uninitialized',
            initialized=False,
        )
        corrupt = self._create_group([self.user, self.friends[3]], name='Corrupt')
        rotation = GroupRotation.objects.get(group=corrupt)
        corrupt_member = RotationMember.objects.filter(rotation=rotation).first()
        with connection.cursor() as cursor:
            cursor.execute(
                f'DELETE FROM {connection.ops.quote_name(RotationMember._meta.db_table)} '
                'WHERE id = %s',
                [str(corrupt_member.id)],
            )

        response = self._dashboard()

        self.assertEqual(response.status_code, 200)
        by_name = {item['name']: item for item in response.data['data']['groups']}
        self.assertTrue(by_name['Operational']['operational'])
        self.assertTrue(by_name['Operational']['available_actions']['confirm_payment']['enabled'])
        self.assertFalse(by_name['Archived']['operational'])
        self.assertEqual(by_name['Archived']['operational_blocked_reason'], 'archived_group')
        self.assertFalse(by_name['Archived']['available_actions']['confirm_payment']['enabled'])
        self.assertFalse(by_name['Archived']['available_actions']['archive_group']['enabled'])
        self.assertFalse(by_name['Uninitialized']['operational'])
        self.assertEqual(
            by_name['Uninitialized']['operational_blocked_reason'],
            'rotation_uninitialized',
        )
        self.assertFalse(by_name['Corrupt']['operational'])
        self.assertEqual(by_name['Corrupt']['operational_blocked_reason'], 'rotation_integrity')
        self.assertEqual(response.data['data']['stats']['operational_groups'], 1)
        self.assertEqual(response.data['data']['stats']['my_turn_groups'], 1)

    def test_recent_transactions_are_limited_ordered_and_snapshot_backed(self):
        group = self._create_group([self.user, self.friends[0]], name='Recent Group')
        payments = [
            self._create_payment(group, self.user, index=index)
            for index in range(12)
        ]
        original_name = self.user.name
        self.user.name = 'Current Profile Name'
        self.user.save()

        response = self._dashboard()

        self.assertEqual(response.status_code, 200)
        recent = response.data['data']['recent_transactions']
        self.assertEqual(len(recent), 10)
        expected_payments = Payment.objects.filter(
            group=group,
        ).order_by('-created_at', '-id')[:10]
        self.assertEqual(
            [item['id'] for item in recent],
            [str(payment.id) for payment in expected_payments],
        )
        self.assertEqual(recent[0]['group_id'], str(group.id))
        self.assertEqual(recent[0]['group_name'], 'Recent Group')
        self.assertEqual(recent[0]['payer']['display_name'], original_name)
        self.assertNotIn('Current Profile Name', str(recent))
        self.assertNotIn('idempotency_key', str(recent))

    def test_dashboard_is_read_only_and_query_count_is_bounded(self):
        group = self._create_group([self.user, self.friends[0]])
        self._create_payment(group, self.user, index=1)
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
            response = self.client.get('/api/v1/dashboard/')
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 10)
        self.assertEqual(before, {
            'groups': Group.objects.count(),
            'memberships': GroupMembership.objects.count(),
            'rotations': GroupRotation.objects.count(),
            'rotation_members': RotationMember.objects.count(),
            'payments': Payment.objects.count(),
            'snapshots': PaymentParticipantSnapshot.objects.count(),
        })

        for index in range(2, 12):
            self._create_payment(group, self.user, index=index)
        with CaptureQueriesContext(connection) as more_queries:
            more_response = self.client.get('/api/v1/dashboard/')
        self.assertEqual(more_response.status_code, 200)
        self.assertLessEqual(len(more_queries), 10)
        self.assertEqual(len(more_queries), len(queries))

    @skip('The public group-management API was removed; historical membership records remain supported.')
    def test_exit_integrates_dashboard_group_details_rotation_and_history(self):
        group = self._create_group([self.user, self.friends[0]], name='Exit Integration')
        payment = self._create_payment(group, self.user, amount='25.00', index=40)
        original_key = group.group_key
        original_rotation = list(
            RotationMember.objects
            .filter(rotation__group=group)
            .order_by('position', 'id')
            .values_list('membership_id', 'position')
        )

        self._authenticate(self.user)
        csrf_token = self._csrf_token()
        leave_response = self.client.post(
            f'/api/v1/groups/{group.id}/leave/',
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(leave_response.status_code, 200)

        exited_dashboard = self._dashboard(self.user)
        self.assertEqual(exited_dashboard.status_code, 200)
        self.assertEqual(exited_dashboard.data['data']['stats']['total_groups'], 0)
        self.assertEqual(exited_dashboard.data['data']['groups'], [])
        self.assertEqual(exited_dashboard.data['data']['recent_transactions'], [])
        self.assertEqual(
            self.client.get(f'/api/v1/groups/{group.id}/').status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f'/api/v1/groups/{group.id}/rotation/').status_code,
            404,
        )
        history = self.client.get(f'/api/v1/groups/{group.id}/sessions/')
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.data['data']['count'], 1)
        self.assertEqual(history.data['data']['results'][0]['id'], str(payment.id))

        remaining_dashboard = self._dashboard(self.friends[0])
        self.assertEqual(remaining_dashboard.status_code, 200)
        remaining_data = remaining_dashboard.data['data']
        self.assertEqual(remaining_data['stats']['total_groups'], 1)
        self.assertEqual(remaining_data['stats']['operational_groups'], 0)
        self.assertEqual(remaining_data['stats']['my_turn_groups'], 0)
        self.assertEqual(remaining_data['stats']['total_confirmed_payments'], 1)
        self.assertEqual(remaining_data['stats']['total_recorded_spending'], '25.00')
        self.assertFalse(remaining_data['groups'][0]['operational'])
        self.assertEqual(
            remaining_data['groups'][0]['operational_blocked_reason'],
            'permanently_exited_membership',
        )
        self.assertFalse(
            remaining_data['groups'][0]['available_actions']['confirm_payment']['enabled']
        )

        self._authenticate(self.friends[0])
        listing = self.client.get('/api/v1/groups/?operational=false')
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data['data']['count'], 1)
        details = self.client.get(f'/api/v1/groups/{group.id}/')
        self.assertEqual(details.status_code, 200)
        self.assertEqual(
            {member['membership_status'] for member in details.data['data']['members']},
            {'active', 'exited'},
        )
        rotation = self.client.get(f'/api/v1/groups/{group.id}/rotation/')
        self.assertEqual(rotation.status_code, 200)
        self.assertFalse(rotation.data['data']['rotation']['data']['operational'])

        csrf_token = self._csrf_token()
        confirmation = self.client.post(
            f'/api/v1/groups/{group.id}/sessions/',
            {
                'amount': '30.00',
                'idempotency_key': 'exit-integration-new-payment',
                'expected_rotation_version': 1,
            },
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(confirmation.status_code, 409)
        self.assertEqual(confirmation.data['error']['details']['reason'], 'group_unavailable')

        group.refresh_from_db()
        rotation_model = GroupRotation.objects.get(group=group)
        self.assertEqual(group.group_key, original_key)
        self.assertEqual(rotation_model.version, 1)
        self.assertEqual(
            list(
                RotationMember.objects
                .filter(rotation=rotation_model)
                .order_by('position', 'id')
                .values_list('membership_id', 'position')
            ),
            original_rotation,
        )
        self.assertEqual(Payment.objects.filter(group=group).count(), 1)
