import os
import re
from pathlib import Path
from datetime import timedelta
from urllib.parse import parse_qs, unquote, urlparse

from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')


def _env_value(name, legacy_names=(), default=None):
    """Read a canonical variable with a temporary, conflict-checked alias."""

    names = (name, *legacy_names)
    configured = [(candidate, os.getenv(candidate).strip()) for candidate in names if os.getenv(candidate) is not None]
    if not configured:
        return default

    values = {value for _, value in configured}
    if len(values) > 1:
        conflicting_names = ', '.join(candidate for candidate, _ in configured)
        raise ImproperlyConfigured(
            f'{conflicting_names} contain conflicting values; configure only {name}.'
        )
    return configured[0][1]


def _required_env(name, legacy_names=()):
    value = _env_value(name, legacy_names=legacy_names, default='')
    if not value:
        raise ImproperlyConfigured(f'{name} must be set in backend/.env or the process environment.')
    if value.lower().startswith('replace-with-') or (value.startswith('<') and value.endswith('>')):
        raise ImproperlyConfigured(f'{name} still contains a placeholder value.')
    return value


def _env_bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {'1', 'true', 'yes', 'on'}:
        return True
    if normalized in {'0', 'false', 'no', 'off'}:
        return False
    raise ImproperlyConfigured(f'{name} must be a boolean value (true/false).')


def _env_port(name):
    value = _required_env(name)
    try:
        port = int(value)
    except ValueError as exc:
        raise ImproperlyConfigured(f'{name} must be an integer between 1 and 65535.') from exc
    if not 1 <= port <= 65535:
        raise ImproperlyConfigured(f'{name} must be an integer between 1 and 65535.')
    return port


def _env_int(name, default=0, minimum=None):
    value = os.getenv(name)
    if value is None:
        return default

    try:
        parsed_value = int(value.strip())
    except ValueError as exc:
        raise ImproperlyConfigured(f'{name} must be an integer.') from exc
    if minimum is not None and parsed_value < minimum:
        raise ImproperlyConfigured(f'{name} must be at least {minimum}.')
    return parsed_value


def _env_choice(name, choices, default):
    value = os.getenv(name)
    normalized = default.lower() if value is None else value.strip().lower()
    for choice in choices:
        if normalized == choice.lower():
            return choice
    choices_text = ', '.join(choices)
    raise ImproperlyConfigured(f'{name} must be one of: {choices_text}.')


def _env_rate(name, default):
    value = os.getenv(name, default).strip().lower()
    if not re.fullmatch(r'[1-9][0-9]*/(second|minute|hour|day)', value):
        raise ImproperlyConfigured(
            f'{name} must be a positive rate such as 5/minute or 100/day.'
        )
    return value


def _cookie_name(name, default):
    value = os.getenv(name, default).strip()
    if not value or any(character in value for character in ' ;,\t\r\n'):
        raise ImproperlyConfigured(f'{name} must be a valid cookie name.')
    return value


def _cookie_path(name, default='/'):
    value = os.getenv(name, default).strip()
    if not value.startswith('/') or any(character in value for character in '\r\n'):
        raise ImproperlyConfigured(f'{name} must be an absolute cookie path.')
    return value


def _required_origins(name, legacy_names=()):
    raw_origins = _required_env(name, legacy_names=legacy_names)
    origins = []

    for raw_origin in raw_origins.split(','):
        origin = raw_origin.strip()
        if not origin:
            continue
        if '*' in origin:
            raise ImproperlyConfigured(f'{name} must not contain wildcard origins.')

        parsed_origin = urlparse(origin)
        if parsed_origin.scheme not in {'http', 'https'} or not parsed_origin.netloc:
            raise ImproperlyConfigured(
                f'{name} entries must be complete http:// or https:// origins: {origin}'
            )
        if parsed_origin.path not in {'', '/'} or parsed_origin.params or parsed_origin.query or parsed_origin.fragment:
            raise ImproperlyConfigured(f'{name} entries must not contain paths or query strings: {origin}')
        if parsed_origin.username or parsed_origin.password:
            raise ImproperlyConfigured(f'{name} entries must not contain credentials: {origin}')

        normalized_origin = f'{parsed_origin.scheme}://{parsed_origin.netloc}'
        if normalized_origin not in origins:
            origins.append(normalized_origin)

    if not origins:
        raise ImproperlyConfigured(f'{name} must contain at least one trusted origin.')
    return origins


