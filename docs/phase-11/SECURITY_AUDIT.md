# Security Audit

## Verified

- JWT access and refresh tokens are issued through HTTP-only cookies; frontend auth tokens are not stored in localStorage.
- Refresh rotation and blacklist support are configured.
- CSRF middleware remains enabled; unsafe cookie-authenticated requests require `X-CSRFToken`.
- Credentialed CORS uses explicit origin allowlists; wildcard CORS is disabled.
- Production-like settings require secure cookies, HTTPS redirect, HSTS, and HTTPS password-reset URLs when `DJANGO_DEBUG=False`.
- Passwords use Django hashing and validators; API serializers exclude passwords and tokens.
- Group and payment access is enforced by authenticated membership and current-payer checks.
- Profile image uploads are validated and normalized server-side.
- Tracked-file inspection found only `.env.example` files; local `.env` files are ignored and their values were not reproduced.
- `npm audit --audit-level=high`: 0 vulnerabilities.
- `pip-audit -r requirements/base.txt`: initially reported 42 advisories for Pillow 12.3.0; Pillow was upgraded to 13.0.0 and the audit now reports no known vulnerabilities.

## Deployment check

`python manage.py check --deploy` under the local DEBUG configuration reports expected development warnings for DEBUG, HTTP redirect/cookies, and disabled HSTS. A production-like rerun with HTTPS origins, secure cookies, redirect, and one-year HSTS reduced this to Django's optional `SECURE_HSTS_PRELOAD` warning.

## Dependency result

Both JavaScript and Python dependency audits are complete and clean after the Pillow upgrade. No credentials or token values were included in the reports.
