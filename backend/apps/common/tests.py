"""Tests for shared API infrastructure."""

import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings
from rest_framework.exceptions import NotAuthenticated, NotFound, PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.test import APIClient, APIRequestFactory

from apps.common.exceptions import custom_exception_handler
from apps.common.permissions import IsOwner
from apps.common.responses import success_response
from config.settings import _env_value


class CommonApiTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.factory = APIRequestFactory()

    def test_success_response_has_standard_envelope(self):
        response = success_response(
            data={'status': 'ok'},
            message='Done.',
            status=201,
            request_id='test-request',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.data,
            {
                'success': True,
                'data': {'status': 'ok'},
                'message': 'Done.',
                'request_id': 'test-request',
            },
        )

    def test_health_endpoint_returns_success(self):
        response = self.client.get('/api/v1/health/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['success'], True)
        self.assertEqual(response.data['data'], {'status': 'ok'})

    def test_openapi_schema_endpoint_describes_shared_endpoints(self):
        response = self.client.get(
            '/api/v1/schema/',
            HTTP_ACCEPT='application/json',
        )

        self.assertEqual(response.status_code, 200)
        schema = response.json()
        self.assertTrue(schema['openapi'].startswith('3.'))
        self.assertIn('/api/v1/health/', schema['paths'])
        self.assertIn('/api/v1/readiness/', schema['paths'])
        self.assertIn('Common', {tag['name'] for tag in schema['tags']})

    def test_openapi_documents_cookie_auth_request_schemas_and_csrf(self):
        response = self.client.get(
            '/api/v1/schema/',
            HTTP_ACCEPT='application/json',
        )

        schema = response.json()
        self.assertEqual(
            schema['components']['securitySchemes']['CookieJWTAuth']['in'],
            'cookie',
        )
        self.assertIn(
            'CookieJWTAuth',
            schema['paths']['/api/v1/accounts/profile/']['get']['security'][0],
        )
        profile_patch = schema['paths']['/api/v1/accounts/profile/']['patch']
        self.assertEqual(profile_patch['requestBody']['content']['application/json']['schema']['$ref'], '#/components/schemas/PatchedProfileUpdate')
        self.assertEqual(profile_patch['parameters'][0]['name'], 'X-CSRFToken')
        self.assertEqual(
            schema['paths']['/api/v1/accounts/csrf/']['get']['responses']['200']['content']['application/json']['schema']['$ref'],
            '#/components/schemas/CsrfTokenResponse',
        )

    def test_openapi_documents_all_friendship_endpoints(self):
        response = self.client.get(
            '/api/v1/schema/',
            HTTP_ACCEPT='application/json',
        )
        schema = response.json()
        expected_paths = {
            '/api/v1/users/search/': {'get'},
            '/api/v1/friends/': {'get'},
            '/api/v1/friends/{id}/': {'delete'},
            '/api/v1/friend-requests/': {'get', 'post'},
            '/api/v1/friend-requests/{id}/accept/': {'post'},
            '/api/v1/friend-requests/{id}/reject/': {'post'},
        }

        for path, methods in expected_paths.items():
            with self.subTest(path=path):
                self.assertIn(path, schema['paths'])
                for method in methods:
                    operation = schema['paths'][path][method]
                    self.assertIn('CookieJWTAuth', operation['security'][0])

    @patch('apps.common.views.connection')
    def test_readiness_endpoint_returns_success_when_database_is_reachable(self, connection):
        cursor = MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor

        response = self.client.get('/api/v1/readiness/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['status'], 'ready')
        cursor.execute.assert_called_once_with('SELECT 1')

    @patch('apps.common.views.connection')
    def test_readiness_endpoint_hides_database_failure_details(self, connection):
        connection.cursor.side_effect = RuntimeError('password=do-not-expose')

        response = self.client.get('/api/v1/readiness/')

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['success'], False)
        self.assertEqual(response.data['error']['code'], 'service_unavailable')
        self.assertNotIn('do-not-expose', response.content.decode())

    def _request(self, method='get') -> Request:
        request = getattr(self.factory, method)('/api/v1/test/')
        return Request(request)

    def test_validation_error_is_standardized(self):
        response = custom_exception_handler(
            ValidationError({'email': ['Enter a valid email address.']}),
            {'request': self._request('post')},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['error']['code'], 'validation_error')
        self.assertEqual(
            response.data['error']['details'],
            {'email': ['Enter a valid email address.']},
        )

    def test_authentication_permission_and_not_found_errors_are_standardized(self):
        cases = (
            (NotAuthenticated(), 401, 'authentication_error'),
            (PermissionDenied(), 403, 'permission_denied'),
            (NotFound(), 404, 'not_found'),
        )

        for exception, expected_status, expected_code in cases:
            with self.subTest(expected_code=expected_code):
                response = custom_exception_handler(
                    exception,
                    {'request': self._request()},
                )
                self.assertEqual(response.status_code, expected_status)
                self.assertEqual(response.data['error']['code'], expected_code)

    def test_authentication_defaults_and_security_errors_are_generic(self):
        self.assertEqual(
            tuple(settings.REST_FRAMEWORK['DEFAULT_PERMISSION_CLASSES']),
            ('rest_framework.permissions.IsAuthenticated',),
        )

        response = custom_exception_handler(
            PermissionDenied('CSRF Failed: token missing'),
            {'request': self._request('post')},
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.data['error']['message'],
            'You do not have permission to perform this action.',
        )
        self.assertIsNone(response.data['error']['details'])
        self.assertNotIn('CSRF', str(response.data))

    def test_credentialed_cors_uses_explicit_trusted_origins(self):
        self.assertFalse(settings.CORS_ALLOW_ALL_ORIGINS)
        self.assertTrue(settings.CORS_ALLOW_CREDENTIALS)
        self.assertTrue(
            set(settings.CORS_ALLOWED_ORIGINS).issubset(settings.CSRF_TRUSTED_ORIGINS)
        )

    def test_legacy_environment_alias_rejects_conflicting_values(self):
        with patch.dict(
            os.environ,
            {
                'DJANGO_TEST_CANONICAL': 'canonical-value',
                'TEST_LEGACY': 'legacy-value',
            },
            clear=False,
        ):
            with self.assertRaisesMessage(
                ImproperlyConfigured,
                'DJANGO_TEST_CANONICAL, TEST_LEGACY contain conflicting values',
            ):
                _env_value('DJANGO_TEST_CANONICAL', legacy_names=('TEST_LEGACY',))

    def test_is_owner_supports_user_and_owner_conventions(self):
        user = SimpleNamespace(pk='owner-id')
        request = SimpleNamespace(user=user)
        permission = IsOwner()

        self.assertTrue(permission.has_object_permission(request, None, SimpleNamespace(owner=user)))
        self.assertTrue(
            permission.has_object_permission(
                request,
                None,
                SimpleNamespace(user_id='owner-id'),
            )
        )
        self.assertFalse(
            permission.has_object_permission(
                request,
                None,
                SimpleNamespace(owner_id='other-id'),
            )
        )

    @override_settings(DEBUG=False)
    def test_unhandled_production_error_is_generic(self):
        try:
            raise RuntimeError('api_secret=private-secret bearer private-token')
        except RuntimeError as exception:
            with patch('apps.common.exceptions.logger.error') as log:
                response = custom_exception_handler(
                    exception,
                    {'request': self._request()},
                )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.data['error']['code'], 'server_error')
        self.assertNotIn('private-secret', str(response.data))
        self.assertNotIn('private-token', str(response.data))
        logged_traceback = ' '.join(str(value) for value in log.call_args.args)
        self.assertIn('Traceback', logged_traceback)
        self.assertIn('[REDACTED]', logged_traceback)
        self.assertNotIn('private-secret', logged_traceback)
        self.assertNotIn('private-token', logged_traceback)