SECRET_KEY = _required_env('DJANGO_SECRET_KEY')
DEBUG = _env_bool('DJANGO_DEBUG')

# SimpleJWT signs HS256 tokens with SECRET_KEY. PyJWT accepts shorter keys but
# warns because they do not provide the recommended 256 bits of entropy. Keep
# local development flexible for existing setups, while failing closed in a
# deployment that would otherwise issue weakly signed session tokens.
MINIMUM_PRODUCTION_SIGNING_KEY_BYTES = 32
if not DEBUG and len(SECRET_KEY.encode('utf-8')) < MINIMUM_PRODUCTION_SIGNING_KEY_BYTES:
    raise ImproperlyConfigured(
        'DJANGO_SECRET_KEY must be at least 32 bytes when DJANGO_DEBUG=False.'
    )

ALLOWED_HOSTS = [host.strip() for host in _required_env('DJANGO_ALLOWED_HOSTS').split(',') if host.strip()]

if not ALLOWED_HOSTS:
    raise ImproperlyConfigured('DJANGO_ALLOWED_HOSTS must contain at least one host.')
if '*' in ALLOWED_HOSTS:
    raise ImproperlyConfigured('DJANGO_ALLOWED_HOSTS must not contain a wildcard.')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'cloudinary_storage',
    'cloudinary',
    'corsheaders',
    'rest_framework',
    'rest_framework_simplejwt.token_blacklist',
    'drf_spectacular',
    'apps.accounts.apps.AccountsConfig',
    'apps.friendships.apps.FriendshipsConfig',
    'apps.groups.apps.GroupsConfig',
    'apps.rotations.apps.RotationsConfig',
    'apps.transactions.apps.TransactionsConfig',
    'apps.dashboard.apps.DashboardConfig',
    'apps.common.apps.CommonConfig',
]

AUTH_USER_MODEL = 'accounts.User'

API_DOCS_ENABLED = _env_bool('DJANGO_API_DOCS_ENABLED', default=DEBUG)

