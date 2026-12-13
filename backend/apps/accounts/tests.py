import base64
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.core import mail
from django.contrib.auth.tokens import default_token_generator
from django.db import IntegrityError, transaction
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework.views import APIView
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken
from rest_framework_simplejwt.utils import aware_utcnow, datetime_to_epoch
from cloudinary_storage import app_settings as cloudinary_app_settings
from cloudinary_storage.storage import MediaCloudinaryStorage

from apps.friendships.models import Friendship

from .authentication import CookieJWTAuthentication
from .models import User


class CloudinaryStorageContractTests(TestCase):
    """Exercise the production storage adapter without making network calls."""

    def test_signed_upload_and_delete_use_image_public_ids(self):
        with patch.object(cloudinary_app_settings, 'PREFIX', ''):
            storage = MediaCloudinaryStorage(tag='foody-media')

            with patch('cloudinary_storage.storage.cloudinary.uploader.upload') as upload:
                upload.return_value = {
                    'public_id': 'foody/profile_photos/avatar-123',
                }
                saved_name = storage.save(
                    'foody/profile_photos/avatar-123.webp',
                    ContentFile(b'normalized-webp-bytes'),
                )

            self.assertEqual(saved_name, 'foody/profile_photos/avatar-123')
            upload.assert_called_once()
            upload_options = upload.call_args.kwargs
            self.assertEqual(upload_options['resource_type'], 'image')
            self.assertEqual(upload_options['folder'], 'foody/profile_photos')
            self.assertEqual(upload_options['tags'], 'foody-media')
            self.assertIn(
                '/image/upload/',
                storage.url(saved_name),
            )
            self.assertTrue(storage.url(saved_name).endswith('/foody/profile_photos/avatar-123'))

            with patch('cloudinary_storage.storage.cloudinary.uploader.destroy') as destroy:
                destroy.return_value = {'result': 'ok'}
                self.assertTrue(storage.delete(saved_name))

            destroy.assert_called_once_with(
                saved_name,
                invalidate=True,
                resource_type='image',
            )


class UserManagerTests(TestCase):
    def test_create_user_uses_uuid_and_normalizes_email(self):
        user = User.objects.create_user(
            email='  Person@Example.COM ',
            password='safe-password-123',
            name='Person Example',
        )

        self.assertIsInstance(user.id, uuid.UUID)
        self.assertEqual(user.email, 'person@example.com')
        self.assertEqual(user.name, 'Person Example')
        self.assertTrue(user.check_password('safe-password-123'))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_email_is_unique_at_database_level(self):
        User.objects.create_user(
            email='person@example.com',
            password='safe-password-123',
            name='First Person',
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    email='PERSON@example.com',
                    password='safe-password-456',
                    name='Second Person',
                )

    def test_database_constraint_rejects_case_variant_even_when_save_is_bypassed(self):
        User.objects.bulk_create([
            User(
                email='person@example.com',
                password='not-a-real-hash',
                name='First Person',
            ),
        ])

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.bulk_create([
                    User(
                        email='PERSON@EXAMPLE.COM',
                        password='not-a-real-hash',
                        name='Second Person',
                    ),
                ])

    def test_create_superuser_sets_required_flags(self):
        user = User.objects.create_superuser(
            email='admin@example.com',
            password='safe-password-123',
            name='Foody Admin',
        )

        self.assertTrue(user.is_active)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)


class RegistrationApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_registration_creates_account_with_normalized_email_and_hashed_password(self):
        response = self.client.post(
            '/api/v1/accounts/register/',
            {
                'name': '  Person Example  ',
                'email': '  Person@Example.COM ',
                'password': 'a-strong-registration-password-123',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data['success'])
        self.assertEqual(response.data['message'], 'Account created successfully.')
        self.assertNotIn('password', response.data['data'])

        user = User.objects.get(email='person@example.com')
        self.assertEqual(response.data['data']['id'], str(user.id))
        self.assertEqual(response.data['data']['name'], 'Person Example')
        self.assertEqual(response.data['data']['email'], 'person@example.com')
        self.assertIsNone(response.data['data']['profile_image'])
        self.assertTrue(response.data['data']['is_active'])
        self.assertTrue(user.check_password('a-strong-registration-password-123'))
        self.assertNotEqual(user.password, 'a-strong-registration-password-123')

    def test_registration_accepts_optional_profile_image(self):
        image = SimpleUploadedFile(
            'avatar.png',
            base64.b64decode(
                'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
            ),
            content_type='image/png',
        )

        response = self.client.post(
            '/api/v1/accounts/register/',
            {
                'name': 'Image Person',
                'email': 'image@example.com',
                'password': 'a-strong-registration-password-123',
                'profile_image': image,
            },
            format='multipart',
        )

        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email='image@example.com')
        self.assertTrue(user.profile_image.name.startswith('foody/profile_photos/'))

    def test_duplicate_registration_is_rejected_without_creating_another_account(self):
        User.objects.create_user(
            email='person@example.com',
            password='a-strong-registration-password-123',
            name='Existing Person',
        )

        response = self.client.post(
            '/api/v1/accounts/register/',
            {
                'name': 'New Person',
                'email': 'PERSON@EXAMPLE.COM',
                'password': 'a-strong-registration-password-123',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.data['success'])
        self.assertEqual(response.data['error']['code'], 'validation_error')
        self.assertIn('email', response.data['error']['details'])
        self.assertEqual(User.objects.count(), 1)

    def test_invalid_input_is_rejected_without_persisting_a_user(self):
        response = self.client.post(
            '/api/v1/accounts/register/',
            {
                'name': 'Password Person',
                'email': 'password@example.com',
                'password': 'short',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.data['success'])
        self.assertIn('password', response.data['error']['details'])
        self.assertFalse(User.objects.filter(email='password@example.com').exists())


class LoginApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        cache.clear()
        self.password = 'a-strong-login-password-123'
        self.user = User.objects.create_user(
            email='person@example.com',
            password=self.password,
            name='Person Example',
        )

    def _csrf_token(self):
        response = self.client.get('/api/v1/accounts/csrf/')
        self.assertEqual(response.status_code, 200)
        return response.data['data']['csrf_token']

    def test_login_returns_safe_user_data_and_sets_jwt_cookies(self):
        response = self.client.post(
            '/api/v1/accounts/login/',
            {'email': 'PERSON@EXAMPLE.COM', 'password': self.password},
            format='json',
            HTTP_X_CSRFTOKEN=self._csrf_token(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['success'])
        self.assertEqual(response.data['message'], 'Login successful.')
        self.assertEqual(response.data['data']['id'], str(self.user.id))
        self.assertEqual(response.data['data']['email'], self.user.email)
        self.assertNotIn('password', response.data['data'])
        self.assertNotIn('access', response.data['data'])
        self.assertNotIn('refresh', response.data['data'])

        access_cookie = response.cookies[settings.AUTH_COOKIE_NAME]
        refresh_cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        self.assertTrue(access_cookie['httponly'])
        self.assertTrue(refresh_cookie['httponly'])
        self.assertEqual(access_cookie['samesite'], settings.AUTH_COOKIE_SAMESITE)
        self.assertEqual(refresh_cookie['samesite'], settings.REFRESH_COOKIE_SAMESITE)
        self.assertEqual(access_cookie['path'], settings.AUTH_COOKIE_PATH)
        self.assertEqual(refresh_cookie['path'], settings.REFRESH_COOKIE_PATH)
        self.assertEqual(
            int(access_cookie['max-age']),
            int(settings.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'].total_seconds()),
        )
        self.assertEqual(
            int(refresh_cookie['max-age']),
            int(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds()),
        )

    @override_settings(AUTH_COOKIE_SECURE=True, REFRESH_COOKIE_SECURE=True)
    def test_login_cookies_are_secure_when_configured(self):
        response = self.client.post(
            '/api/v1/accounts/login/',
            {'email': self.user.email, 'password': self.password},
            format='json',
            HTTP_X_CSRFTOKEN=self._csrf_token(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.cookies[settings.AUTH_COOKIE_NAME]['secure'])
        self.assertTrue(response.cookies[settings.REFRESH_COOKIE_NAME]['secure'])
        self.assertTrue(response.cookies[settings.AUTH_COOKIE_NAME]['httponly'])
        self.assertTrue(response.cookies[settings.REFRESH_COOKIE_NAME]['httponly'])

    def test_invalid_credentials_return_generic_authentication_error(self):
        response = self.client.post(
            '/api/v1/accounts/login/',
            {'email': self.user.email, 'password': 'wrong-password-123'},
            format='json',
            HTTP_X_CSRFTOKEN=self._csrf_token(),
        )

        self.assertEqual(response.status_code, 401)
        self.assertFalse(response.data['success'])
        self.assertEqual(response.data['error']['code'], 'authentication_error')
        self.assertEqual(
            response.data['error']['message'],
            'Authentication credentials were not provided or are invalid.',
        )
        self.assertNotIn(settings.AUTH_COOKIE_NAME, response.cookies)
        self.assertNotIn(settings.REFRESH_COOKIE_NAME, response.cookies)

    def test_inactive_accounts_are_rejected_with_the_same_generic_error(self):
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])

        response = self.client.post(
            '/api/v1/accounts/login/',
            {'email': self.user.email, 'password': self.password},
            format='json',
            HTTP_X_CSRFTOKEN=self._csrf_token(),
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data['error']['code'], 'authentication_error')
        self.assertNotIn(settings.AUTH_COOKIE_NAME, response.cookies)
        self.assertNotIn(settings.REFRESH_COOKIE_NAME, response.cookies)

    @override_settings(REST_FRAMEWORK={**settings.REST_FRAMEWORK, 'DEFAULT_THROTTLE_RATES': {'login': '1/minute'}})
    def test_login_is_throttled(self):
        payload = {'email': self.user.email, 'password': self.password}
        csrf_token = self._csrf_token()
        first_response = self.client.post(
            '/api/v1/accounts/login/', payload, format='json', HTTP_X_CSRFTOKEN=csrf_token
        )
        second_response = self.client.post(
            '/api/v1/accounts/login/', payload, format='json', HTTP_X_CSRFTOKEN=csrf_token
        )

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 429)
        self.assertFalse(second_response.data['success'])
        self.assertEqual(second_response.data['error']['code'], 'throttled')

    def test_login_rejects_missing_csrf_token(self):
        response = self.client.post(
            '/api/v1/accounts/login/',
            {'email': self.user.email, 'password': self.password},
            format='json',
        )

        self.assertEqual(response.status_code, 403)
        self.assertNotIn('CSRF', response.data['error']['message'])
        self.assertNotIn('reason', str(response.data['error']['details']))


class _ProtectedPostView(APIView):
    authentication_classes = [CookieJWTAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        return Response({'ok': True})


class CookieAuthenticationTests(TestCase):
    def test_cookie_authentication_requires_csrf_for_unsafe_requests(self):
        user = User.objects.create_user(
            email='cookie@example.com',
            password='a-strong-cookie-password-123',
            name='Cookie Person',
        )
        token = str(AccessToken.for_user(user))
        token_object = AccessToken(token)
        token_object['session_version'] = str(user.auth_session_version)
        token = str(token_object)
        request = APIRequestFactory(enforce_csrf_checks=True).post(
            '/api/v1/protected/',
            {},
            format='json',
            HTTP_COOKIE=f'{settings.AUTH_COOKIE_NAME}={token}',
        )

        response = _ProtectedPostView.as_view()(request)

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.data['success'])
        self.assertEqual(response.data['error']['code'], 'permission_denied')


class JwtLifecycleApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.password = 'a-strong-lifecycle-password-123'
        self.user = User.objects.create_user(
            email='lifecycle@example.com',
            password=self.password,
            name='Lifecycle Person',
        )

    def _login(self):
        csrf_token = self._csrf_token()
        response = self.client.post(
            '/api/v1/accounts/login/',
            {'email': self.user.email, 'password': self.password},
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(response.status_code, 200)
        return response

    def _csrf_token(self):
        response = self.client.get('/api/v1/accounts/csrf/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['data']['csrf_token'])
        return response.data['data']['csrf_token']

    def test_csrf_bootstrap_sets_a_browser_readable_token(self):
        response = self.client.get('/api/v1/accounts/csrf/')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['success'])
        self.assertIn(settings.CSRF_COOKIE_NAME, response.cookies)
        self.assertFalse(response.cookies[settings.CSRF_COOKIE_NAME]['httponly'])

    def test_refresh_rotates_and_blacklists_the_submitted_refresh_token(self):
        login_response = self._login()
        old_refresh_value = login_response.cookies[settings.REFRESH_COOKIE_NAME].value
        old_refresh = RefreshToken(old_refresh_value)
        old_jti = old_refresh['jti']
        csrf_token = self._csrf_token()

        response = self.client.post(
            '/api/v1/accounts/refresh/',
            {},
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)
        new_refresh_value = response.cookies[settings.REFRESH_COOKIE_NAME].value
        self.assertNotEqual(new_refresh_value, old_refresh_value)
        self.assertTrue(
            BlacklistedToken.objects.filter(token__jti=old_jti).exists()
        )
        self.assertNotIn('access', response.data['data'])
        self.assertNotIn('refresh', response.data['data'])

        # Replaying the rotated token is rejected even when its signature and
        # expiry are otherwise valid.
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = old_refresh_value
        replay_response = self.client.post(
            '/api/v1/accounts/refresh/',
            {},
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(replay_response.status_code, 401)
        self.assertFalse(replay_response.data['success'])

    def test_expired_refresh_token_is_rejected(self):
        refresh = RefreshToken.for_user(self.user)
        refresh.set_exp(lifetime=timedelta(seconds=-1))
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = str(refresh)
        csrf_token = self._csrf_token()

        response = self.client.post(
            '/api/v1/accounts/refresh/',
            {},
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 401)
        self.assertFalse(response.data['success'])

    def test_refresh_rotation_preserves_the_absolute_seven_day_session_deadline(self):
        login_response = self._login()
        deadline = datetime_to_epoch(aware_utcnow() + timedelta(hours=1))
        refresh = RefreshToken(login_response.cookies[settings.REFRESH_COOKIE_NAME].value)
        refresh['session_expires_at'] = deadline
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = str(refresh)

        response = self.client.post(
            '/api/v1/accounts/refresh/',
            {},
            format='json',
            HTTP_X_CSRFTOKEN=self._csrf_token(),
        )

        self.assertEqual(response.status_code, 200)
        rotated = RefreshToken(response.cookies[settings.REFRESH_COOKIE_NAME].value)
        self.assertEqual(rotated['session_expires_at'], deadline)
        self.assertLessEqual(rotated['exp'], deadline)
        self.assertLess(
            int(response.cookies[settings.REFRESH_COOKIE_NAME]['max-age']),
            int(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds()),
        )

    def test_refresh_rejects_a_refresh_token_past_the_absolute_session_deadline(self):
        refresh = RefreshToken.for_user(self.user)
        refresh['session_expires_at'] = datetime_to_epoch(aware_utcnow() - timedelta(seconds=1))
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = str(refresh)

        response = self.client.post(
            '/api/v1/accounts/refresh/',
            {},
            format='json',
            HTTP_X_CSRFTOKEN=self._csrf_token(),
        )

        self.assertEqual(response.status_code, 401)
        self.assertFalse(response.data['success'])

    def test_legacy_refresh_rotation_uses_the_original_issue_time_for_the_deadline(self):
        refresh = RefreshToken.for_user(self.user)
        refresh['session_version'] = str(self.user.auth_session_version)
        original_deadline = int(refresh['iat']) + int(settings.JWT_SESSION_MAX_DURATION.total_seconds())
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = str(refresh)

        response = self.client.post(
            '/api/v1/accounts/refresh/',
            {},
            format='json',
            HTTP_X_CSRFTOKEN=self._csrf_token(),
        )

        self.assertEqual(response.status_code, 200)
        rotated = RefreshToken(response.cookies[settings.REFRESH_COOKIE_NAME].value)
        self.assertEqual(rotated['session_expires_at'], original_deadline)

    def test_verify_restores_a_valid_session_and_rejects_expired_access(self):
        self._login()

        response = self.client.get('/api/v1/accounts/verify/')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['success'])
        self.assertEqual(response.data['data']['email'], self.user.email)
        self.assertNotIn('password', response.data['data'])

        expired_access = AccessToken.for_user(self.user)
        expired_access.set_exp(lifetime=timedelta(seconds=-1))
        self.client.cookies[settings.AUTH_COOKIE_NAME] = str(expired_access)
        expired_response = self.client.get('/api/v1/accounts/verify/')

        self.assertEqual(expired_response.status_code, 401)
        self.assertFalse(expired_response.data['success'])

    def test_verify_rejects_malformed_access_tokens(self):
        self.client.cookies[settings.AUTH_COOKIE_NAME] = 'not-a-jwt'

        response = self.client.get('/api/v1/accounts/verify/')

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data['error']['code'], 'authentication_error')
        self.assertNotIn('Token', response.data['error']['message'])

    def test_verify_rejects_an_inactive_account(self):
        self._login()
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])

        response = self.client.get('/api/v1/accounts/verify/')

        self.assertEqual(response.status_code, 401)
        self.assertFalse(response.data['success'])

    @override_settings(
        AUTH_COOKIE_DOMAIN='example.test',
        REFRESH_COOKIE_DOMAIN='example.test',
        AUTH_COOKIE_PATH='/api',
        REFRESH_COOKIE_PATH='/api',
        AUTH_COOKIE_SECURE=True,
        REFRESH_COOKIE_SECURE=True,
        AUTH_COOKIE_SAMESITE='Strict',
        REFRESH_COOKIE_SAMESITE='Strict',
    )
    def test_logout_blacklists_refresh_token_and_clears_cookies_securely(self):
        refresh = RefreshToken.for_user(self.user)
        refresh_value = str(refresh)
        refresh_jti = refresh['jti']
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = refresh_value
        csrf_token = self._csrf_token()

        response = self.client.post(
            '/api/v1/accounts/logout/',
            {},
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['success'])
        self.assertTrue(
            BlacklistedToken.objects.filter(token__jti=refresh_jti).exists()
        )

        for cookie_name, cookie_path in (
            (settings.AUTH_COOKIE_NAME, settings.AUTH_COOKIE_PATH),
            (settings.REFRESH_COOKIE_NAME, settings.REFRESH_COOKIE_PATH),
        ):
            cookie = response.cookies[cookie_name]
            self.assertEqual(str(cookie['max-age']), '0')
            self.assertEqual(cookie['path'], cookie_path)
            self.assertEqual(cookie['domain'], 'example.test')
            self.assertTrue(cookie['secure'])
            self.assertTrue(cookie['httponly'])
            self.assertEqual(cookie['samesite'], 'Strict')

    def test_logout_rejects_missing_csrf_token(self):
        refresh = RefreshToken.for_user(self.user)
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = str(refresh)

        response = self.client.post('/api/v1/accounts/logout/', {}, format='json')

        self.assertEqual(response.status_code, 403)
        self.assertNotIn('CSRF', response.data['error']['message'])


class ProfileApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        cache.clear()
        self.password = 'a-strong-profile-password-123'
        self.user = User.objects.create_user(
            email='profile@example.com',
            password=self.password,
            name='Profile Person',
        )

    def _login(self):
        csrf_token = self._csrf_token()
        response = self.client.post(
            '/api/v1/accounts/login/',
            {'email': self.user.email, 'password': self.password},
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(response.status_code, 200)

    def _csrf_token(self):
        response = self.client.get('/api/v1/accounts/csrf/')
        self.assertEqual(response.status_code, 200)
        return response.data['data']['csrf_token']

    def test_profile_requires_authentication(self):
        response = self.client.get('/api/v1/accounts/profile/')

        self.assertEqual(response.status_code, 401)
        self.assertFalse(response.data['success'])

    def test_profile_retrieval_returns_safe_authenticated_user_data(self):
        self._login()

        response = self.client.get('/api/v1/accounts/profile/')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['success'])
        self.assertEqual(response.data['message'], 'Profile retrieved successfully.')
        self.assertEqual(response.data['data']['id'], str(self.user.id))
        self.assertEqual(response.data['data']['name'], self.user.name)
        self.assertEqual(response.data['data']['email'], self.user.email)
        self.assertNotIn('password', response.data['data'])
        self.assertNotIn('is_staff', response.data['data'])
        self.assertNotIn('is_superuser', response.data['data'])
        self.assertNotIn('is_active', response.data['data'])
        self.assertNotIn('date_joined', response.data['data'])

    def test_inactive_accounts_cannot_access_private_profile_data(self):
        self._login()
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])

        response = self.client.get('/api/v1/accounts/profile/')

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data['error']['code'], 'authentication_error')

    def test_profile_update_changes_name_and_profile_image_only(self):
        self._login()
        csrf_token = self._csrf_token()
        image = SimpleUploadedFile(
            'avatar.png',
            base64.b64decode(
                'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
            ),
            content_type='image/png',
        )
        original_password_hash = self.user.password

        response = self.client.patch(
            '/api/v1/accounts/profile/',
            {
                'name': '  Updated Profile Person  ',
                'email': 'attacker@example.com',
                'password': 'replacement-password-123',
                'is_active': False,
                'is_staff': True,
                'profile_image': image,
            },
            format='multipart',
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, 'Updated Profile Person')
        self.assertEqual(self.user.email, 'profile@example.com')
        self.assertTrue(self.user.is_active)
        self.assertFalse(self.user.is_staff)
        self.assertEqual(self.user.password, original_password_hash)
        self.assertTrue(self.user.profile_image.name.startswith('foody/profile_photos/'))
        self.assertEqual(response.data['data']['name'], 'Updated Profile Person')
        self.assertNotIn('password', response.data['data'])

    def test_profile_image_replacement_deletes_the_obsolete_stored_file_after_save(self):
        self.user.profile_image.save(
            'foody/profile_photos/old-avatar.webp',
            ContentFile(b'old-avatar'),
            save=True,
        )
        old_name = self.user.profile_image.name
        storage = self.user.profile_image.storage
        self._login()
        image = SimpleUploadedFile(
            'replacement.png',
            base64.b64decode(
                'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
            ),
            content_type='image/png',
        )

        with patch.object(storage, 'delete') as delete:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.patch(
                    '/api/v1/accounts/profile/',
                    {'profile_image': image},
                    format='multipart',
                    HTTP_X_CSRFTOKEN=self._csrf_token(),
                )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertNotEqual(self.user.profile_image.name, old_name)
        delete.assert_called_once_with(old_name)

    def test_profile_image_removal_deletes_the_stored_file_after_save(self):
        self.user.profile_image.save(
            'foody/profile_photos/remove-avatar.webp',
            ContentFile(b'remove-avatar'),
            save=True,
        )
        old_name = self.user.profile_image.name
        storage = self.user.profile_image.storage
        self._login()

        with patch.object(storage, 'delete') as delete:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.patch(
                    '/api/v1/accounts/profile/',
                    {'profile_image': None},
                    format='json',
                    HTTP_X_CSRFTOKEN=self._csrf_token(),
                )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(self.user.profile_image)
        delete.assert_called_once_with(old_name)

    def test_profile_update_rejects_blank_name(self):
        self._login()
        csrf_token = self._csrf_token()

        response = self.client.patch(
            '/api/v1/accounts/profile/',
            {'name': '   '},
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('name', response.data['error']['details'])
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, 'Profile Person')

    def test_profile_update_rejects_unsupported_image_type(self):
        self._login()
        csrf_token = self._csrf_token()
        image = SimpleUploadedFile(
            'avatar.png',
            base64.b64decode(
                'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
            ),
            content_type='image/svg+xml',
        )

        response = self.client.patch(
            '/api/v1/accounts/profile/',
            {'profile_image': image},
            format='multipart',
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('profile_image', response.data['error']['details'])
        self.user.refresh_from_db()
        self.assertFalse(self.user.profile_image)

    def test_profile_update_rejects_images_over_the_size_limit(self):
        self._login()
        csrf_token = self._csrf_token()
        image = SimpleUploadedFile(
            'large-avatar.png',
            b'0' * (5 * 1024 * 1024 + 1),
            content_type='image/png',
        )

        response = self.client.patch(
            '/api/v1/accounts/profile/',
            {'profile_image': image},
            format='multipart',
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('profile_image', response.data['error']['details'])
        self.user.refresh_from_db()
        self.assertFalse(self.user.profile_image)

    def test_profile_endpoint_only_reads_and_updates_the_authenticated_owner(self):
        other_user = User.objects.create_user(
            email='other-profile@example.com',
            password='a-strong-other-profile-password-123',
            name='Other Profile Person',
        )
        self._login()

        response = self.client.patch(
            '/api/v1/accounts/profile/',
            {'name': 'Owner Updated'},
            format='json',
            HTTP_X_CSRFTOKEN=self._csrf_token(),
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        other_user.refresh_from_db()
        self.assertEqual(response.data['data']['id'], str(self.user.id))
        self.assertEqual(self.user.name, 'Owner Updated')
        self.assertEqual(other_user.name, 'Other Profile Person')
        self.assertNotIn('is_active', response.data['data'])
        self.assertNotIn('date_joined', response.data['data'])


class PasswordSecurityApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        cache.clear()
        self.password = 'a-strong-password-recovery-password-123'
        self.user = User.objects.create_user(
            email='recovery@example.com',
            password=self.password,
            name='Recovery Person',
        )

    def _login(self):
        csrf_token = self._csrf_token()
        response = self.client.post(
            '/api/v1/accounts/login/',
            {'email': self.user.email, 'password': self.password},
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(response.status_code, 200)
        return response

    def _csrf_token(self):
        response = self.client.get('/api/v1/accounts/csrf/')
        self.assertEqual(response.status_code, 200)
        return response.data['data']['csrf_token']

    def _reset_payload(self, password='a-new-password-recovery-123'):
        return {
            'uid': urlsafe_base64_encode(force_bytes(self.user.pk)),
            'token': default_token_generator.make_token(self.user),
            'new_password': password,
            'new_password_confirmation': password,
        }

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        PASSWORD_RESET_FRONTEND_URL='https://app.example.test/reset-password',
    )
    def test_forgot_password_is_generic_and_emails_only_existing_active_accounts(self):
        known_response = self.client.post(
            '/api/v1/accounts/password/forgot/',
            {'email': self.user.email},
            format='json',
        )
        unknown_response = self.client.post(
            '/api/v1/accounts/password/forgot/',
            {'email': 'missing@example.com'},
            format='json',
        )

        self.assertEqual(known_response.status_code, 200)
        self.assertEqual(unknown_response.status_code, 200)
        self.assertEqual(
            known_response.data['message'],
            'If an account exists for that email, a password reset link has been sent.',
        )
        self.assertEqual(known_response.data['message'], unknown_response.data['message'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('uid=', mail.outbox[0].body)
        self.assertIn('token=', mail.outbox[0].body)
        self.assertNotIn(self.password, mail.outbox[0].body)

    def test_password_reset_rejects_expired_tokens(self):
        old_timestamp = datetime.now() - timedelta(hours=2)
        with patch(
            'django.contrib.auth.tokens.PasswordResetTokenGenerator._now',
            return_value=old_timestamp,
        ):
            payload = self._reset_payload()

        with self.settings(PASSWORD_RESET_TIMEOUT=60):
            response = self.client.post(
                '/api/v1/accounts/password/reset/',
                payload,
                format='json',
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn('reset', response.data['error']['details'])
        self.assertTrue(self.user.check_password(self.password))

    def test_password_reset_is_one_time_and_invalidates_existing_sessions(self):
        login_response = self._login()
        old_access = login_response.cookies[settings.AUTH_COOKIE_NAME].value
        old_refresh = login_response.cookies[settings.REFRESH_COOKIE_NAME].value
        old_refresh_jti = RefreshToken(old_refresh)['jti']
        payload = self._reset_payload()

        response = self.client.post(
            '/api/v1/accounts/password/reset/',
            payload,
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('a-new-password-recovery-123'))
        self.assertTrue(
            BlacklistedToken.objects.filter(
                token__jti=old_refresh_jti,
            ).exists()
        )

        self.client.cookies[settings.AUTH_COOKIE_NAME] = old_access
        verify_response = self.client.get('/api/v1/accounts/verify/')
        self.assertEqual(verify_response.status_code, 401)

        reuse_response = self.client.post(
            '/api/v1/accounts/password/reset/',
            payload,
            format='json',
        )
        self.assertEqual(reuse_response.status_code, 400)
        self.assertTrue(self.user.check_password('a-new-password-recovery-123'))

    def test_password_change_requires_current_password_and_invalidates_sessions(self):
        login_response = self._login()
        old_access = login_response.cookies[settings.AUTH_COOKIE_NAME].value
        old_refresh = login_response.cookies[settings.REFRESH_COOKIE_NAME].value
        old_refresh_jti = RefreshToken(old_refresh)['jti']
        self.assertEqual(
            AccessToken(old_access).payload['session_version'],
            str(self.user.auth_session_version),
        )
        csrf_token = self._csrf_token()

        wrong_response = self.client.post(
            '/api/v1/accounts/password/change/',
            {
                'current_password': 'wrong-password-123',
                'new_password': 'a-new-password-change-123',
                'new_password_confirmation': 'a-new-password-change-123',
            },
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(wrong_response.status_code, 400, wrong_response.data)
        self.assertTrue(self.user.check_password(self.password))

        response = self.client.post(
            '/api/v1/accounts/password/change/',
            {
                'current_password': self.password,
                'new_password': 'a-new-password-change-123',
                'new_password_confirmation': 'a-new-password-change-123',
            },
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('a-new-password-change-123'))
        self.assertTrue(
            BlacklistedToken.objects.filter(
                token__jti=old_refresh_jti,
            ).exists()
        )
        self.client.cookies[settings.AUTH_COOKIE_NAME] = old_access
        self.assertEqual(self.client.get('/api/v1/accounts/verify/').status_code, 401)

    def test_password_change_uses_django_password_validators(self):
        self._login()
        response = self.client.post(
            '/api/v1/accounts/password/change/',
            {
                'current_password': self.password,
                'new_password': 'short',
                'new_password_confirmation': 'short',
            },
            format='json',
            HTTP_X_CSRFTOKEN=self._csrf_token(),
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('new_password', response.data['error']['details'])

    def test_password_change_requires_authentication(self):
        response = self.client.post(
            '/api/v1/accounts/password/change/',
            {
                'current_password': self.password,
                'new_password': 'a-new-password-change-123',
                'new_password_confirmation': 'a-new-password-change-123',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 401)

    @override_settings(
        REST_FRAMEWORK={
            **settings.REST_FRAMEWORK,
            'DEFAULT_THROTTLE_RATES': {
                **settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'],
                'password_recovery': '1/minute',
            },
        }
    )
    def test_password_recovery_is_throttled(self):
        payload = {'email': self.user.email}
        first_response = self.client.post(
            '/api/v1/accounts/password/forgot/', payload, format='json'
        )
        second_response = self.client.post(
            '/api/v1/accounts/password/forgot/', payload, format='json'
        )

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 429)


class UserSearchApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create(
            email='current@example.com',
            name='Alice Current',
        )
        self.name_match = User.objects.create(
            email='name-match@example.com',
            name='Alice Searchable',
        )
        self.email_match = User.objects.create(
            email='findme@example.com',
            name='Unrelated Display Name',
        )
        User.objects.create(
            email='inactive@example.com',
            name='Alice Inactive',
            is_active=False,
        )
        Friendship.objects.create(
            sender=self.user,
            receiver=self.name_match,
            status=Friendship.Status.ACCEPTED,
        )
        self.client.force_authenticate(user=self.user)

    def test_search_matches_name_and_email_with_friendship_status(self):
        response = self.client.get('/api/v1/users/search/?q=ALICE')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['success'])
        self.assertEqual(response.data['data']['count'], 1)
        result = response.data['data']['results'][0]
        self.assertEqual(result['id'], str(self.name_match.id))
        self.assertEqual(result['name'], self.name_match.name)
        self.assertIsNone(result['profile_image'])
        self.assertEqual(result['friendship_status'], Friendship.Status.ACCEPTED)
        self.assertNotIn('email', result)
        self.assertNotIn('password', result)

        email_response = self.client.get('/api/v1/users/search/?q=FINDME')
        self.assertEqual(email_response.status_code, 200)
        self.assertEqual(
            email_response.data['data']['results'][0]['id'],
            str(self.email_match.id),
        )
        self.assertIsNone(
            email_response.data['data']['results'][0]['friendship_status']
        )

    def test_search_excludes_current_user_and_inactive_users(self):
        response = self.client.get('/api/v1/users/search/?q=alice')

        result_ids = {item['id'] for item in response.data['data']['results']}
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(str(self.user.id), result_ids)
        self.assertNotIn(
            str(User.objects.get(email='inactive@example.com').id),
            result_ids,
        )

    def test_search_returns_empty_results_for_no_match(self):
        response = self.client.get('/api/v1/users/search/?q=zzzz')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['count'], 0)
        self.assertEqual(response.data['data']['results'], [])
        self.assertIsNone(response.data['data']['next'])
        self.assertIsNone(response.data['data']['previous'])

    def test_search_uses_bounded_queries_for_friendship_status(self):
        with self.assertNumQueries(2):
            response = self.client.get('/api/v1/users/search/?q=alice')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['count'], 1)

    def test_search_rejects_missing_and_too_short_queries(self):
        for url in (
            '/api/v1/users/search/',
            '/api/v1/users/search/?q=a',
            '/api/v1/users/search/?q=%20%20',
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 400)
                self.assertFalse(response.data['success'])

    def test_search_requires_authentication(self):
        self.client.force_authenticate(user=None)

        response = self.client.get('/api/v1/users/search/?q=alice')

        self.assertEqual(response.status_code, 401)
        self.assertFalse(response.data['success'])

    def test_search_is_paginated(self):
        for index in range(21):
            User.objects.create(
                email=f'page-{index}@example.com',
                name=f'Page Search {index:02d}',
            )

        response = self.client.get(
            '/api/v1/users/search/?q=page&page_size=2'
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['count'], 21)
        self.assertEqual(len(response.data['data']['results']), 2)
        self.assertIsNotNone(response.data['data']['next'])

    @override_settings(
        REST_FRAMEWORK={
            **settings.REST_FRAMEWORK,
            'DEFAULT_THROTTLE_RATES': {
                **settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'],
                'user_search': '1/minute',
            },
        }
    )
    def test_search_is_throttled(self):
        cache.clear()

        first_response = self.client.get('/api/v1/users/search/?q=alice')
        second_response = self.client.get('/api/v1/users/search/?q=alice')

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 429)
        self.assertFalse(second_response.data['success'])
        self.assertEqual(second_response.data['error']['code'], 'throttled')
