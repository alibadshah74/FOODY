from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import Mock, patch
import uuid

from django.contrib import admin
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.groups.models import Group, GroupMembership
from apps.groups.services import generate_canonical_group_key, leave_group
from apps.rotations.models import GroupRotation, RotationMember
from apps.rotations.services import (
    RotationAdvancementError,
    advance_rotation,
    initialize_group_rotation,
)

from .admin import PaymentAdmin, PaymentParticipantSnapshotAdmin
from .models import Payment, PaymentParticipantSnapshot
from .services import (
    IdempotencyStatus,
    PaymentConfirmationError,
    PaymentConfirmationReason,
    PaymentRequestValidationError,
    check_payment_idempotency,
    confirm_payment,
    normalize_payment_request,
)
from .throttles import PaymentConfirmationRateThrottle


class TransactionModelTestCase(TestCase):
    def setUp(self):
        self.users = [
            User.objects.create(
                email=f'transaction-{index}@example.com',
                name=f'Transaction User {index}',
            )
            for index in range(1, 5)
        ]
        self.group, self.memberships = self._create_group(
            self.users[:2],
            key='transaction-group',
        )
        self.other_group, self.other_memberships = self._create_group(
            self.users[2:],
            key='other-transaction-group',
        )

    def _create_group(self, users, key):
        group = Group.objects.create(
            group_key=generate_canonical_group_key([user.id for user in users]),
            created_by=users[0],
            first_payer=users[0],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=group, user=user)
            for user in users
        ])
        memberships = {
            membership.user_id: membership
            for membership in GroupMembership.objects.filter(group=group)
        }
        return group, memberships

    def _payment(self, *, group=None, membership=None, key='payment-key', before=1, **kwargs):
        group = group or self.group
        membership = membership or self.memberships[self.users[0].id]
        return Payment.objects.create(
            group=group,
            payer_membership=membership,
            amount=kwargs.pop('amount', Decimal('120.00')),
            idempotency_key=key,
            rotation_version_before=before,
            rotation_version_after=before + 1,
            **kwargs,
        )

    def _snapshot(self, payment, membership=None, position=0, **kwargs):
        membership = membership or self.memberships[self.users[0].id]
        return PaymentParticipantSnapshot.objects.create(
            payment=payment,
            membership=membership,
            user_id_snapshot=kwargs.pop('user_id_snapshot', membership.user_id),
            display_name_snapshot=kwargs.pop(
                'display_name_snapshot',
                membership.user.name,
            ),
            rotation_position=position,
            **kwargs,
        )


class PaymentConfirmationApiTests(TransactionModelTestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        initialize_group_rotation(self.group)

    def _authenticate(self, user=None):
        user = user or self.users[0]
        token = AccessToken.for_user(user)
        token['session_version'] = str(user.auth_session_version)
        self.client.cookies[settings.AUTH_COOKIE_NAME] = str(token)

    def _csrf_token(self):
        response = self.client.get('/api/v1/accounts/csrf/')
        self.assertEqual(response.status_code, 200)
        return response.data['data']['csrf_token']

    def _post(self, payload, user=None, csrf=True, group=None):
        self._authenticate(user)
        headers = {'HTTP_X_CSRFTOKEN': self._csrf_token()} if csrf else {}
        group = group or self.group
        return self.client.post(
            f'/api/v1/groups/{group.pk}/sessions/',
            payload,
            format='json',
            **headers,
        )

    def _payload(self, key='api-key', version=1, **overrides):
        payload = {
            'amount': '120.00',
            'notes': 'Chai and snacks',
            'idempotency_key': key,
            'expected_rotation_version': version,
        }
        payload.update(overrides)
        return payload

    def test_confirmation_returns_historical_data_and_advances_once(self):
        response = self._post(self._payload())

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data['success'])
        data = response.data['data']
        self.assertEqual(data['group_id'], str(self.group.pk))
        self.assertEqual(data['amount'], '120.00')
        self.assertEqual(data['currency'], 'INR')
        self.assertEqual(data['status'], Payment.Status.CONFIRMED)
        self.assertFalse(data['replayed'])
        self.assertEqual(data['rotation_version_before'], 1)
        self.assertEqual(data['rotation_version_after'], 2)
        self.assertEqual(data['payer']['user_id'], str(self.users[0].pk))
        self.assertEqual(len(data['participants']), 2)
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(PaymentParticipantSnapshot.objects.count(), 2)
        self.assertEqual(GroupRotation.objects.get(group=self.group).version, 2)
        self.assertNotIn('idempotency_key', str(response.data))
        self.assertNotIn('email', str(response.data))

    def test_identical_confirmation_replays_with_200_without_new_state(self):
        payload = self._payload()
        first = self._post(payload)
        replay = self._post(payload)

        self.assertEqual(first.status_code, 201)
        self.assertEqual(replay.status_code, 200)
        self.assertTrue(replay.data['data']['replayed'])
        self.assertEqual(replay.data['data']['id'], first.data['data']['id'])
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(PaymentParticipantSnapshot.objects.count(), 2)
        self.assertEqual(GroupRotation.objects.get(group=self.group).version, 2)

    def test_authorized_replay_survives_advancement_and_archive(self):
        payload = self._payload()
        first = self._post(payload)
        self.assertEqual(first.status_code, 201)

        group = Group.objects.get(pk=self.group.pk)
        group.status = Group.Status.ARCHIVED
        group.save()
        replay = self._post(payload, user=self.users[0])

        self.assertEqual(replay.status_code, 200)
        self.assertTrue(replay.data['data']['replayed'])
        self.assertEqual(replay.data['data']['id'], first.data['data']['id'])

    def test_conflicting_idempotency_request_returns_409_without_mutation(self):
        payload = self._payload()
        self.assertEqual(self._post(payload).status_code, 201)
        before = (
            Payment.objects.count(),
            PaymentParticipantSnapshot.objects.count(),
            GroupRotation.objects.get(group=self.group).version,
        )

        response = self._post(self._payload(amount='121.00'))

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['error']['code'], 'conflict')
        self.assertEqual(response.data['error']['details'], {'reason': 'idempotency_conflict'})
        self.assertEqual(
            (
                Payment.objects.count(),
                PaymentParticipantSnapshot.objects.count(),
                GroupRotation.objects.get(group=self.group).version,
            ),
            before,
        )

    def test_stale_version_returns_409_without_creating_payment(self):
        response = self._post(self._payload(version=2))

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['error']['details'], {'reason': 'stale_version'})
        self.assertFalse(Payment.objects.exists())
        self.assertEqual(GroupRotation.objects.get(group=self.group).version, 1)

    def test_invalid_payloads_and_unexpected_fields_return_400(self):
        invalid_payloads = (
            self._payload(amount=12.5),
            self._payload(idempotency_key='bad key'),
            self._payload(expected_rotation_version=True),
            self._payload(extra='not accepted'),
            {
                'amount': '120.00',
                'idempotency_key': 'missing-version',
            },
            self._payload(notes='x' * 501),
        )

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self._post(payload)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data['error']['code'], 'validation_error')
        self.assertFalse(Payment.objects.exists())

    def test_authentication_and_csrf_are_required(self):
        response = self.client.post(
            f'/api/v1/groups/{self.group.pk}/sessions/',
            self._payload(),
            format='json',
        )
        self.assertEqual(response.status_code, 401)

        response = self._post(self._payload(), csrf=False)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Payment.objects.exists())

    def test_only_current_payer_can_confirm_and_unrelated_users_get_404(self):
        response = self._post(self._payload(), user=self.users[1])
        self.assertEqual(response.status_code, 403)

        response = self._post(self._payload(key='outsider-key'), user=self.users[3])
        self.assertEqual(response.status_code, 404)

        response = self._post(
            self._payload(key='unrelated-key'),
            user=self.users[0],
            group=self.other_group,
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Payment.objects.exists())

    def test_unauthorized_replay_does_not_expose_the_original_payment(self):
        payload = self._payload()
        self.assertEqual(self._post(payload).status_code, 201)

        response = self._post(payload, user=self.users[1])

        self.assertEqual(response.status_code, 404)
        self.assertNotIn('payment', str(response.data).lower())
        self.assertEqual(Payment.objects.count(), 1)

    def test_invalid_group_identifier_is_not_resolved(self):
        self._authenticate()
        csrf_token = self._csrf_token()

        response = self.client.post(
            '/api/v1/groups/not-a-uuid/sessions/',
            self._payload(),
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 404)

    def test_exited_and_archived_groups_reject_new_confirmation(self):
        membership = self.memberships[self.users[0].pk]
        membership.status = GroupMembership.Status.EXITED
        membership.save()
        response = self._post(self._payload(), user=self.users[0])
        self.assertEqual(response.status_code, 404)

        membership.status = GroupMembership.Status.ACTIVE
        membership.save()
        group = Group.objects.get(pk=self.group.pk)
        group.status = Group.Status.ARCHIVED
        group.save()
        response = self._post(self._payload(key='archived-key'), user=self.users[0])
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['error']['details'], {'reason': 'group_unavailable'})
        self.assertFalse(Payment.objects.exists())

    def test_uninitialized_and_corrupt_rotations_return_safe_conflicts(self):
        response = self._post(
            self._payload(key='uninitialized-key'),
            user=self.users[2],
            group=self.other_group,
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.data['error']['details'],
            {'reason': 'rotation_uninitialized'},
        )

        corrupt_member = (
            RotationMember.objects
            .filter(rotation__group=self.group)
            .order_by('position')
            .first()
        )
        RotationMember.objects.filter(pk=corrupt_member.pk).update(position=7)
        response = self._post(self._payload(key='corrupt-key'))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.data['error']['details'],
            {'reason': 'rotation_integrity'},
        )
        self.assertFalse(Payment.objects.exists())

    def test_profile_changes_do_not_change_historical_response_on_replay(self):
        payload = self._payload()
        first = self._post(payload)
        original_name = first.data['data']['payer']['display_name']
        self.users[0].name = 'Changed Current Profile Name'
        self.users[0].save()

        replay = self._post(payload, user=self.users[0])

        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.data['data']['payer']['display_name'], original_name)
        self.assertEqual(
            replay.data['data']['participants'][0]['display_name'],
            original_name,
        )

    def test_payment_confirmation_has_a_dedicated_rate_limit(self):
        throttle_rates = {
            **PaymentConfirmationRateThrottle.THROTTLE_RATES,
            'payment_confirmation': '1/minute',
        }
        with patch.object(PaymentConfirmationRateThrottle, 'THROTTLE_RATES', throttle_rates):
            cache.clear()
            self.assertEqual(self._post(self._payload()).status_code, 201)
            response = self._post(self._payload(key='second-key'), user=self.users[0])

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.data['error']['code'], 'throttled')