# Password recovery links expire independently of the frontend session and are
# sent through the configured Django email backend. Development defaults to the
# console backend; deployments should configure an SMTP or provider backend.
EMAIL_BACKEND = os.getenv(
    'DJANGO_EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend' if DEBUG else 'django.core.mail.backends.smtp.EmailBackend',
).strip()
EMAIL_HOST = os.getenv('DJANGO_EMAIL_HOST', 'localhost').strip()
EMAIL_PORT = _env_int('DJANGO_EMAIL_PORT', default=25, minimum=1)
EMAIL_HOST_USER = os.getenv('DJANGO_EMAIL_HOST_USER', '').strip()
EMAIL_HOST_PASSWORD = os.getenv('DJANGO_EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = _env_bool('DJANGO_EMAIL_USE_TLS', default=False)
EMAIL_USE_SSL = _env_bool('DJANGO_EMAIL_USE_SSL', default=False)
EMAIL_TIMEOUT = _env_int('DJANGO_EMAIL_TIMEOUT_SECONDS', default=10, minimum=1)
DEFAULT_FROM_EMAIL = os.getenv('DJANGO_DEFAULT_FROM_EMAIL', 'no-reply@foody.local').strip()

PASSWORD_RESET_TIMEOUT = _env_int(
    'DJANGO_PASSWORD_RESET_TIMEOUT_SECONDS',
    default=3600,
    minimum=60,
)
PASSWORD_RESET_FRONTEND_URL = os.getenv(
    'DJANGO_PASSWORD_RESET_FRONTEND_URL',
    'http://localhost:5173/reset-password',
).strip().rstrip('/')
password_reset_url = urlparse(PASSWORD_RESET_FRONTEND_URL)
if (
    password_reset_url.scheme not in {'http', 'https'}
    or not password_reset_url.netloc
    or password_reset_url.query
    or password_reset_url.fragment
):
    raise ImproperlyConfigured(
        'DJANGO_PASSWORD_RESET_FRONTEND_URL must be an http(s) URL without query or fragment data.'
    )
if not DEBUG and password_reset_url.scheme != 'https':
    raise ImproperlyConfigured(
        'DJANGO_PASSWORD_RESET_FRONTEND_URL must use HTTPS when DJANGO_DEBUG=False.'
    )
if EMAIL_USE_TLS and EMAIL_USE_SSL:
    raise ImproperlyConfigured('DJANGO_EMAIL_USE_TLS and DJANGO_EMAIL_USE_SSL cannot both be true.')

REST_FRAMEWORK = {
    'EXCEPTION_HANDLER': 'apps.common.exceptions.custom_exception_handler',
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'apps.accounts.authentication.CookieJWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_THROTTLE_RATES': {
        'login': _env_rate('DJANGO_LOGIN_THROTTLE_RATE', '5/minute'),
        'password_recovery': _env_rate(
            'DJANGO_PASSWORD_RECOVERY_THROTTLE_RATE',
            '5/hour',
        ),
        'password_reset': _env_rate(
            'DJANGO_PASSWORD_RESET_THROTTLE_RATE',
            '10/hour',
        ),
        'password_change': _env_rate(
            'DJANGO_PASSWORD_CHANGE_THROTTLE_RATE',
            '5/hour',
        ),
        'user_search': _env_rate(
            'DJANGO_USER_SEARCH_THROTTLE_RATE',
            '30/minute',
        ),
        'friend_request': _env_rate(
            'DJANGO_FRIEND_REQUEST_THROTTLE_RATE',
            '5/minute',
        ),
        'group_resolution': _env_rate(
            'DJANGO_GROUP_RESOLUTION_THROTTLE_RATE',
            '30/minute',
        ),
        'group_lifecycle': _env_rate(
            'DJANGO_GROUP_LIFECYCLE_THROTTLE_RATE',
            '30/minute',
        ),
        'payment_confirmation': _env_rate(
            'DJANGO_PAYMENT_CONFIRMATION_THROTTLE_RATE',
            '10/minute',
        ),
    },
}

SPECTACULAR_SETTINGS = {
    'TITLE': 'Foody API',
    'DESCRIPTION': (
        'Versioned Foody API for authenticated dashboards, authorized groups, '
        'persisted rotations, immutable payment history, membership exit, and '
        'approval-driven archive and restore lifecycle workflows.'
    ),
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'SERVE_URLCONF': 'config.urls',
    'SERVE_AUTHENTICATION': [],
    'SERVE_PERMISSIONS': ['rest_framework.permissions.AllowAny'],
    'SCHEMA_PATH_PREFIX': r'/api/v1',
    'TAGS': [
        {'name': 'Common', 'description': 'Service health and readiness endpoints.'},
        {'name': 'Accounts', 'description': 'Account registration and identity endpoints.'},
        {'name': 'Friendships', 'description': 'Friend request and friendship endpoints.'},
        {'name': 'Groups', 'description': 'Authorized group, membership, and lifecycle endpoints.'},
        {'name': 'Rotations', 'description': 'Read-only persisted rotation projections.'},
        {'name': 'Transactions', 'description': 'Reserved for transaction endpoints.'},
    ],
}

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # CORS must run before CommonMiddleware so preflight responses receive CORS headers.
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

def _database_from_url(database_url):
    parsed_url = urlparse(database_url)
    if parsed_url.scheme not in {'postgres', 'postgresql'}:
        raise ImproperlyConfigured('DATABASE_URL must use the postgres:// or postgresql:// scheme.')
    if not parsed_url.hostname or not parsed_url.path.strip('/'):
        raise ImproperlyConfigured('DATABASE_URL must include a database host and name.')

    query = parse_qs(parsed_url.query)
    sslmode = query.get('sslmode', [os.getenv('DB_SSLMODE', 'require')])[0]
    options = {'sslmode': sslmode}
    sslrootcert = query.get('sslrootcert', [os.getenv('DB_SSLROOTCERT', '')])[0].strip()
    if sslrootcert:
        options['sslrootcert'] = sslrootcert

    return {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': unquote(parsed_url.path.lstrip('/')),
        'USER': unquote(parsed_url.username or ''),
        'PASSWORD': unquote(parsed_url.password or ''),
        'HOST': parsed_url.hostname,
        'PORT': parsed_url.port or 5432,
        'OPTIONS': options,
    }


DATABASE_URL = os.getenv('DATABASE_URL', '').strip()
DATABASES = {
    'default': _database_from_url(DATABASE_URL)
    if DATABASE_URL
    else {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': _required_env('DB_NAME'),
        'USER': _required_env('DB_USER'),
        'PASSWORD': _required_env('DB_PASSWORD'),
        'HOST': _required_env('DB_HOST'),
        'PORT': _env_port('DB_PORT'),
        'OPTIONS': {
            'sslmode': _required_env('DB_SSLMODE'),
        },
    }
}

DB_SSLMODE = DATABASES['default']['OPTIONS']['sslmode'].lower()
if DB_SSLMODE not in {'disable', 'allow', 'prefer', 'require', 'verify-ca', 'verify-full'}:
    raise ImproperlyConfigured(
        'DB_SSLMODE must be one of: disable, allow, prefer, require, verify-ca, verify-full.'
    )
DATABASES['default']['OPTIONS']['sslmode'] = DB_SSLMODE

DB_SSLROOTCERT = os.getenv('DB_SSLROOTCERT', '').strip()
if DB_SSLROOTCERT:
    DATABASES['default']['OPTIONS']['sslrootcert'] = DB_SSLROOTCERT

# Vercel functions are short-lived, so do not keep idle PostgreSQL sockets
# open by default in production. Neon pooled URLs handle connection reuse at
# the provider boundary; disabling server-side cursors also keeps transaction
# pooling compatible with Django's PostgreSQL backend.
DATABASES['default']['CONN_MAX_AGE'] = _env_int(
    'DB_CONN_MAX_AGE_SECONDS',
    default=60 if DEBUG else 0,
    minimum=0,
)
DATABASES['default']['CONN_HEALTH_CHECKS'] = _env_bool(
    'DB_CONN_HEALTH_CHECKS',
    default=True,
)
DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = _env_bool(
    'DB_DISABLE_SERVER_SIDE_CURSORS',
    default=True,
)

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

JWT_ACCESS_TOKEN_LIFETIME_MINUTES = _env_int(
    'DJANGO_JWT_ACCESS_TOKEN_LIFETIME_MINUTES',
    default=15,
    minimum=1,
)
JWT_REFRESH_TOKEN_LIFETIME_DAYS = _env_int(
    'DJANGO_JWT_REFRESH_TOKEN_LIFETIME_DAYS',
    default=7,
    minimum=1,
)
JWT_SESSION_MAX_DURATION = timedelta(days=7)

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=JWT_ACCESS_TOKEN_LIFETIME_MINUTES),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=JWT_REFRESH_TOKEN_LIFETIME_DAYS),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': False,
    'ALGORITHM': 'HS256',
    'SIGNING_KEY': SECRET_KEY,
    'AUTH_HEADER_TYPES': ('Bearer',),
    'USER_ID_FIELD': 'id',
    'USER_ID_CLAIM': 'user_id',
    'AUTH_TOKEN_CLASSES': ('rest_framework_simplejwt.tokens.AccessToken',),
    'TOKEN_TYPE_CLAIM': 'token_type',
}

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Profile media must be durable in production because Vercel instances have an
# ephemeral filesystem. Local DEBUG development keeps the existing filesystem
# workflow so uploads remain easy to inspect without Cloudinary credentials.
CLOUDINARY_ENABLED = _env_bool('DJANGO_CLOUDINARY_ENABLED', default=not DEBUG)
if not DEBUG and not CLOUDINARY_ENABLED:
    raise ImproperlyConfigured(
        'DJANGO_CLOUDINARY_ENABLED must be true when DJANGO_DEBUG=False.'
    )

