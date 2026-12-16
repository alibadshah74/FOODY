# Foody backend

New groups use a backend-selected random first payer. The selection, group,
memberships, and initial rotation are persisted in one transaction; previews do
not create groups and subsequent requests reuse the saved rotation.

The backend is a Django 5.2 and Django REST Framework application using PostgreSQL. It contains the custom user model, account registration/login, shared API infrastructure, and versioned API documentation. Domain business logic is implemented incrementally.

## Requirements

- Python 3.12+
- PostgreSQL 14+ (local or hosted)
- Network access to the configured PostgreSQL server

## Environment setup

From the repository root:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements\base.txt
Copy-Item .env.example .env
```

Edit `.env` and replace every placeholder with local or deployment-specific values. Real `.env` files are ignored by Git; only `.env.example` is committed. Do not put credentials in source code, documentation, or logs.

Required settings include:

- `DJANGO_SECRET_KEY` (at least 32 UTF-8 bytes in production; 48+ random bytes recommended)
- `DJANGO_DEBUG`
- `DJANGO_ALLOWED_HOSTS`
- Either `DATABASE_URL` or `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`
- `DB_SSLMODE` when using the individual `DB_*` settings (or as the fallback for a URL without `sslmode`)
- `DJANGO_CORS_ALLOWED_ORIGINS` and `DJANGO_CSRF_TRUSTED_ORIGINS`
- `DJANGO_PASSWORD_RESET_FRONTEND_URL` should point to the frontend route that accepts `uid` and `token` query parameters.
- `DJANGO_CLOUDINARY_ENABLED=True` and the backend-only `CLOUDINARY_CLOUD_NAME`,
  `CLOUDINARY_API_KEY`, and `CLOUDINARY_API_SECRET` in production.

Profile photos use `backend/media/` with Django's filesystem storage while
`DJANGO_DEBUG=True`. Production enables `cloudinary_storage` through Django's
`STORAGES['default']` configuration and stores images under
`foody/profile_photos/`. The API serializes the field's storage URL, so the
frontend receives Cloudinary CDN URLs and keeps its initials fallback when the
field is empty or the image cannot be loaded. Replacements and removals delete
the previous object after the database transaction commits.

Uploads are signed server-side with the three `CLOUDINARY_*` values; an
unsigned upload preset is not used. The Cloudinary API key must be allowed to
use the Upload API and destroy assets in the target product environment.

The exact Vercel environment variables for the backend are:

```text
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<at least 32 random UTF-8 bytes>
DJANGO_CLOUDINARY_ENABLED=True
CLOUDINARY_CLOUD_NAME=<Cloudinary cloud name>
CLOUDINARY_API_KEY=<Cloudinary API key with Upload API permission>
CLOUDINARY_API_SECRET=<Cloudinary API secret>
```

Do not put these values in `VITE_*` variables. Generate a key with
`python -c "import secrets; print(secrets.token_urlsafe(48))"`, add the values
to the Vercel backend project's Production environment, and redeploy. Existing
JWT cookies signed with the previous key will no longer validate after the
deployment, so users will need to log in again; the seven-day refresh-session
policy remains unchanged for newly issued sessions.

`cloudinary.exceptions.NotAllowed` is the Cloudinary SDK's mapping for an HTTP
403 returned by the Upload API. It is raised from
`cloudinary.uploader.upload()` inside `MediaCloudinaryStorage._upload()` when
valid credentials do not have permission for the requested operation. Confirm
the Vercel values belong to the same Cloudinary product environment and that
the API key is permitted to upload and destroy assets. The API logs a redacted
traceback and safe method/path metadata for unexpected failures; it never logs
request bodies, cookies, JWTs, or Cloudinary secret values.

If the database already contains local `profile-images/` records, run this once
from a machine that still has the old `backend/media/` files and has production
Cloudinary credentials loaded. The optional flag removes each local source only
after its database update succeeds:

```powershell
python manage.py migrate_profile_images --delete-local
```

`DJANGO_API_DOCS_ENABLED` controls the interactive API documentation. It should be `True` for local development. It defaults to `False` when `DJANGO_DEBUG=False`; production documentation should only be enabled behind an appropriate deployment access control.

## PostgreSQL configuration

The configured database engine is always PostgreSQL; there is no SQLite fallback. For local PostgreSQL, use values such as:

```env
DB_HOST=127.0.0.1
DB_PORT=5432
DB_SSLMODE=prefer
```

Hosted providers commonly require `DB_SSLMODE=require` or `verify-full`. Neon can be configured with either its pooled connection URL or its direct connection URL:

```env
DATABASE_URL=postgresql://<user>:<password>@<neon-host>/<database>?sslmode=require
```

Use the pooled URL for normal web traffic and the direct URL for migration/admin workflows when your deployment guidance requires it. For Vercel/serverless production, set `DB_CONN_MAX_AGE_SECONDS=0`, leave `DB_CONN_HEALTH_CHECKS=True`, and keep `DB_DISABLE_SERVER_SIDE_CURSORS=True`; Neon then owns pooling while each short-lived function avoids retaining idle sockets. Set `DB_SSLROOTCERT` (or include `sslrootcert` in `DATABASE_URL`) when certificate verification requires a provider CA certificate. Invalid, missing, or placeholder database settings fail during Django startup. Credentials remain backend-only and must never be placed in the frontend environment.

Verify connectivity without changing the database:

```powershell
python manage.py shell -c "from django.db import connection; connection.ensure_connection(); print('PostgreSQL connection OK')"
```

## Migrations

Inspect migration state before applying changes:

```powershell
python manage.py showmigrations
python manage.py makemigrations --check
python manage.py migrate --plan
```

After confirming the target PostgreSQL database and migration plan, apply migrations:

```powershell
python manage.py migrate
```

Never reset, flush, or delete an existing database automatically. The custom user model is configured as `accounts.User` before initial migrations.

## Checks, tests, and startup

```powershell
python manage.py check
python manage.py check --deploy
python manage.py test
python manage.py runserver 127.0.0.1:8000
```

The frontend development server is normally available at `http://localhost:5173`. The backend remains independently runnable at `http://127.0.0.1:8000`.

