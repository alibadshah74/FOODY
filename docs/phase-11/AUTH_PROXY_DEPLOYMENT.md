# Foody same-origin authentication deployment

## Architecture

The browser calls `/api/v1/` on the frontend origin. Vercel rewrites that path
to the fixed Django origin in `frontend/vercel.json`; it does not accept an
upstream host from a query parameter or request path. Local Vite development
uses the equivalent proxy to `http://127.0.0.1:8000`. The same fixed proxy is
provided for `/media/*` so local filesystem profile images remain same-origin;
production profile images normally resolve directly to Cloudinary URLs.

This keeps access and refresh JWT cookies first-party while preserving
HTTP-only cookies, CSRF headers, refresh rotation, refresh blacklisting, and
the seven-day absolute session boundary.

## Frontend variables

Set the frontend Vercel project's build-time variables:

```text
VITE_API_BASE_URL=/api/v1/
VITE_API_TIMEOUT_MS=15000
```

Do not set `VITE_API_BASE_URL` to the public Django hostname. Do not put JWT,
database, email, or Cloudinary credentials in any `VITE_*` variable.

## Backend variables

For the current deployment, configure the backend environment with values in
this shape, replacing only deployment-specific secrets and hostnames:

```text
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=foody-backend-side.vercel.app
DJANGO_CORS_ALLOWED_ORIGINS=https://foody-client-side.vercel.app
DJANGO_CSRF_TRUSTED_ORIGINS=https://foody-client-side.vercel.app

DJANGO_SECURE_SSL_REDIRECT=True
DJANGO_USE_X_FORWARDED_PROTO=True
DJANGO_HSTS_SECONDS=31536000
DJANGO_HSTS_INCLUDE_SUBDOMAINS=True

DJANGO_AUTH_COOKIE_SECURE=True
DJANGO_AUTH_COOKIE_SAMESITE=Lax
DJANGO_AUTH_COOKIE_PATH=/
DJANGO_REFRESH_COOKIE_SECURE=True
DJANGO_REFRESH_COOKIE_SAMESITE=Lax
DJANGO_REFRESH_COOKIE_PATH=/
DJANGO_CSRF_COOKIE_SECURE=True
DJANGO_CSRF_COOKIE_SAMESITE=Lax
```

Leave `DJANGO_AUTH_COOKIE_DOMAIN` and `DJANGO_REFRESH_COOKIE_DOMAIN` unset.
`DJANGO_USE_X_FORWARDED_PROTO=True` is safe only when the deployed proxy
overwrites `X-Forwarded-Proto` and the backend is not reachable through an
untrusted proxy that can supply that header. If the hosting platform does not
provide that guarantee, use its documented HTTPS scheme integration instead
and keep the setting false.

Keep the existing JWT lifetime variables unchanged:

```text
DJANGO_JWT_ACCESS_TOKEN_LIFETIME_MINUTES=15
DJANGO_JWT_REFRESH_TOKEN_LIFETIME_DAYS=7
```

## Deployment order

1. Deploy or verify the backend with the production environment and migrations.
2. Verify `/api/v1/health/` and `/api/v1/readiness/` on the backend origin.
3. Deploy the frontend with Vercel Root Directory `frontend` and
   `VITE_API_BASE_URL=/api/v1/` so the build includes `frontend/vercel.json`.
4. On the frontend deployment, request `/api/v1/health/` with
   `Accept: application/json` and check for HTTP 200, JSON, and `data.status = "ok"`.
   With no cookies, `/api/v1/accounts/verify/`, `/api/v1/accounts/profile/`,
   `/api/v1/friends/`, and `/api/v1/dashboard/` must each return HTTP 401 and JSON.
   Use these exact trailing-slash URLs and check the responses before promotion.
5. In a fresh browser profile, run signup, login, refresh/session restoration,
   logout, profile update, and one protected application flow.
6. Inspect cookies only through browser developer tools or an approved test
   harness: access and refresh must be host-only, Secure, HttpOnly, and Lax;
   CSRF must be host-only, Secure, readable by the frontend, and Lax.

## Migration and rollback

Old cookies scoped to `foody-backend-side.vercel.app` are not sent to the new
frontend-origin `/api` route. They cannot authenticate the new route and are
harmlessly ignored. Users with only those cookies may need to log in once; a
successful login creates the new frontend-origin cookies. Logout clears the
new cookies using the same names, paths, domains, and attributes used when
creating them.

To roll back, redeploy the previous frontend build and restore its previous
`VITE_API_BASE_URL`. Do not change cookie names or delete database sessions as
part of a proxy rollback. If the old cross-origin deployment is restored, its
cookie settings must again use `SameSite=None; Secure`, and browser privacy
restrictions may return.

## Verification limits

Chromium, Firefox, and WebKit automation can validate the route, cookie, CSRF,
and session contracts. WebKit is not Safari, and Chromium is not Brave;
real Safari, Brave Shields, mobile browsers, and private browsing still require
manual testing on those products with third-party cookies blocked.