class PaymentHistoryApiTests(TransactionModelTestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.history_group, self.history_memberships = self._create_group(
            self.users,
            key='history-api-group',
        )
        self.first_payment = self._history_payment(
            key='history-first',
            before=1,
            memberships=(
                self.history_memberships[self.users[0].pk],
                self.history_memberships[self.users[1].pk],
            ),
        )
        self.second_payment = self._history_payment(
            key='history-second',
            before=2,
            memberships=(
                self.history_memberships[self.users[0].pk],
                self.history_memberships[self.users[2].pk],
            ),
        )

    def _authenticate(self, user=None):
        user = user or self.users[0]
        token = AccessToken.for_user(user)
        token['session_version'] = str(user.auth_session_version)
        self.client.cookies[settings.AUTH_COOKIE_NAME] = str(token)

    def _get(self, user=None, group=None, query=''):
        self._authenticate(user)
        group = group or self.history_group
        return self.client.get(f'/api/v1/groups/{group.pk}/sessions/{query}')

    def _history_payment(
        self,
        *,
        key,
        before,
        memberships,
        amount='120.00',
        notes='Historical payment',
        created_at=None,
    ):
        payment_kwargs = {
            'group': self.history_group,
            'payer_membership': memberships[0],
            'amount': Decimal(amount),
            'currency': 'INR',
            'notes': notes,
            'idempotency_key': key,
            'rotation_version_before': before,
            'rotation_version_after': before + 1,
        }
        if created_at is None:
            payment = Payment.objects.create(**payment_kwargs)
        else:
            payment_kwargs['created_at'] = created_at
            payment = Payment.objects.bulk_create([
                Payment(**payment_kwargs),
            ])[0]
        PaymentParticipantSnapshot.objects.bulk_create([
            PaymentParticipantSnapshot(
                payment=payment,
                membership=membership,
                user_id_snapshot=membership.user_id,
                display_name_snapshot=membership.user.name,
                rotation_position=position,
            )
            for position, membership in enumerate(memberships)
        ])
        return payment

    def test_active_member_receives_complete_newest_first_history(self):
        response = self._get()

        self.assertEqual(response.status_code, 200)
        data = response.data['data']
        self.assertEqual(data['count'], 2)
        self.assertEqual(len(data['results']), 2)
        self.assertEqual(data['results'][0]['id'], str(self.second_payment.pk))
        self.assertEqual(data['results'][1]['id'], str(self.first_payment.pk))
        self.assertEqual(data['results'][0]['amount'], '120.00')
        self.assertEqual(data['results'][0]['currency'], 'INR')
        self.assertEqual(
            data['results'][0]['payer']['display_name'],
            self.users[0].name,
        )
        self.assertNotIn('replayed', str(data))
        self.assertNotIn('idempotency_key', str(data))
        self.assertNotIn('email', str(data))

    def test_empty_history_returns_an_empty_page(self):
        response = self._get(user=self.users[2], group=self.other_group)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['count'], 0)
        self.assertEqual(response.data['data']['results'], [])
        self.assertIsNone(response.data['data']['next'])
        self.assertIsNone(response.data['data']['previous'])

    def test_exited_member_receives_only_payments_with_their_snapshot(self):
        exited = self.history_memberships[self.users[1].pk]
        exited.status = GroupMembership.Status.EXITED
        exited.save()

        response = self._get(user=self.users[1])

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['count'], 1)
        self.assertEqual(
            response.data['data']['results'][0]['id'],
            str(self.first_payment.pk),
        )

    def test_exited_member_without_historical_participation_gets_404(self):
        exited = self.history_memberships[self.users[3].pk]
        exited.status = GroupMembership.Status.EXITED
        exited.save()

        response = self._get(user=self.users[3])

        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.data['success'])
        self.assertEqual(response.data['error']['code'], 'not_found')

    def test_active_member_can_read_archived_and_lifecycle_blocked_history(self):
        exited = self.history_memberships[self.users[1].pk]
        exited.status = GroupMembership.Status.EXITED
        exited.save()
        group = Group.objects.get(pk=self.history_group.pk)
        group.status = Group.Status.ARCHIVED
        group.save()

        response = self._get(user=self.users[0])

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['count'], 2)

    def test_historical_names_survive_profile_change_and_membership_exit(self):
        original_payer_name = self.users[0].name
        original_participant_name = self.users[1].name
        self.users[0].name = 'Current Payer Name'
        self.users[0].save()
        self.users[1].name = 'Current Participant Name'
        self.users[1].save()
        exited = self.history_memberships[self.users[1].pk]
        exited.status = GroupMembership.Status.EXITED
        exited.save()

        response = self._get(user=self.users[1])

        item = response.data['data']['results'][0]
        self.assertEqual(item['payer']['display_name'], original_payer_name)
        names = {participant['display_name'] for participant in item['participants']}
        self.assertIn(original_participant_name, names)
        self.assertNotIn('Current Payer Name', names)
        self.assertNotIn('Current Participant Name', names)

    def test_nonmembers_and_cross_group_requests_get_404(self):
        outsider = User.objects.create(
            email='history-api-outsider@example.com',
            name='History API Outsider',
        )
        self.assertEqual(self._get(user=outsider).status_code, 404)
        self.assertEqual(
            self._get(user=self.users[0], group=self.other_group).status_code,
            404,
        )

    def test_unauthenticated_and_invalid_group_requests_are_rejected(self):
        response = self.client.get(
            f'/api/v1/groups/{self.history_group.pk}/sessions/'
        )
        self.assertEqual(response.status_code, 401)

        self._authenticate()
        response = self.client.get('/api/v1/groups/not-a-uuid/sessions/')
        self.assertEqual(response.status_code, 404)

        response = self.client.get(
            f'/api/v1/groups/{uuid.uuid4()}/sessions/'
        )
        self.assertEqual(response.status_code, 404)

    def test_pagination_defaults_to_20_and_caps_at_50(self):
        timestamp = timezone.now()
        for index in range(3, 56):
            self._history_payment(
                key=f'page-payment-{index}',
                before=index,
                memberships=(self.history_memberships[self.users[0].pk],),
                created_at=timestamp,
            )

        default_page = self._get()
        maximum_page = self._get(query='?page_size=500')

        self.assertEqual(default_page.status_code, 200)
        self.assertEqual(default_page.data['data']['count'], 55)
        self.assertEqual(len(default_page.data['data']['results']), 20)
        self.assertIsNotNone(default_page.data['data']['next'])
        self.assertEqual(maximum_page.status_code, 200)
        self.assertEqual(len(maximum_page.data['data']['results']), 50)

    def test_invalid_page_parameter_uses_standard_not_found_response(self):
        response = self._get(query='?page=not-a-number')

        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.data['success'])

    def test_identical_timestamps_use_uuid_descending_tiebreaker(self):
        timestamp = timezone.now()
        payments = [
            self._history_payment(
                key=f'tie-payment-{index}',
                before=index + 3,
                memberships=(self.history_memberships[self.users[0].pk],),
                created_at=timestamp,
            )
            for index in range(6)
        ]
        with connection.cursor() as cursor:
            for payment in payments:
                cursor.execute(
                    f'UPDATE {connection.ops.quote_name(Payment._meta.db_table)} '
                    'SET created_at = %s WHERE id = %s',
                    [timestamp, payment.pk],
                )

        response = self._get(query='?page_size=6')
        returned_ids = [item['id'] for item in response.data['data']['results']]
        expected_ids = sorted(
            [str(payment.pk) for payment in payments],
            reverse=True,
        )

        self.assertEqual(returned_ids, expected_ids)

    def test_history_queries_are_bounded_and_do_not_use_current_profiles(self):
        timestamp = timezone.now()
        for index in range(3, 30):
            self._history_payment(
                key=f'efficiency-payment-{index}',
                before=index,
                memberships=(self.history_memberships[self.users[0].pk],),
                created_at=timestamp,
            )

        self._authenticate()
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                f'/api/v1/groups/{self.history_group.pk}/sessions/?page_size=20'
            )

        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 8)
        self.assertEqual(response.data['data']['count'], 29)

    def test_repeated_get_is_read_only_and_does_not_consume_post_throttle(self):
        before = {
            'payments': Payment.objects.count(),
            'snapshots': PaymentParticipantSnapshot.objects.count(),
            'groups': Group.objects.count(),
            'memberships': GroupMembership.objects.count(),
        }
        with patch.object(
            PaymentConfirmationRateThrottle,
            'THROTTLE_RATES',
            {'payment_confirmation': '1/minute'},
        ):
            cache.clear()
            first = self._get()
            second = self._get()

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(
            before,
            {
                'payments': Payment.objects.count(),
                'snapshots': PaymentParticipantSnapshot.objects.count(),
                'groups': Group.objects.count(),
                'memberships': GroupMembership.objects.count(),
            },
        )