if CLOUDINARY_ENABLED:
    CLOUDINARY_CLOUD_NAME = _required_env('CLOUDINARY_CLOUD_NAME')
    CLOUDINARY_API_KEY = _required_env('CLOUDINARY_API_KEY')
    CLOUDINARY_API_SECRET = _required_env('CLOUDINARY_API_SECRET')
    CLOUDINARY_STORAGE = {
        'CLOUD_NAME': CLOUDINARY_CLOUD_NAME,
        'API_KEY': CLOUDINARY_API_KEY,
        'API_SECRET': CLOUDINARY_API_SECRET,
        'SECURE': True,
        'MEDIA_TAG': 'foody-media',
        # django-cloudinary-storage performs signed image Upload API requests
        # using these credentials. No unsigned upload preset is required.
        # The model upload_to already includes the complete Cloudinary folder.
        'PREFIX': '',
    }
    default_storage_backend = 'cloudinary_storage.storage.MediaCloudinaryStorage'
else:
    CLOUDINARY_STORAGE = {}
    default_storage_backend = 'django.core.files.storage.FileSystemStorage'

STORAGES = {
    'default': {
        'BACKEND': default_storage_backend,
        **(
            {'OPTIONS': {'location': MEDIA_ROOT, 'base_url': MEDIA_URL}}
            if not CLOUDINARY_ENABLED
            else {}
        ),
    },
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

CORS_ALLOWED_ORIGINS = _required_origins(
    'DJANGO_CORS_ALLOWED_ORIGINS',
    legacy_names=('CORS_ALLOWED_ORIGINS',),
)
CSRF_TRUSTED_ORIGINS = _required_origins(
    'DJANGO_CSRF_TRUSTED_ORIGINS',
    legacy_names=('CSRF_TRUSTED_ORIGINS',),
)

if not set(CORS_ALLOWED_ORIGINS).issubset(CSRF_TRUSTED_ORIGINS):
    raise ImproperlyConfigured(
        'Every CORS_ALLOWED_ORIGINS entry must also appear in CSRF_TRUSTED_ORIGINS.'
    )

if not DEBUG and any(origin.startswith('http://') for origin in CSRF_TRUSTED_ORIGINS):
    raise ImproperlyConfigured('Production CSRF_TRUSTED_ORIGINS must use HTTPS origins.')

# Credentialed CORS is intentionally paired with explicit origin allowlists.
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_CREDENTIALS = True

# Development remains HTTP-compatible for the local React/Vite server. When DEBUG is
# disabled, these defaults become secure and can be made explicit in the environment.
SECURE_SSL_REDIRECT = _env_bool('DJANGO_SECURE_SSL_REDIRECT', default=not DEBUG)
SECURE_HSTS_SECONDS = _env_int(
    'DJANGO_HSTS_SECONDS',
    default=0 if DEBUG else 31536000,
    minimum=0,
)
SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool(
    'DJANGO_HSTS_INCLUDE_SUBDOMAINS',
    default=not DEBUG,
)
SECURE_HSTS_PRELOAD = _env_bool('DJANGO_HSTS_PRELOAD', default=False)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = _env_choice(
    'DJANGO_REFERRER_POLICY',
    ('no-referrer', 'same-origin', 'strict-origin', 'strict-origin-when-cross-origin'),
    default='same-origin',
)
X_FRAME_OPTIONS = 'DENY'

# Only enable this when TLS is terminated by a trusted reverse proxy that sets the
# X-Forwarded-Proto header. Never trust that header from arbitrary public clients.
if _env_bool('DJANGO_USE_X_FORWARDED_PROTO', default=False):
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
else:
    SECURE_PROXY_SSL_HEADER = None

# Cookie defaults are HTTP-compatible for local Vite development and secure for
# non-debug deployments. The future JWT cookie is HttpOnly by design.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = _env_bool('DJANGO_SESSION_COOKIE_SECURE', default=not DEBUG)
SESSION_COOKIE_SAMESITE = _env_choice(
    'DJANGO_SESSION_COOKIE_SAMESITE',
    ('Lax', 'Strict', 'None'),
    default='Lax',
)
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SECURE = _env_bool('DJANGO_CSRF_COOKIE_SECURE', default=not DEBUG)
CSRF_COOKIE_SAMESITE = _env_choice(
    'DJANGO_CSRF_COOKIE_SAMESITE',
    ('Lax', 'Strict', 'None'),
    default='Lax',
)

AUTH_COOKIE_NAME = _cookie_name('DJANGO_AUTH_COOKIE_NAME', 'foody_access')
AUTH_COOKIE_HTTPONLY = True
AUTH_COOKIE_SECURE = _env_bool('DJANGO_AUTH_COOKIE_SECURE', default=SESSION_COOKIE_SECURE)
AUTH_COOKIE_SAMESITE = _env_choice(
    'DJANGO_AUTH_COOKIE_SAMESITE',
    ('Lax', 'Strict', 'None'),
    default=SESSION_COOKIE_SAMESITE,
)
AUTH_COOKIE_PATH = _cookie_path('DJANGO_AUTH_COOKIE_PATH')
AUTH_COOKIE_DOMAIN = os.getenv('DJANGO_AUTH_COOKIE_DOMAIN', '').strip() or None

REFRESH_COOKIE_NAME = _cookie_name('DJANGO_REFRESH_COOKIE_NAME', 'foody_refresh')
REFRESH_COOKIE_HTTPONLY = True
REFRESH_COOKIE_SECURE = _env_bool(
    'DJANGO_REFRESH_COOKIE_SECURE',
    default=AUTH_COOKIE_SECURE,
)
REFRESH_COOKIE_SAMESITE = _env_choice(
    'DJANGO_REFRESH_COOKIE_SAMESITE',
    ('Lax', 'Strict', 'None'),
    default=AUTH_COOKIE_SAMESITE,
)
REFRESH_COOKIE_PATH = _cookie_path('DJANGO_REFRESH_COOKIE_PATH')
REFRESH_COOKIE_DOMAIN = os.getenv('DJANGO_REFRESH_COOKIE_DOMAIN', '').strip() or AUTH_COOKIE_DOMAIN

for cookie_name, same_site, secure in (
    ('DJANGO_SESSION_COOKIE', SESSION_COOKIE_SAMESITE, SESSION_COOKIE_SECURE),
    ('DJANGO_CSRF_COOKIE', CSRF_COOKIE_SAMESITE, CSRF_COOKIE_SECURE),
    ('DJANGO_AUTH_COOKIE', AUTH_COOKIE_SAMESITE, AUTH_COOKIE_SECURE),
    ('DJANGO_REFRESH_COOKIE', REFRESH_COOKIE_SAMESITE, REFRESH_COOKIE_SECURE),
):
    if same_site == 'None' and not secure:
        raise ImproperlyConfigured(f'{cookie_name}_SAMESITE=None requires its cookie to be secure.')

if not DEBUG:
    if not SECURE_SSL_REDIRECT:
        raise ImproperlyConfigured('DJANGO_SECURE_SSL_REDIRECT must be true when DJANGO_DEBUG=False.')
    if (
        not SESSION_COOKIE_SECURE
        or not CSRF_COOKIE_SECURE
        or not AUTH_COOKIE_SECURE
        or not REFRESH_COOKIE_SECURE
    ):
        raise ImproperlyConfigured(
            'Session, CSRF, access, and refresh cookies must be secure when DJANGO_DEBUG=False.'
        )
    if SECURE_HSTS_SECONDS <= 0:
        raise ImproperlyConfigured('DJANGO_HSTS_SECONDS must be greater than zero when DJANGO_DEBUG=False.')
if SECURE_HSTS_PRELOAD and (
    SECURE_HSTS_SECONDS < 31536000 or not SECURE_HSTS_INCLUDE_SUBDOMAINS
):
    raise ImproperlyConfigured(
        'DJANGO_HSTS_PRELOAD requires at least one year of HSTS and included subdomains.'
    )

# Twelve-factor console logging keeps deployment-specific routing outside Django.
# The application never logs request bodies, credentials, or connection settings.
DJANGO_LOG_LEVEL = _env_choice(
    'DJANGO_LOG_LEVEL',
    ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'),
    default='INFO',
)
DJANGO_LOG_FORMAT = _env_choice(
    'DJANGO_LOG_FORMAT',
    ('simple', 'verbose'),
    default='verbose',
)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'simple': {
            'format': '[{levelname}] {name}: {message}',
            'style': '{',
        },
        'verbose': {
            'format': '[{asctime}] [{levelname}] {name}: {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': DJANGO_LOG_FORMAT,
        },
    },
    'loggers': {
        '': {
            'handlers': ['console'],
            'level': DJANGO_LOG_LEVEL,
        },
        'django': {
            'handlers': ['console'],
            'level': DJANGO_LOG_LEVEL,
            'propagate': False,
        },
        'django.utils.autoreload': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'django.request': {
            'handlers': ['console'],
            'level': 'ERROR',
            'propagate': False,
        },
        'django.server': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'apps': {
            'handlers': ['console'],
            'level': DJANGO_LOG_LEVEL,
            'propagate': False,
        },
    },
}
