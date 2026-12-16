# Foody

Foody is a single-repository monolithic application. The React/Vite frontend and Django/DRF backend live in the same repository while remaining independently runnable during development.

For new groups, the backend randomly selects the first payer from all validated
participants and persists the initial circular rotation atomically. Group
previews do not create groups, and reopening or retrying a group preserves its
saved payer and rotation.

## Project structure

```text
Foody/
├── frontend/              # React + Vite + Tailwind CSS
│   ├── public/
│   └── src/
│       ├── assets/
│       ├── components/
│       ├── pages/
│       ├── layouts/
│       ├── routes/
│       ├── features/
│       ├── services/
│       ├── store/
│       ├── hooks/
│       └── utils/
├── backend/               # Django + Django REST Framework
│   ├── config/
│   ├── apps/
│   │   ├── accounts/
│   │   ├── friendships/
│   │   ├── groups/
│   │   ├── rotations/
│   │   ├── transactions/
│   │   └── common/
│   └── requirements/
└── docs/
```

The project currently contains the initial account registration/login flow plus setup and configuration. Friendships, groups, rotations, transactions, and their domain workflows are implemented incrementally.

## Frontend setup

Requirements: Node.js and npm.

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

The frontend runs at <http://localhost:5173>. The Vite setup uses Tailwind CSS 4 through `@tailwindcss/vite`; no legacy Tailwind config file is required for this initial setup.

To create a production build:

```powershell
npm run build
```

### Vercel deployment

The frontend is Vercel-compatible and can be deployed with `frontend/` as the
Vercel project root. Browser requests use the same-origin `/api/v1/` base URL.
`frontend/vercel.json` proxies `/api/*` to the fixed Django deployment before
the SPA fallback, so authentication cookies are first-party to the frontend.
The Vite development server provides the equivalent `/api` proxy to local
Django.

Deploy the backend first, then configure the frontend project and run
`npm run build` with output directory `dist`. The Django API must run on a
Django-compatible HTTPS service (or an explicitly configured Vercel Python
function); Vercel's local filesystem is not durable for Django media.

For the production API, set `DJANGO_DEBUG=False`, exact HTTPS CSRF/CORS
origins, secure cookies, and the backend-only Cloudinary variables. The
same-origin proxy uses host-only `Secure`, `HttpOnly`, `SameSite=Lax` access and
refresh cookies; leave both cookie-domain variables unset. Set
`DJANGO_USE_X_FORWARDED_PROTO=True` only when the trusted Vercel/proxy layer
overwrites `X-Forwarded-Proto` and direct untrusted proxying is not allowed.
Profile photos are stored in Cloudinary under `foody/profile_photos/`, and the
API returns their CDN URLs. Never expose Cloudinary credentials or
authentication cookies/tokens through frontend environment variables.

## Backend setup

Requirements: Python 3.12+, PostgreSQL, and network access to the configured PostgreSQL server.

Create and activate a virtual environment from the repository root:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements\base.txt
Copy-Item .env.example .env
```

Open `backend/.env` and replace the placeholder database values and development secret with local values. Then start Django:

- Local PostgreSQL: use `DB_HOST=127.0.0.1`, `DB_PORT=5432`, and usually `DB_SSLMODE=prefer` (or `disable` when SSL is explicitly disabled locally).
- Hosted PostgreSQL: use the provider hostname, port, credentials, and `DB_SSLMODE=require` or `verify-full` as required by the provider. Set `DB_SSLROOTCERT` when certificate verification requires a CA file.
- Local React/Vite development uses the explicit `http://localhost:5173` and `http://127.0.0.1:5173` CORS and CSRF origins in `.env.example`. Add a new frontend origin to both variables; wildcard origins are rejected.

```powershell
python manage.py check
python manage.py shell -c "from django.db import connection; connection.ensure_connection(); print('PostgreSQL connection OK')"
python manage.py test apps.common
python manage.py runserver
```

The settings fail clearly if the secret, allowed hosts, database credentials, port, or SSL mode are missing or invalid. The database engine is fixed to PostgreSQL; there is no SQLite fallback.

For production deployment, set `DJANGO_DEBUG=False`, use HTTPS origins in both origin lists, enable the secure cookie flags, and set `DJANGO_HSTS_SECONDS` to a positive value. If a trusted reverse proxy terminates TLS, set `DJANGO_USE_X_FORWARDED_PROTO=True` only when it overwrites and protects `X-Forwarded-Proto`. HSTS preload is opt-in and requires at least one year of HSTS with subdomains included. TLS, proxy header handling, secret management, and static/media serving must be configured at the deployment layer.

The API server runs at <http://127.0.0.1:8000>.

The versioned API namespace is `/api/v1/`. Shared health endpoints are available
at `/api/v1/health/` and `/api/v1/readiness/`. Implemented group, dashboard,
rotation, payment-history, membership, and lifecycle endpoints are indexed in
[`backend/README.md`](backend/README.md); frontend wiring is documented in
[`backend/FRONTEND_INTEGRATION.md`](backend/FRONTEND_INTEGRATION.md).

Backend setup and API documentation details are maintained in
[`backend/README.md`](backend/README.md).

`DJANGO_LOG_LEVEL` (`DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`) and
`DJANGO_LOG_FORMAT` (`simple` or `verbose`) control console logging. Production
deployments should route these logs through the hosting platform and must not put
secrets or request bodies into application log messages.

The accounts app now provides the UUID-based, email-authenticated custom user model. After PostgreSQL connectivity is confirmed, inspect and apply migrations:

```powershell
python manage.py showmigrations
python manage.py migrate
python manage.py test apps.accounts
```

Do not reset or delete an existing database. Future model relationships should reference `settings.AUTH_USER_MODEL` rather than importing a concrete user model directly.

## Installed dependencies

Frontend: React, React DOM, Vite, Tailwind CSS, React Router DOM, Redux Toolkit, React Redux, Axios, and Lucide React.

Backend: Django, Django REST Framework, SimpleJWT, drf-spectacular, PostgreSQL driver (`psycopg[binary]`), Django CORS Headers, Pillow, python-dotenv, Cloudinary, and django-cloudinary-storage.

## Development conventions

- JavaScript and JSX are used on the frontend; TypeScript is not included.
- Frontend and backend stay in this one repository and are deployed as one monolithic application boundary.
- Secrets belong in ignored `.env` files; only placeholder `.env.example` files are committed.
- Feature code should be added within the existing app and feature boundaries as the product is implemented.