## API documentation

Documentation is versioned with the API:

| Endpoint | Purpose |
| --- | --- |
| `/api/v1/schema/` | OpenAPI 3 schema, JSON or YAML depending on `Accept` header |
| `/api/v1/docs/` | Swagger UI |
| `/api/v1/redoc/` | ReDoc |
| `/api/v1/health/` | Lightweight process health check |
| `/api/v1/readiness/` | PostgreSQL readiness check |
| `/api/v1/accounts/register/` | Create a Foody account |
| `/api/v1/accounts/login/` | Authenticate and issue JWT cookies |
| `/api/v1/accounts/password/forgot/` | Request a generic password-reset email response |
| `/api/v1/accounts/password/reset/` | Consume a time-limited password-reset token |
| `/api/v1/accounts/password/change/` | Change the authenticated user's password |
| `/api/v1/accounts/profile/` | Retrieve or update the authenticated user's profile |
| `/api/v1/accounts/refresh/` | Rotate the refresh token and issue a new access token |
| `/api/v1/accounts/verify/` | Verify the current access-token session |
| `/api/v1/accounts/logout/` | Revoke the refresh token and clear auth cookies |
| `/api/v1/accounts/csrf/` | Bootstrap a browser CSRF token |
| `/api/v1/users/search/` | Search active users by name or email |
| `/api/v1/friend-requests/` | Send or list friend requests |
| `/api/v1/friend-requests/{id}/accept/` | Accept a pending request as its receiver |
| `/api/v1/friend-requests/{id}/reject/` | Reject a pending request as its receiver |
| `/api/v1/friends/` | List accepted friends |
| `/api/v1/friends/{id}/` | Remove an accepted friendship |
| `/api/v1/groups/resolve/` | Resolve or create a group for participants |
| `/api/v1/groups/` | List the authenticated user's active-membership groups with pagination and filters |
| `/api/v1/groups/{group_id}/` | Retrieve the authenticated active member's read-only group details projection |
| `/api/v1/dashboard/` | Retrieve the authenticated user's read-only dashboard overview |
| `/api/v1/groups/{group_id}/rotation/` | Retrieve authorized persisted rotation state |
| `/api/v1/groups/{group_id}/sessions/` | Confirm a payment with POST or retrieve paginated history with GET |

The current OpenAPI document describes the health, readiness, account, user-search, friendship, group, dashboard, rotation, payment confirmation, and transaction history response envelopes. Payment architecture, confirmation, idempotency, historical access, pagination, and Postman workflows are documented in [`TRANSACTIONS.md`](TRANSACTIONS.md). Friendship workflow details, status transitions, error cases, and group participant eligibility are documented in [`FRIENDSHIPS.md`](FRIENDSHIPS.md). Login and refresh return safe user data while access and refresh JWTs are set in HTTP-only cookies. Access tokens last 15 minutes; rotated refresh tokens last at most seven days from the original login because every refresh carries an absolute session deadline. Logout revokes the refresh token and clears both cookies; an already-issued short-lived access token can remain valid until its expiry, so clients should stop using the session immediately after logout and rely on verification for restoration.

Group identity, membership history, authorized group listing, archived historical-state rules, and optional display names are documented in [`GROUPS.md`](GROUPS.md).

Dashboard scope, statistics, limits, historical authorization boundaries, and
read consistency are documented in [`DASHBOARD.md`](DASHBOARD.md).

Frontend endpoint mapping, response contracts, Redux state requirements,
cookie-JWT/CSRF handling, and refresh invalidation are
documented in [`FRONTEND_INTEGRATION.md`](FRONTEND_INTEGRATION.md).

Rotation model relationships, historical protections, migration behavior, and
the initialization policy are documented in [`ROTATIONS.md`](ROTATIONS.md).

