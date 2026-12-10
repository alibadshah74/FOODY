import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, close_old_connections, transaction
from django.db.models import Q
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User

from .models import Friendship
from .services import are_accepted_friends


class FriendshipModelTests(TestCase):
    def setUp(self):
        self.sender = User.objects.create_user(
            email='sender@example.com',
            password='safe-password-123',
            name='Sender User',
        )
        self.receiver = User.objects.create_user(
            email='receiver@example.com',
            password='safe-password-123',
            name='Receiver User',
        )

    def test_friendship_uses_uuid_and_defaults_to_pending(self):
        friendship = Friendship.objects.create(
            sender=self.sender,
            receiver=self.receiver,
        )

        self.assertIsInstance(friendship.id, uuid.UUID)
        self.assertEqual(friendship.status, Friendship.Status.PENDING)
        self.assertIsNotNone(friendship.created_at)
        self.assertIsNotNone(friendship.updated_at)

    def test_status_choices_include_pending_accepted_and_rejected(self):
        self.assertEqual(
            Friendship.Status.values,
            ['pending', 'accepted', 'rejected'],
        )

    def test_database_constraint_rejects_self_friendship(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Friendship.objects.create(
                    sender=self.sender,
                    receiver=self.sender,
                )

    def test_database_constraint_rejects_duplicate_friendship_in_same_order(self):
        Friendship.objects.create(sender=self.sender, receiver=self.receiver)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Friendship.objects.create(
                    sender=self.sender,
                    receiver=self.receiver,
                )

    def test_database_constraint_rejects_duplicate_friendship_in_reverse_order(self):
        Friendship.objects.create(sender=self.sender, receiver=self.receiver)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Friendship.objects.create(
                    sender=self.receiver,
                    receiver=self.sender,
                )

    def test_different_user_pair_is_allowed(self):
        other_user = User.objects.create_user(
            email='other@example.com',
            password='safe-password-123',
            name='Other User',
        )

        friendship = Friendship.objects.create(
            sender=self.sender,
            receiver=other_user,
            status=Friendship.Status.ACCEPTED,
        )

        self.assertEqual(friendship.status, Friendship.Status.ACCEPTED)


class FriendshipConstraintConcurrencyTests(TransactionTestCase):
    def test_concurrent_same_pair_creates_only_one_friendship(self):
        sender = User.objects.create(
            email='concurrent-sender@example.com',
            name='Concurrent Sender',
        )
        receiver = User.objects.create(
            email='concurrent-receiver@example.com',
            name='Concurrent Receiver',
        )
        barrier = Barrier(2)

        def create_friendship():
            close_old_connections()
            try:
                with transaction.atomic():
                    barrier.wait(timeout=10)
                    Friendship.objects.create(
                        sender=sender,
                        receiver=receiver,
                        status=Friendship.Status.PENDING,
                    )
                return 'created'
            except IntegrityError:
                return 'conflict'
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: create_friendship(), (1, 2)))

        self.assertCountEqual(results, ('created', 'conflict'))
        self.assertEqual(
            Friendship.objects.filter(sender=sender, receiver=receiver).count(),
            1,
        )


class FriendRequestApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.sender = User.objects.create(
            email='request-sender@example.com',
            name='Request Sender',
        )
        self.receiver = User.objects.create(
            email='request-receiver@example.com',
            name='Request Receiver',
        )
        self.inactive_receiver = User.objects.create(
            email='inactive-receiver@example.com',
            name='Inactive Receiver',
            is_active=False,
        )
        self.client.force_authenticate(user=self.sender)

    def _send_request(self, receiver_id=None):
        return self.client.post(
            '/api/v1/friend-requests/',
            {'receiver_id': str(receiver_id or self.receiver.id)},
            format='json',
        )

    def test_authenticated_user_can_send_friend_request(self):
        response = self._send_request()

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data['success'])
        self.assertEqual(response.data['data']['sender_id'], str(self.sender.id))
        self.assertEqual(response.data['data']['receiver_id'], str(self.receiver.id))
        self.assertEqual(response.data['data']['status'], Friendship.Status.PENDING)
        self.assertTrue(
            Friendship.objects.filter(
                sender=self.sender,
                receiver=self.receiver,
                status=Friendship.Status.PENDING,
            ).exists()
        )

    def test_request_rejects_invalid_or_inactive_receivers(self):
        for receiver_id in (uuid.uuid4(), self.inactive_receiver.id, 'not-a-uuid'):
            with self.subTest(receiver_id=receiver_id):
                response = self._send_request(receiver_id)
                self.assertEqual(response.status_code, 400)
                self.assertFalse(response.data['success'])

    def test_request_rejects_self_requests(self):
        response = self._send_request(self.sender.id)

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.data['success'])
        self.assertFalse(Friendship.objects.exists())

    def test_request_rejects_duplicate_pending_requests(self):
        self._send_request()

        response = self._send_request()

        self.assertEqual(response.status_code, 409)
        self.assertFalse(response.data['success'])
        self.assertEqual(Friendship.objects.count(), 1)

    def test_request_rejects_reverse_pending_requests(self):
        Friendship.objects.create(
            sender=self.receiver,
            receiver=self.sender,
            status=Friendship.Status.PENDING,
        )

        response = self._send_request()

        self.assertEqual(response.status_code, 409)
        self.assertFalse(response.data['success'])
        self.assertEqual(Friendship.objects.count(), 1)

    def test_request_rejects_users_who_are_already_friends(self):
        Friendship.objects.create(
            sender=self.receiver,
            receiver=self.sender,
            status=Friendship.Status.ACCEPTED,
        )

        response = self._send_request()

        self.assertEqual(response.status_code, 409)
        self.assertFalse(response.data['success'])
        self.assertEqual(Friendship.objects.count(), 1)

    def test_request_reopens_a_rejected_friendship(self):
        rejected = Friendship.objects.create(
            sender=self.receiver,
            receiver=self.sender,
            status=Friendship.Status.REJECTED,
        )

        response = self._send_request()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['success'])
        rejected.refresh_from_db()
        self.assertEqual(rejected.sender_id, self.sender.id)
        self.assertEqual(rejected.receiver_id, self.receiver.id)
        self.assertEqual(rejected.status, Friendship.Status.PENDING)
        self.assertEqual(Friendship.objects.count(), 1)

    def test_request_requires_authentication(self):
        self.client.force_authenticate(user=None)

        response = self._send_request()

        self.assertEqual(response.status_code, 401)
        self.assertFalse(response.data['success'])

    def test_cookie_authenticated_request_requires_csrf(self):
        self.client.force_authenticate(user=None)
        token = AccessToken.for_user(self.sender)
        token['session_version'] = str(self.sender.auth_session_version)
        self.client.cookies[settings.AUTH_COOKIE_NAME] = str(token)

        response = self._send_request()

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.data['success'])

    @override_settings(
        REST_FRAMEWORK={
            **settings.REST_FRAMEWORK,
            'DEFAULT_THROTTLE_RATES': {
                **settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'],
                'friend_request': '1/minute',
            },
        }
    )
    def test_request_is_throttled(self):
        cache.clear()

        first_response = self._send_request()
        second_response = self._send_request(self.inactive_receiver.id)

        self.assertEqual(first_response.status_code, 201)
        self.assertEqual(second_response.status_code, 429)
        self.assertFalse(second_response.data['success'])


class FriendRequestDecisionApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.sender = User.objects.create(
            email='decision-sender@example.com',
            name='Decision Sender',
        )
        self.receiver = User.objects.create(
            email='decision-receiver@example.com',
            name='Decision Receiver',
        )
        self.other_user = User.objects.create(
            email='decision-other@example.com',
            name='Decision Other',
        )

    def _pending_request(self):
        return Friendship.objects.create(
            sender=self.sender,
            receiver=self.receiver,
            status=Friendship.Status.PENDING,
        )

    def _decision(self, action, friendship_id, user):
        self.client.force_authenticate(user=user)
        return self.client.post(
            f'/api/v1/friend-requests/{friendship_id}/{action}/',
            format='json',
        )

    def test_original_receiver_can_accept_pending_request(self):
        friendship = self._pending_request()

        response = self._decision('accept', friendship.id, self.receiver)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['success'])
        self.assertEqual(response.data['data']['status'], Friendship.Status.ACCEPTED)
        friendship.refresh_from_db()
        self.assertEqual(friendship.status, Friendship.Status.ACCEPTED)
        self.assertTrue(
            Friendship.objects.filter(
                Q(sender=self.sender, receiver=self.receiver)
                | Q(sender=self.receiver, receiver=self.sender),
                status=Friendship.Status.ACCEPTED,
            ).exists()
        )

    def test_original_receiver_can_reject_pending_request(self):
        friendship = self._pending_request()

        response = self._decision('reject', friendship.id, self.receiver)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['success'])
        self.assertEqual(response.data['data']['status'], Friendship.Status.REJECTED)
        friendship.refresh_from_db()
        self.assertEqual(friendship.status, Friendship.Status.REJECTED)

    def test_sender_and_other_users_cannot_decide_the_request(self):
        friendship = self._pending_request()

        for user in (self.sender, self.other_user):
            for action in ('accept', 'reject'):
                with self.subTest(user=user.email, action=action):
                    response = self._decision(action, friendship.id, user)
                    self.assertEqual(response.status_code, 403)
                    self.assertFalse(response.data['success'])

        friendship.refresh_from_db()
        self.assertEqual(friendship.status, Friendship.Status.PENDING)

    def test_decision_returns_not_found_for_unknown_request(self):
        response = self._decision('accept', uuid.uuid4(), self.receiver)

        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.data['success'])

    def test_repeated_decisions_are_rejected(self):
        accepted = self._pending_request()
        first_accept = self._decision('accept', accepted.id, self.receiver)
        repeated_accept = self._decision('accept', accepted.id, self.receiver)
        reject_after_accept = self._decision('reject', accepted.id, self.receiver)

        self.assertEqual(first_accept.status_code, 200)
        self.assertEqual(repeated_accept.status_code, 409)
        self.assertEqual(reject_after_accept.status_code, 409)

        rejected = Friendship.objects.create(
            sender=self.sender,
            receiver=self.other_user,
            status=Friendship.Status.REJECTED,
        )
        repeated_reject = self._decision('reject', rejected.id, self.other_user)
        self.assertEqual(repeated_reject.status_code, 409)

    def test_decision_requires_csrf_for_cookie_authentication(self):
        friendship = self._pending_request()
        token = AccessToken.for_user(self.receiver)
        token['session_version'] = str(self.receiver.auth_session_version)
        self.client.cookies[settings.AUTH_COOKIE_NAME] = str(token)

        response = self.client.post(
            f'/api/v1/friend-requests/{friendship.id}/accept/',
            format='json',
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.data['success'])


class FriendshipListingApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create(
            email='listing-user@example.com',
            name='Listing User',
        )
        self.friend_one = User.objects.create(
            email='friend-one@example.com',
            name='Friend One',
        )
        self.friend_two = User.objects.create(
            email='friend-two@example.com',
            name='Friend Two',
        )
        self.incoming_sender = User.objects.create(
            email='incoming-sender@example.com',
            name='Incoming Sender',
        )
        self.outgoing_receiver = User.objects.create(
            email='outgoing-receiver@example.com',
            name='Outgoing Receiver',
        )
        self.unrelated_one = User.objects.create(
            email='unrelated-one@example.com',
            name='Unrelated One',
        )
        self.unrelated_two = User.objects.create(
            email='unrelated-two@example.com',
            name='Unrelated Two',
        )
        self.client.force_authenticate(user=self.user)

    def test_friends_returns_only_accepted_relationships_in_both_directions(self):
        first_friendship = Friendship.objects.create(
            sender=self.user,
            receiver=self.friend_one,
            status=Friendship.Status.ACCEPTED,
        )
        second_friendship = Friendship.objects.create(
            sender=self.friend_two,
            receiver=self.user,
            status=Friendship.Status.ACCEPTED,
        )
        Friendship.objects.create(
            sender=self.incoming_sender,
            receiver=self.user,
            status=Friendship.Status.PENDING,
        )
        Friendship.objects.create(
            sender=self.user,
            receiver=self.outgoing_receiver,
            status=Friendship.Status.REJECTED,
        )
        Friendship.objects.create(
            sender=self.unrelated_one,
            receiver=self.unrelated_two,
            status=Friendship.Status.ACCEPTED,
        )

        response = self.client.get('/api/v1/friends/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['count'], 2)
        results = response.data['data']['results']
        self.assertEqual({item['id'] for item in results}, {
            str(first_friendship.id),
            str(second_friendship.id),
        })
        self.assertEqual(
            {item['other_user']['id'] for item in results},
            {str(self.friend_one.id), str(self.friend_two.id)},
        )
        for item in results:
            self.assertEqual(item['status'], Friendship.Status.ACCEPTED)
            self.assertIn('created_at', item)
            self.assertIn('updated_at', item)
            self.assertNotIn('email', item['other_user'])
            self.assertNotIn('password', item['other_user'])

    def test_pending_request_lists_filter_by_direction_and_exclude_rejected(self):
        incoming = Friendship.objects.create(
            sender=self.incoming_sender,
            receiver=self.user,
            status=Friendship.Status.PENDING,
        )
        outgoing = Friendship.objects.create(
            sender=self.user,
            receiver=self.outgoing_receiver,
            status=Friendship.Status.PENDING,
        )
        Friendship.objects.create(
            sender=self.friend_one,
            receiver=self.user,
            status=Friendship.Status.REJECTED,
        )
        Friendship.objects.create(
            sender=self.user,
            receiver=self.friend_two,
            status=Friendship.Status.REJECTED,
        )

        received_response = self.client.get(
            '/api/v1/friend-requests/?direction=received'
        )
        sent_response = self.client.get(
            '/api/v1/friend-requests/?direction=sent'
        )

        self.assertEqual(received_response.status_code, 200)
        self.assertEqual(sent_response.status_code, 200)
        self.assertEqual(received_response.data['data']['count'], 1)
        self.assertEqual(sent_response.data['data']['count'], 1)
        self.assertEqual(
            received_response.data['data']['results'][0]['id'],
            str(incoming.id),
        )
        self.assertEqual(
            received_response.data['data']['results'][0]['other_user']['id'],
            str(self.incoming_sender.id),
        )
        self.assertEqual(
            sent_response.data['data']['results'][0]['id'],
            str(outgoing.id),
        )
        self.assertEqual(
            sent_response.data['data']['results'][0]['other_user']['id'],
            str(self.outgoing_receiver.id),
        )

    def test_listing_requires_a_valid_pending_direction(self):
        for query in ('', '?direction=invalid'):
            with self.subTest(query=query):
                response = self.client.get(f'/api/v1/friend-requests/{query}')
                self.assertEqual(response.status_code, 400)
                self.assertFalse(response.data['success'])

    def test_listings_are_paginated_and_have_deterministic_page_metadata(self):
        for index in range(21):
            other_user = User.objects.create(
                email=f'page-friend-{index}@example.com',
                name=f'Page Friend {index:02d}',
            )
            Friendship.objects.create(
                sender=self.user,
                receiver=other_user,
                status=Friendship.Status.ACCEPTED,
            )

        response = self.client.get('/api/v1/friends/?page_size=2&page=2')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['count'], 21)
        self.assertEqual(len(response.data['data']['results']), 2)
        self.assertIsNotNone(response.data['data']['next'])
        self.assertIsNotNone(response.data['data']['previous'])

    def test_listings_do_not_expose_unrelated_friendships(self):
        unrelated = Friendship.objects.create(
            sender=self.unrelated_one,
            receiver=self.unrelated_two,
            status=Friendship.Status.ACCEPTED,
        )

        friends_response = self.client.get('/api/v1/friends/')
        sent_response = self.client.get(
            '/api/v1/friend-requests/?direction=sent'
        )

        self.assertEqual(friends_response.status_code, 200)
        self.assertEqual(sent_response.status_code, 200)
        self.assertNotIn(
            str(unrelated.id),
            {item['id'] for item in friends_response.data['data']['results']},
        )
        self.assertEqual(sent_response.data['data']['count'], 0)

    def test_listings_require_authentication(self):
        self.client.force_authenticate(user=None)

        friends_response = self.client.get('/api/v1/friends/')
        requests_response = self.client.get(
            '/api/v1/friend-requests/?direction=received'
        )

        self.assertEqual(friends_response.status_code, 401)
        self.assertEqual(requests_response.status_code, 401)
        self.assertFalse(friends_response.data['success'])
        self.assertFalse(requests_response.data['success'])


class FriendRemovalApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create(
            email='removal-user@example.com',
            name='Removal User',
        )
        self.friend = User.objects.create(
            email='removal-friend@example.com',
            name='Removal Friend',
        )
        self.unrelated = User.objects.create(
            email='removal-unrelated@example.com',
            name='Removal Unrelated',
        )
        self.client.force_authenticate(user=self.user)

    def _accepted_friendship(self):
        return Friendship.objects.create(
            sender=self.user,
            receiver=self.friend,
            status=Friendship.Status.ACCEPTED,
        )

    def _delete(self, friendship_id, user=None):
        self.client.force_authenticate(user=user or self.user)
        return self.client.delete(f'/api/v1/friends/{friendship_id}/')

    def test_either_participant_can_remove_accepted_friendship(self):
        first = self._accepted_friendship()
        self.assertTrue(are_accepted_friends(self.user, self.friend))

        first_response = self._delete(first.id, self.user)

        self.assertEqual(first_response.status_code, 200)
        self.assertTrue(first_response.data['success'])
        self.assertIsNone(first_response.data['data'])
        self.assertFalse(Friendship.objects.filter(pk=first.id).exists())
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
        self.assertTrue(User.objects.filter(pk=self.friend.pk).exists())
        self.assertFalse(are_accepted_friends(self.user, self.friend))
        self.assertEqual(
            self.client.get('/api/v1/friends/').data['data']['count'],
            0,
        )

        second = self._accepted_friendship()
        second_response = self._delete(second.id, self.friend)

        self.assertEqual(second_response.status_code, 200)
        self.assertFalse(Friendship.objects.filter(pk=second.id).exists())

    def test_unrelated_user_cannot_remove_friendship(self):
        friendship = self._accepted_friendship()

        response = self._delete(friendship.id, self.unrelated)

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.data['success'])
        self.assertTrue(Friendship.objects.filter(pk=friendship.id).exists())

    def test_only_accepted_friendships_can_be_removed(self):
        pending = Friendship.objects.create(
            sender=self.user,
            receiver=self.friend,
            status=Friendship.Status.PENDING,
        )

        response = self._delete(pending.id)

        self.assertEqual(response.status_code, 409)
        self.assertFalse(response.data['success'])
        self.assertTrue(Friendship.objects.filter(pk=pending.id).exists())

    def test_remove_returns_not_found_for_unknown_friendship(self):
        response = self._delete(uuid.uuid4())

        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.data['success'])

    def test_removed_friend_can_be_requested_again(self):
        friendship = self._accepted_friendship()
        self.assertEqual(self._delete(friendship.id).status_code, 200)

        response = self.client.post(
            '/api/v1/friend-requests/',
            {'receiver_id': str(self.friend.id)},
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['data']['status'], Friendship.Status.PENDING)
        self.assertTrue(
            Friendship.objects.filter(
                sender=self.user,
                receiver=self.friend,
                status=Friendship.Status.PENDING,
            ).exists()
        )

    def test_removal_requires_csrf_for_cookie_authentication(self):
        friendship = self._accepted_friendship()
        self.client.force_authenticate(user=None)
        token = AccessToken.for_user(self.user)
        token['session_version'] = str(self.user.auth_session_version)
        self.client.cookies[settings.AUTH_COOKIE_NAME] = str(token)

        response = self.client.delete(
            f'/api/v1/friends/{friendship.id}/'
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.data['success'])