class PaymentModelTests(TransactionModelTestCase):
    def test_valid_payment_preserves_decimal_amount_and_normalizes_notes(self):
        payment = self._payment(
            amount=Decimal('10000.00'),
            notes='  Chai and snacks  ',
        )

        payment.refresh_from_db()
        self.assertEqual(payment.amount, Decimal('10000.00'))
        self.assertEqual(payment.notes, 'Chai and snacks')
        self.assertEqual(payment.currency, 'INR')
        self.assertEqual(payment.status, Payment.Status.CONFIRMED)

    def test_empty_notes_are_stored_as_null(self):
        payment = self._payment(notes='   ')
        self.assertIsNone(payment.notes)

    def test_notes_longer_than_500_characters_are_rejected(self):
        payment = Payment(
            group=self.group,
            payer_membership=self.memberships[self.users[0].id],
            amount=Decimal('1.00'),
            notes='x' * 501,
            idempotency_key='notes-too-long',
            rotation_version_before=1,
            rotation_version_after=2,
        )

        with self.assertRaises(ValidationError):
            payment.full_clean()

    def test_minimum_and_maximum_amounts_are_accepted(self):
        minimum = self._payment(amount=Decimal('0.01'), key='minimum')
        maximum = self._payment(
            amount=Decimal('10000.00'),
            key='maximum',
            before=2,
        )

        self.assertEqual(minimum.amount, Decimal('0.01'))
        self.assertEqual(maximum.amount, Decimal('10000.00'))

    def test_invalid_amounts_and_precision_fail_model_validation(self):
        invalid_amounts = (
            Decimal('0'),
            Decimal('-0.01'),
            Decimal('10000.01'),
            Decimal('1.001'),
            Decimal('NaN'),
            Decimal('Infinity'),
        )

        for index, amount in enumerate(invalid_amounts):
            with self.subTest(amount=amount):
                payment = Payment(
                    group=self.group,
                    payer_membership=self.memberships[self.users[0].id],
                    amount=amount,
                    idempotency_key=f'invalid-{index}',
                    rotation_version_before=1,
                    rotation_version_after=2,
                )
                with self.assertRaises(ValidationError):
                    payment.full_clean()

    def test_currency_and_status_are_inr_and_confirmed_only(self):
        invalid_currency = Payment(
            group=self.group,
            payer_membership=self.memberships[self.users[0].id],
            amount=Decimal('1.00'),
            currency='USD',
            idempotency_key='currency-invalid',
            rotation_version_before=1,
            rotation_version_after=2,
        )
        invalid_status = Payment(
            group=self.group,
            payer_membership=self.memberships[self.users[0].id],
            amount=Decimal('1.00'),
            status='reversed',
            idempotency_key='status-invalid',
            rotation_version_before=1,
            rotation_version_after=2,
        )

        with self.assertRaises(ValidationError):
            invalid_currency.full_clean()
        with self.assertRaises(ValidationError):
            invalid_status.full_clean()

    def test_idempotency_key_requires_full_opaque_ascii_token(self):
        for index, key in enumerate(('', 'contains space', 'contains/slash', 'é')):
            with self.subTest(key=key):
                payment = Payment(
                    group=self.group,
                    payer_membership=self.memberships[self.users[0].id],
                    amount=Decimal('1.00'),
                    idempotency_key=key,
                    rotation_version_before=1,
                    rotation_version_after=2,
                )
                with self.assertRaises(ValidationError):
                    payment.full_clean()

        oversized = Payment(
            group=self.group,
            payer_membership=self.memberships[self.users[0].id],
            amount=Decimal('1.00'),
            idempotency_key='a' * 129,
            rotation_version_before=1,
            rotation_version_after=2,
        )
        with self.assertRaises(ValidationError):
            oversized.full_clean()

    def test_rotation_versions_require_one_step_between_before_and_after(self):
        for before, after in ((0, 1), (1, 1), (1, 3), (2, 2)):
            with self.subTest(before=before, after=after):
                payment = Payment(
                    group=self.group,
                    payer_membership=self.memberships[self.users[0].id],
                    amount=Decimal('1.00'),
                    idempotency_key=f'version-{before}-{after}',
                    rotation_version_before=before,
                    rotation_version_after=after,
                )
                with self.assertRaises(ValidationError):
                    payment.full_clean()

    def test_payer_membership_must_belong_to_payment_group(self):
        payment = Payment(
            group=self.group,
            payer_membership=self.other_memberships[self.users[2].id],
            amount=Decimal('1.00'),
            idempotency_key='cross-group-payer',
            rotation_version_before=1,
            rotation_version_after=2,
        )

        with self.assertRaises(ValidationError):
            payment.full_clean()

    def test_idempotency_key_is_unique_per_group_but_not_globally(self):
        self._payment(key='shared-key')
        self._payment(
            group=self.other_group,
            membership=self.other_memberships[self.users[2].id],
            key='shared-key',
        )

        duplicate = Payment(
            group=self.group,
            payer_membership=self.memberships[self.users[0].id],
            amount=Decimal('1.00'),
            idempotency_key='shared-key',
            rotation_version_before=2,
            rotation_version_after=3,
        )
        with self.assertRaises(ValidationError):
            duplicate.full_clean()

    def test_one_payment_per_group_rotation_version_is_database_enforced(self):
        first = Payment(
            group=self.group,
            payer_membership=self.memberships[self.users[0].id],
            amount=Decimal('1.00'),
            idempotency_key='version-first',
            rotation_version_before=1,
            rotation_version_after=2,
        )
        second = Payment(
            group=self.group,
            payer_membership=self.memberships[self.users[0].id],
            amount=Decimal('2.00'),
            idempotency_key='version-second',
            rotation_version_before=1,
            rotation_version_after=2,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Payment.objects.bulk_create([first, second])

    def test_database_checks_reject_invalid_payment_state(self):
        invalid_payments = (
            Payment(
                group=self.group,
                payer_membership=self.memberships[self.users[0].id],
                amount=Decimal('0.00'),
                idempotency_key='db-amount',
                rotation_version_before=1,
                rotation_version_after=2,
            ),
            Payment(
                group=self.group,
                payer_membership=self.memberships[self.users[0].id],
                amount=Decimal('1.00'),
                currency='USD',
                idempotency_key='db-currency',
                rotation_version_before=1,
                rotation_version_after=2,
            ),
            Payment(
                group=self.group,
                payer_membership=self.memberships[self.users[0].id],
                amount=Decimal('1.00'),
                status='reversed',
                idempotency_key='db-status',
                rotation_version_before=1,
                rotation_version_after=2,
            ),
            Payment(
                group=self.group,
                payer_membership=self.memberships[self.users[0].id],
                amount=Decimal('1.00'),
                idempotency_key='db-version-before',
                rotation_version_before=0,
                rotation_version_after=1,
            ),
            Payment(
                group=self.group,
                payer_membership=self.memberships[self.users[0].id],
                amount=Decimal('1.00'),
                idempotency_key='db-version-after',
                rotation_version_before=1,
                rotation_version_after=1,
            ),
            Payment(
                group=self.group,
                payer_membership=self.memberships[self.users[0].id],
                amount=Decimal('1.00'),
                idempotency_key='db-version-step',
                rotation_version_before=1,
                rotation_version_after=3,
            ),
            Payment(
                group=self.group,
                payer_membership=self.memberships[self.users[0].id],
                amount=Decimal('1.00'),
                idempotency_key='',
                rotation_version_before=1,
                rotation_version_after=2,
            ),
        )

        for payment in invalid_payments:
            with self.subTest(payment=payment.idempotency_key):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        Payment.objects.bulk_create([payment])

    def test_payment_historical_fields_cannot_be_modified_or_deleted(self):
        payment = self._payment()

        payment.amount = Decimal('99.00')
        with self.assertRaises(ValidationError):
            payment.save()
        with self.assertRaises(ValidationError):
            payment.delete()
        with self.assertRaises(ValidationError):
            Payment.objects.filter(pk=payment.pk).update(amount=Decimal('99.00'))
        with self.assertRaises(ValidationError):
            Payment.objects.filter(pk=payment.pk).delete()
        with self.assertRaises(ValidationError):
            Payment.objects.bulk_update([payment], ['amount'])

        snapshot = self._snapshot(payment)
        snapshot.display_name_snapshot = 'Changed historical name'
        with self.assertRaises(ValidationError):
            PaymentParticipantSnapshot.objects.bulk_update(
                [snapshot],
                ['display_name_snapshot'],
            )

    def test_protected_group_and_membership_relationships_preserve_payment_history(self):
        payment = self._payment()
        self._snapshot(payment)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Group.objects.filter(pk=self.group.pk).delete()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GroupMembership.objects.filter(
                    pk=self.memberships[self.users[0].id].pk,
                ).delete()

    def test_snapshot_creation_and_historical_lookup_by_membership(self):
        payment = self._payment()
        snapshot = self._snapshot(payment)

        found_payment = Payment.objects.filter(
            participant_snapshots__membership=snapshot.membership,
        ).get()
        self.assertEqual(found_payment.pk, payment.pk)
        self.assertEqual(snapshot.user_id_snapshot, snapshot.membership.user_id)
        self.assertEqual(snapshot.display_name_snapshot, self.users[0].name)

    def test_snapshot_requires_same_group_and_matching_user_identity(self):
        payment = self._payment()
        cross_group = PaymentParticipantSnapshot(
            payment=payment,
            membership=self.other_memberships[self.users[2].id],
            user_id_snapshot=self.users[2].id,
            display_name_snapshot=self.users[2].name,
            rotation_position=0,
        )
        mismatched_user = PaymentParticipantSnapshot(
            payment=payment,
            membership=self.memberships[self.users[0].id],
            user_id_snapshot=self.users[1].id,
            display_name_snapshot=self.users[0].name,
            rotation_position=0,
        )

        with self.assertRaises(ValidationError):
            cross_group.full_clean()
        with self.assertRaises(ValidationError):
            mismatched_user.full_clean()

    def test_snapshot_constraints_prevent_duplicate_memberships_and_positions(self):
        payment = self._payment()
        first = self._snapshot(payment, position=0)
        duplicate_membership = PaymentParticipantSnapshot(
            payment=payment,
            membership=first.membership,
            user_id_snapshot=first.user_id_snapshot,
            display_name_snapshot=first.display_name_snapshot,
            rotation_position=1,
        )
        duplicate_position = PaymentParticipantSnapshot(
            payment=payment,
            membership=self.memberships[self.users[1].id],
            user_id_snapshot=self.users[1].id,
            display_name_snapshot=self.users[1].name,
            rotation_position=0,
        )

        with self.assertRaises(ValidationError):
            duplicate_membership.full_clean()
        with self.assertRaises(ValidationError):
            duplicate_position.full_clean()

    def test_snapshot_position_must_be_nonnegative(self):
        payment = self._payment()
        snapshot = PaymentParticipantSnapshot(
            payment=payment,
            membership=self.memberships[self.users[0].id],
            user_id_snapshot=self.users[0].id,
            display_name_snapshot=self.users[0].name,
            rotation_position=-1,
        )

        with self.assertRaises(ValidationError):
            snapshot.full_clean()

    def test_snapshot_is_immutable_and_survives_profile_change_and_membership_exit(self):
        payment = self._payment()
        snapshot = self._snapshot(payment)
        original_name = snapshot.display_name_snapshot

        self.users[0].name = 'Updated Profile Name'
        self.users[0].save()
        self.memberships[self.users[0].id].status = GroupMembership.Status.EXITED
        self.memberships[self.users[0].id].save(update_fields=('status', 'exited_at'))

        snapshot.refresh_from_db()
        self.assertEqual(snapshot.display_name_snapshot, original_name)

        snapshot.rotation_position = 9
        with self.assertRaises(ValidationError):
            snapshot.save()
        with self.assertRaises(ValidationError):
            snapshot.delete()
        with self.assertRaises(ValidationError):
            PaymentParticipantSnapshot.objects.filter(pk=snapshot.pk).update(
                rotation_position=9,
            )
        with self.assertRaises(ValidationError):
            PaymentParticipantSnapshot.objects.filter(pk=snapshot.pk).delete()

    def test_payment_and_snapshot_records_do_not_advance_rotation(self):
        rotation = initialize_group_rotation(self.group).rotation
        initial_version = rotation.version
        initial_current_membership = rotation.current_membership_id
        payment = self._payment(
            before=initial_version,
            membership=self.memberships[self.users[0].id],
        )
        self._snapshot(payment)

        rotation.refresh_from_db()
        self.assertEqual(rotation.version, initial_version)
        self.assertEqual(rotation.current_membership_id, initial_current_membership)


class TransactionAdminTests(TestCase):
    def test_transaction_models_are_registered_read_only(self):
        self.assertIsInstance(admin.site._registry[Payment], PaymentAdmin)
        self.assertIsInstance(
            admin.site._registry[PaymentParticipantSnapshot],
            PaymentParticipantSnapshotAdmin,
        )

        request = Mock()
        request.user = Mock(is_active=True, is_staff=True, is_superuser=True)
        payment_admin = admin.site._registry[Payment]
        snapshot_admin = admin.site._registry[PaymentParticipantSnapshot]

        self.assertTrue(payment_admin.has_view_permission(request))
        self.assertFalse(payment_admin.has_add_permission(request))
        self.assertFalse(payment_admin.has_change_permission(request))
        self.assertFalse(payment_admin.has_delete_permission(request))
        self.assertTrue(snapshot_admin.has_view_permission(request))
        self.assertFalse(snapshot_admin.has_add_permission(request))
        self.assertFalse(snapshot_admin.has_change_permission(request))
        self.assertFalse(snapshot_admin.has_delete_permission(request))


class PaymentValidationAndIdempotencyTests(TransactionModelTestCase):
    def test_normalized_request_uses_decimal_inr_and_canonical_notes(self):
        normalized = normalize_payment_request({
            'amount': '120',
            'notes': '  Chai and snacks  ',
            'idempotency_key': 'CaseSensitive-Key',
            'expected_rotation_version': '1',
        })

        self.assertEqual(normalized.amount, Decimal('120.00'))
        self.assertIsInstance(normalized.amount, Decimal)
        self.assertEqual(normalized.notes, 'Chai and snacks')
        self.assertEqual(normalized.idempotency_key, 'CaseSensitive-Key')
        self.assertEqual(normalized.expected_rotation_version, 1)
        self.assertEqual(normalized.currency, 'INR')

    def test_amount_validation_rejects_malformed_float_boolean_and_nonfinite_values(self):
        invalid_amounts = (
            '0',
            '-0.01',
            '10000.01',
            '1.001',
            'not-an-amount',
            '',
            True,
            120.0,
            Decimal('NaN'),
            Decimal('Infinity'),
        )

        for index, amount in enumerate(invalid_amounts):
            with self.subTest(amount=amount):
                with self.assertRaises(PaymentRequestValidationError):
                    normalize_payment_request({
                        'amount': amount,
                        'idempotency_key': f'amount-{index}',
                        'expected_rotation_version': 1,
                    })

    def test_equivalent_valid_amounts_normalize_identically(self):
        normalized_amounts = [
            normalize_payment_request({
                'amount': value,
                'idempotency_key': f'equivalent-{index}',
                'expected_rotation_version': 1,
            }).amount
            for index, value in enumerate(('120', '120.0', Decimal('120.00')))
        ]

        self.assertEqual(normalized_amounts, [Decimal('120.00')] * 3)

    def test_notes_handle_omitted_null_empty_whitespace_and_length(self):
        for index, notes in enumerate((None, '', '   ')):
            normalized = normalize_payment_request({
                'amount': '1.00',
                'notes': notes,
                'idempotency_key': f'blank-notes-{index}',
                'expected_rotation_version': 1,
            })
            self.assertIsNone(normalized.notes)

        normalized = normalize_payment_request({
            'amount': '1.00',
            'notes': '  meaningful note  ',
            'idempotency_key': 'meaningful-notes',
            'expected_rotation_version': 1,
        })
        self.assertEqual(normalized.notes, 'meaningful note')

        with self.assertRaises(PaymentRequestValidationError):
            normalize_payment_request({
                'amount': '1.00',
                'notes': 'x' * 501,
                'idempotency_key': 'notes-too-long-request',
                'expected_rotation_version': 1,
            })

    def test_idempotency_keys_are_case_sensitive_and_strictly_validated(self):
        upper = normalize_payment_request({
            'amount': '1.00',
            'idempotency_key': 'Token',
            'expected_rotation_version': 1,
        })
        lower = normalize_payment_request({
            'amount': '1.00',
            'idempotency_key': 'token',
            'expected_rotation_version': 1,
        })
        self.assertNotEqual(upper.idempotency_key, lower.idempotency_key)

        for index, key in enumerate(('', 'has space', 'has/slash', 'é', 'a' * 129)):
            with self.subTest(key=key):
                with self.assertRaises(PaymentRequestValidationError):
                    normalize_payment_request({
                        'amount': '1.00',
                        'idempotency_key': key,
                        'expected_rotation_version': 1,
                    })

    def test_expected_rotation_version_is_required_and_integer_only(self):
        invalid_payloads = (
            {},
            {'amount': '1.00', 'idempotency_key': 'missing-version'},
            {'amount': '1.00', 'idempotency_key': 'zero-version', 'expected_rotation_version': 0},
            {'amount': '1.00', 'idempotency_key': 'negative-version', 'expected_rotation_version': -1},
            {'amount': '1.00', 'idempotency_key': 'fractional-version', 'expected_rotation_version': 1.5},
            {'amount': '1.00', 'idempotency_key': 'boolean-version', 'expected_rotation_version': True},
            {'amount': '1.00', 'idempotency_key': 'malformed-version', 'expected_rotation_version': '1.5'},
        )

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(PaymentRequestValidationError):
                    normalize_payment_request(payload)

    def test_unexpected_client_controlled_fields_are_rejected(self):
        with self.assertRaises(PaymentRequestValidationError):
            normalize_payment_request({
                'amount': '1.00',
                'idempotency_key': 'unexpected-field',
                'expected_rotation_version': 1,
                'currency': 'INR',
                'payer_membership_id': str(self.memberships[self.users[0].id].pk),
                'status': 'confirmed',
                'participant_snapshots': [],
                'created_at': '2026-12-10T00:00:00Z',
                'next_payer': str(self.users[1].pk),
            })

    def test_new_key_returns_new_request_without_writes(self):
        request = normalize_payment_request({
            'amount': '120.00',
            'idempotency_key': 'new-request',
            'expected_rotation_version': 1,
        })
        before_payment_count = Payment.objects.count()
        before_snapshot_count = PaymentParticipantSnapshot.objects.count()

        result = check_payment_idempotency(self.group, self.users[0], request)

        self.assertEqual(result.status, IdempotencyStatus.NEW_REQUEST)
        self.assertIsNone(result.payment)
        self.assertEqual(Payment.objects.count(), before_payment_count)
        self.assertEqual(
            PaymentParticipantSnapshot.objects.count(),
            before_snapshot_count,
        )

    def test_identical_normalized_request_returns_original_payment_and_snapshots(self):
        payment = self._payment(notes='Chai and snacks', key='replay-key')
        snapshot = self._snapshot(payment)
        request = normalize_payment_request({
            'amount': '120',
            'notes': '  Chai and snacks  ',
            'idempotency_key': 'replay-key',
            'expected_rotation_version': 1,
        })

        result = check_payment_idempotency(self.group, self.users[0], request)

        self.assertEqual(result.status, IdempotencyStatus.AUTHORIZED_REPLAY)
        self.assertEqual(result.payment.pk, payment.pk)
        self.assertEqual(
            list(result.payment.participant_snapshots.all()),
            [snapshot],
        )

    def test_changed_request_data_returns_structured_conflict_without_payment(self):
        self._payment(notes='Original', key='conflict-key')
        request = normalize_payment_request({
            'amount': '121.00',
            'notes': 'Changed',
            'idempotency_key': 'conflict-key',
            'expected_rotation_version': 2,
        })

        result = check_payment_idempotency(self.group, self.users[0], request)

        self.assertEqual(result.status, IdempotencyStatus.CONFLICT)
        self.assertEqual(
            result.conflicting_fields,
            ('amount', 'notes', 'expected_rotation_version'),
        )
        self.assertIsNone(result.payment)

    def test_same_key_in_another_group_is_a_new_request(self):
        request = normalize_payment_request({
            'amount': '120.00',
            'idempotency_key': 'independent-key',
            'expected_rotation_version': 1,
        })
        self._payment(key='independent-key')

        result = check_payment_idempotency(
            self.other_group,
            self.users[2],
            request,
        )

        self.assertEqual(result.status, IdempotencyStatus.NEW_REQUEST)

    def test_unauthorized_requester_cannot_replay_or_learn_payment_details(self):
        payment = self._payment(key='private-replay-key')
        request = normalize_payment_request({
            'amount': '120.00',
            'idempotency_key': 'private-replay-key',
            'expected_rotation_version': 1,
        })

        result = check_payment_idempotency(self.group, self.users[1], request)

        self.assertEqual(result.status, IdempotencyStatus.UNAUTHORIZED)
        self.assertIsNone(result.payment)
        self.assertNotEqual(result.reason, str(payment.pk))

    def test_authorized_replay_succeeds_after_rotation_advances_and_wraps(self):
        payment = self._payment(key='later-replay-key')
        request = normalize_payment_request({
            'amount': '120.00',
            'idempotency_key': 'later-replay-key',
            'expected_rotation_version': 1,
        })
        rotation = initialize_group_rotation(self.group).rotation
        first_advance = advance_rotation(
            self.group.pk,
            rotation.version,
            rotation.current_membership_id,
        )
        advance_rotation(
            self.group.pk,
            first_advance.rotation.version,
            first_advance.rotation.current_membership_id,
        )

        result = check_payment_idempotency(self.group, self.users[0], request)

        self.assertEqual(result.status, IdempotencyStatus.AUTHORIZED_REPLAY)
        self.assertEqual(result.payment.pk, payment.pk)

    def test_original_payer_can_replay_historical_payment_after_exit_or_archive(self):
        payment = self._payment(key='historical-replay-key')
        request = normalize_payment_request({
            'amount': '120.00',
            'idempotency_key': 'historical-replay-key',
            'expected_rotation_version': 1,
        })
        payer_membership = self.memberships[self.users[0].id]
        payer_membership.status = GroupMembership.Status.EXITED
        payer_membership.save(update_fields=('status', 'exited_at'))
        self.group.status = Group.Status.ARCHIVED
        self.group.save(update_fields=('status', 'archived_at', 'updated_at'))

        result = check_payment_idempotency(self.group, self.users[0], request)

        self.assertEqual(result.status, IdempotencyStatus.AUTHORIZED_REPLAY)
        self.assertEqual(result.payment.pk, payment.pk)

    def test_replay_uses_persisted_snapshot_after_profile_change(self):
        payment = self._payment(key='snapshot-replay-key')
        snapshot = self._snapshot(payment)
        request = normalize_payment_request({
            'amount': '120.00',
            'idempotency_key': 'snapshot-replay-key',
            'expected_rotation_version': 1,
        })
        self.users[0].name = 'Current Profile Name'
        self.users[0].save()

        result = check_payment_idempotency(self.group, self.users[0], request)

        replay_snapshot = result.payment.participant_snapshots.get(pk=snapshot.pk)
        self.assertEqual(replay_snapshot.display_name_snapshot, snapshot.display_name_snapshot)


class PaymentConfirmationServiceTests(TransactionModelTestCase):
    def setUp(self):
        super().setUp()
        initialize_group_rotation(self.group)

    def _request(self, key='confirm-key', amount='120.00', notes='Chai and snacks', version=1):
        return normalize_payment_request({
            'amount': amount,
            'notes': notes,
            'idempotency_key': key,
            'expected_rotation_version': version,
        })

    def test_successful_confirmation_creates_payment_snapshots_and_advances_once(self):
        request = self._request()

        result = confirm_payment(self.users[0], self.group.pk, request)

        self.assertFalse(result.replayed)
        self.assertEqual(result.payment.amount, Decimal('120.00'))
        self.assertEqual(result.payment.currency, 'INR')
        self.assertEqual(result.payment.notes, 'Chai and snacks')
        self.assertEqual(result.payment.payer_membership_id, self.memberships[self.users[0].id].id)
        self.assertEqual(result.rotation_version_before, 1)
        self.assertEqual(result.rotation_version_after, 2)
        self.assertEqual(len(result.participant_snapshots), 2)
        self.assertEqual(
            [snapshot.rotation_position for snapshot in result.participant_snapshots],
            [0, 1],
        )
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(PaymentParticipantSnapshot.objects.count(), 2)

        rotation = self.group.rotation
        rotation.refresh_from_db()
        self.assertEqual(rotation.version, 2)
        self.assertEqual(rotation.current_membership_id, self.memberships[self.users[1].id].id)

    def test_non_current_payer_is_rejected_without_mutation(self):
        request = self._request(key='not-current-payer')

        with self.assertRaises(PaymentConfirmationError) as raised:
            confirm_payment(self.users[1], self.group.pk, request)

        self.assertEqual(raised.exception.reason, PaymentConfirmationReason.CURRENT_PAYER_MISMATCH)
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(self.group.rotation.version, 1)

    def test_nonmember_is_rejected_without_mutation(self):
        request = self._request(key='nonmember')

        with self.assertRaises(PaymentConfirmationError) as raised:
            confirm_payment(self.users[2], self.group.pk, request)

        self.assertEqual(raised.exception.reason, PaymentConfirmationReason.NOT_MEMBER)
        self.assertEqual(Payment.objects.count(), 0)

    def test_exited_member_cannot_create_new_payment(self):
        membership = self.memberships[self.users[0].id]
        membership.status = GroupMembership.Status.EXITED
        membership.save(update_fields=('status', 'exited_at'))

        with self.assertRaises(PaymentConfirmationError) as raised:
            confirm_payment(self.users[0], self.group.pk, self._request(key='exited-new'))

        self.assertEqual(raised.exception.reason, PaymentConfirmationReason.MEMBERSHIP_INACTIVE)
        self.assertEqual(Payment.objects.count(), 0)

    def test_archived_group_cannot_create_new_payment(self):
        self.group.status = Group.Status.ARCHIVED
        self.group.save(update_fields=('status', 'archived_at', 'updated_at'))

        with self.assertRaises(PaymentConfirmationError) as raised:
            confirm_payment(self.users[0], self.group.pk, self._request(key='archived-new'))

        self.assertEqual(raised.exception.reason, PaymentConfirmationReason.GROUP_UNAVAILABLE)
        self.assertEqual(Payment.objects.count(), 0)

    def test_stale_rotation_version_is_rejected_without_payment(self):
        with self.assertRaises(PaymentConfirmationError) as raised:
            confirm_payment(
                self.users[0],
                self.group.pk,
                self._request(key='stale-version', version=2),
            )

        self.assertEqual(raised.exception.reason, PaymentConfirmationReason.STALE_VERSION)
        self.assertEqual(Payment.objects.count(), 0)

    def test_uninitialized_rotation_is_rejected(self):
        with self.assertRaises(PaymentConfirmationError) as raised:
            confirm_payment(
                self.users[2],
                self.other_group.pk,
                self._request(key='uninitialized'),
            )

        self.assertEqual(raised.exception.reason, PaymentConfirmationReason.ROTATION_UNINITIALIZED)
        self.assertEqual(Payment.objects.count(), 0)

    def test_corrupt_rotation_is_rejected_without_payment(self):
        membership = self.other_memberships[self.users[2].id]
        GroupRotation.objects.create(
            group=self.other_group,
            current_membership=membership,
            version=1,
        )

        with self.assertRaises(PaymentConfirmationError) as raised:
            confirm_payment(self.users[2], self.other_group.pk, self._request(key='corrupt'))

        self.assertEqual(raised.exception.reason, PaymentConfirmationReason.ROTATION_INTEGRITY)
        self.assertEqual(Payment.objects.count(), 0)

    def test_identical_replay_returns_original_payment_without_advancing_again(self):
        request = self._request(key='same-replay')
        first = confirm_payment(self.users[0], self.group.pk, request)
        rotation = self.group.rotation
        rotation.refresh_from_db()
        version_after_first = rotation.version
        payment_created_at = first.payment.created_at

        replay = confirm_payment(self.users[0], self.group.pk, request)

        self.assertTrue(replay.replayed)
        self.assertEqual(replay.payment.pk, first.payment.pk)
        self.assertEqual(replay.payment.created_at, payment_created_at)
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(PaymentParticipantSnapshot.objects.count(), 2)
        rotation.refresh_from_db()
        self.assertEqual(rotation.version, version_after_first)

    def test_conflicting_replay_is_rejected_without_additional_records(self):
        confirm_payment(self.users[0], self.group.pk, self._request(key='conflict'))

        with self.assertRaises(PaymentConfirmationError) as raised:
            confirm_payment(
                self.users[0],
                self.group.pk,
                self._request(key='conflict', amount='121.00'),
            )

        self.assertEqual(raised.exception.reason, PaymentConfirmationReason.IDEMPOTENCY_CONFLICT)
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(PaymentParticipantSnapshot.objects.count(), 2)

    def test_unauthorized_replay_is_rejected_without_exposing_payment(self):
        first = confirm_payment(self.users[0], self.group.pk, self._request(key='private'))

        with self.assertRaises(PaymentConfirmationError) as raised:
            confirm_payment(self.users[1], self.group.pk, self._request(key='private'))

        self.assertEqual(raised.exception.reason, PaymentConfirmationReason.UNAUTHORIZED_REPLAY)
        self.assertEqual(Payment.objects.count(), 1)
        self.assertNotEqual(raised.exception.detail, str(first.payment.pk))

    def test_replay_succeeds_after_rotation_advances_and_wraps(self):
        request = self._request(key='cycle-replay')
        first = confirm_payment(self.users[0], self.group.pk, request)
        rotation = self.group.rotation
        rotation.refresh_from_db()
        advance_rotation(
            self.group.pk,
            rotation.version,
            rotation.current_membership_id,
        )

        replay = confirm_payment(self.users[0], self.group.pk, request)

        self.assertTrue(replay.replayed)
        self.assertEqual(replay.payment.pk, first.payment.pk)
        self.assertEqual(Payment.objects.count(), 1)

    def test_exited_original_payer_and_archived_group_can_replay_history(self):
        request = self._request(key='historical-confirm-replay')
        first = confirm_payment(self.users[0], self.group.pk, request)
        payer_membership = self.memberships[self.users[0].id]
        payer_membership.status = GroupMembership.Status.EXITED
        payer_membership.save(update_fields=('status', 'exited_at'))
        self.group.status = Group.Status.ARCHIVED
        self.group.save(update_fields=('status', 'archived_at', 'updated_at'))

        replay = confirm_payment(self.users[0], self.group.pk, request)

        self.assertTrue(replay.replayed)
        self.assertEqual(replay.payment.pk, first.payment.pk)
        self.assertEqual(Payment.objects.count(), 1)

    def test_snapshot_creation_failure_rolls_back_payment_and_rotation(self):
        with patch(
            'apps.transactions.services.PaymentParticipantSnapshot.objects.create',
            side_effect=ValidationError('forced snapshot failure'),
        ):
            with self.assertRaises(ValidationError):
                confirm_payment(self.users[0], self.group.pk, self._request(key='snapshot-failure'))

        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(PaymentParticipantSnapshot.objects.count(), 0)
        rotation = self.group.rotation
        rotation.refresh_from_db()
        self.assertEqual(rotation.version, 1)

    def test_advancement_failure_rolls_back_payment_and_snapshots(self):
        with patch(
            'apps.transactions.services.advance_rotation',
            side_effect=RotationAdvancementError('forced_failure', 'forced advancement failure'),
        ):
            with self.assertRaises(PaymentConfirmationError):
                confirm_payment(self.users[0], self.group.pk, self._request(key='advance-failure'))

        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(PaymentParticipantSnapshot.objects.count(), 0)
        rotation = self.group.rotation
        rotation.refresh_from_db()
        self.assertEqual(rotation.version, 1)

    def test_exception_after_successful_advancement_rolls_back_everything(self):
        from apps.rotations.services import advance_rotation as real_advance_rotation

        def advance_then_fail(*args, **kwargs):
            real_advance_rotation(*args, **kwargs)
            raise RuntimeError('forced post-advancement failure')

        with patch(
            'apps.transactions.services.advance_rotation',
            side_effect=advance_then_fail,
        ):
            with self.assertRaises(RuntimeError):
                confirm_payment(self.users[0], self.group.pk, self._request(key='post-advance-failure'))

        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(PaymentParticipantSnapshot.objects.count(), 0)
        rotation = self.group.rotation
        rotation.refresh_from_db()
        self.assertEqual(rotation.version, 1)


class PaymentConfirmationConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.users = [
            User.objects.create(
                email=f'concurrent-payment-{index}@example.com',
                name=f'Concurrent Payment User {index}',
            )
            for index in range(1, 4)
        ]
        self.group = Group.objects.create(
            group_key=generate_canonical_group_key([user.id for user in self.users[:2]]),
            created_by=self.users[0],
            first_payer=self.users[0],
        )
        GroupMembership.objects.bulk_create([
            GroupMembership(group=self.group, user=user)
            for user in self.users[:2]
        ])
        self.memberships = {
            membership.user_id: membership
            for membership in GroupMembership.objects.filter(group=self.group)
        }
        initialize_group_rotation(self.group)

    def _payload(self, key, amount='120.00'):
        return normalize_payment_request({
            'amount': amount,
            'notes': 'Concurrent payment',
            'idempotency_key': key,
            'expected_rotation_version': 1,
        })

    def _confirm_worker(self, user_id, key, barrier, amount='120.00'):
        close_old_connections()
        try:
            barrier.wait(timeout=20)
            result = confirm_payment(
                User.objects.get(pk=user_id),
                self.group.pk,
                self._payload(key, amount=amount),
            )
            return ('success', result.replayed, str(result.payment.pk))
        except PaymentConfirmationError as exc:
            return ('error', exc.reason)
        finally:
            close_old_connections()

    def _run_two_confirmations(self, key, amount_a='120.00', amount_b='120.00'):
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    self._confirm_worker,
                    self.users[0].pk,
                    key,
                    barrier,
                    amount,
                )
                for amount in (amount_a, amount_b)
            ]
            return [future.result(timeout=40) for future in futures]

    def test_same_key_identical_requests_create_once_and_replay_once(self):
        results = self._run_two_confirmations('same-key')

        self.assertCountEqual(
            [result[0:2] for result in results],
            [('success', False), ('success', True)],
        )
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(PaymentParticipantSnapshot.objects.count(), 2)
        self.assertEqual(GroupRotation.objects.get(group=self.group).version, 2)

    def test_same_key_conflicting_requests_create_once_and_conflict_once(self):
        results = self._run_two_confirmations(
            'conflicting-key',
            amount_a='120.00',
            amount_b='121.00',
        )

        self.assertEqual(
            sorted(result[0] for result in results),
            ['error', 'success'],
        )
        self.assertIn(
            ('error', PaymentConfirmationReason.IDEMPOTENCY_CONFLICT),
            results,
        )
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(GroupRotation.objects.get(group=self.group).version, 2)

    def test_different_keys_with_same_version_allow_only_one_confirmation(self):
        barrier = Barrier(2)
        close_old_connections()
        try:
            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = [
                    executor.submit(
                        self._confirm_worker,
                        self.users[0].pk,
                        key,
                        barrier,
                    )
                    for key in ('version-key-a', 'version-key-b')
                ]
                results = [future.result(timeout=40) for future in futures]
        finally:
            close_old_connections()

        self.assertEqual(sorted(result[0] for result in results), ['error', 'success'])
        error_reasons = [result[1] for result in results if result[0] == 'error']
        self.assertIn(
            error_reasons[0],
            (
                PaymentConfirmationReason.STALE_VERSION,
                PaymentConfirmationReason.CURRENT_PAYER_MISMATCH,
            ),
        )
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(GroupRotation.objects.get(group=self.group).version, 2)

    def test_confirmation_racing_with_membership_exit_has_no_partial_commit(self):
        barrier = Barrier(2)

        def exit_worker():
            close_old_connections()
            try:
                barrier.wait(timeout=20)
                result = leave_group(
                    User.objects.get(pk=self.users[0].pk),
                    self.group.pk,
                )
                return ('leave', result.status)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            confirm_future = executor.submit(
                self._confirm_worker,
                self.users[0].pk,
                'exit-race-key',
                barrier,
            )
            exit_future = executor.submit(exit_worker)
            confirm_result = confirm_future.result(timeout=40)
            exit_result = exit_future.result(timeout=40)

        self.assertEqual(exit_result, ('leave', 'exited'))
        self.assertIn(confirm_result[0], ('success', 'error'))
        self.assertEqual(Payment.objects.count(), 1 if confirm_result[0] == 'success' else 0)
        self.assertEqual(
            GroupRotation.objects.get(group=self.group).version,
            2 if confirm_result[0] == 'success' else 1,
        )
        self.assertEqual(
            GroupMembership.objects.get(
                group=self.group,
                user=self.users[0],
            ).status,
            GroupMembership.Status.EXITED,
        )

    def test_payment_first_then_exit_advances_once_and_preserves_history(self):
        confirmation = confirm_payment(
            self.users[0],
            self.group.pk,
            self._payload('payment-before-exit'),
        )
        exit_result = leave_group(self.users[0], self.group.pk)

        self.assertFalse(confirmation.replayed)
        self.assertEqual(exit_result.status, 'exited')
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(PaymentParticipantSnapshot.objects.count(), 2)
        self.assertEqual(GroupRotation.objects.get(group=self.group).version, 2)
        self.assertEqual(
            GroupMembership.objects.get(group=self.group, user=self.users[0]).status,
            GroupMembership.Status.EXITED,
        )

    def test_exit_first_blocks_subsequent_payment_without_advancement(self):
        exit_result = leave_group(self.users[0], self.group.pk)

        with self.assertRaises(PaymentConfirmationError) as raised:
            confirm_payment(
                self.users[1],
                self.group.pk,
                self._payload('payment-after-exit'),
            )

        self.assertEqual(exit_result.status, 'exited')
        self.assertEqual(raised.exception.reason, PaymentConfirmationReason.GROUP_UNAVAILABLE)
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(GroupRotation.objects.get(group=self.group).version, 1)