Cookie-authenticated state-changing requests require a CSRF token. Browser clients should first call `/api/v1/accounts/csrf/`, read the returned token (the CSRF cookie is intentionally not HTTP-only), and send it in the `X-CSRFToken` header for login, logout, refresh, password changes, profile updates, friend-request decisions, and friendship removal. DRF defaults to `IsAuthenticated`; only the documented registration, recovery, CSRF bootstrap, health/readiness, login, refresh, and logout endpoints explicitly opt into public access.

The OpenAPI document advertises the `CookieJWTAuth` cookie security scheme, request and response envelopes, and the required `X-CSRFToken` header on unsafe cookie-authenticated operations. Generate and validate it with:

```powershell
python manage.py spectacular --file .python-temp\foody-schema.yml --validate
```

The importable Postman collection is [`docs/postman/foody-auth-profile.postman_collection.json`](../docs/postman/foody-auth-profile.postman_collection.json). Set its `baseUrl`, run the CSRF bootstrap before login, and populate `resetUid`, `resetToken`, `receiverId`, `friendshipId`, `groupId`, `paymentExpectedRotationVersion`, and `paymentIdempotencyKey` only when testing those flows. Postman collection validation is static unless a configured backend is explicitly available; the Django suite remains the authoritative automated API verification.

## Password recovery and email

Password recovery is available through the three password endpoints above. A forgot-password request always returns the same successful response whether or not an active account matches the email, preventing account enumeration. Reset links use Django's `PasswordResetTokenGenerator`, expire after `DJANGO_PASSWORD_RESET_TIMEOUT_SECONDS` (one hour by default), and become invalid immediately after use. Successful password changes and resets blacklist all outstanding refresh tokens, invalidate existing access-token sessions, and clear the browser auth cookies.

Email delivery uses Django's configurable email backend. Local DEBUG development defaults to the console backend. For SMTP or a provider backend, set `DJANGO_EMAIL_BACKEND`, `DJANGO_EMAIL_HOST`, `DJANGO_EMAIL_PORT`, `DJANGO_EMAIL_HOST_USER`, `DJANGO_EMAIL_HOST_PASSWORD`, `DJANGO_EMAIL_USE_TLS` or `DJANGO_EMAIL_USE_SSL`, `DJANGO_EMAIL_TIMEOUT_SECONDS`, and `DJANGO_DEFAULT_FROM_EMAIL`. Set `DJANGO_PASSWORD_RESET_FRONTEND_URL` to the HTTPS frontend reset route in deployed environments; the backend appends `uid` and `token` query parameters. Email bodies contain the reset link, but passwords and reset tokens are never written to application logs.

Validate the generated schema from the backend virtual environment:

```powershell
python manage.py spectacular --file schema.yml --validate
```

The generated `schema.yml` is a temporary artifact and should not be committed unless the project later adopts a versioned schema workflow.

## Security and deployment notes

For production, use `DJANGO_DEBUG=False`, HTTPS CORS/CSRF origins, secure
cookies, a positive HSTS duration, and a properly protected secret. Foody's
production frontend uses a same-origin `/api/*` proxy to the fixed Django
deployment. Keep `DJANGO_AUTH_COOKIE_SAMESITE=Lax`,
`DJANGO_REFRESH_COOKIE_SAMESITE=Lax`, and `DJANGO_CSRF_COOKIE_SAMESITE=Lax`;
keep all cookie secure flags enabled, leave the access and refresh cookie
domains unset, and keep access and refresh cookies HTTP-only. Configure exact
frontend origins, never `*`.

The browser still sends the frontend origin in `Origin` on unsafe requests, so
the frontend HTTPS origin must remain in both
`DJANGO_CORS_ALLOWED_ORIGINS` and `DJANGO_CSRF_TRUSTED_ORIGINS` even though
normal browser API calls are same-origin. The legacy names
`CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS` are accepted temporarily;
configure only the new names in new environments.
`DJANGO_ALLOWED_HOSTS` must contain the backend host received by the proxy
(and the frontend host only if the hosting layer preserves it). If TLS is
terminated by a trusted reverse proxy, configure
`DJANGO_USE_X_FORWARDED_PROTO=True` only when that proxy overwrites and protects
the header; never enable it to trust arbitrary public client headers.

Vercel's serverless filesystem is ephemeral, so deploy the React/Vite frontend
to Vercel and keep the Django API on a Django-compatible HTTPS service (or a
separately configured Vercel Python function). Set
`VITE_API_BASE_URL=/api/v1/`; the frontend Vercel rewrite owns the upstream
destination. Set Cloudinary credentials only in the backend deployment's
secret environment. Do not place Cloudinary or JWT values in `VITE_*` variables.

After deployment, verify the Cloudinary path with an authenticated profile
update: bootstrap CSRF, log in, upload a profile image, upload a replacement,
then remove it with `profile_image: null`. Check the Cloudinary Media Library
for the `foody/profile_photos/` asset and confirm that the old asset is removed
after replacement/removal. The repository regression suite mocks the
Cloudinary Upload API for the same upload, URL, replacement, and destroy
contract; it does not claim a live Vercel or Cloudinary verification.

Interactive documentation is intentionally fail-closed in production by default. If it is enabled, protect it at the reverse proxy or deployment layer.
