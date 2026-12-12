# Backend Test Report

## Executed

- Final full regression: `python manage.py test --keepdb` — 370 passed, 7 skipped, 0 failed, 207.285 seconds.
- Targeted critical suite: 315 passed, 6 skipped, 0 failed.
- Targeted PostgreSQL concurrency suite: 18 passed, 0 failed, 19.549 seconds. This covered payment confirmation, group creation, lifecycle request serialization, rotation initialization, and rotation advancement.
- Backend branch coverage: `coverage run --source=apps --branch manage.py test --keepdb` — 370 passed, 7 skipped; `coverage report --include="apps/*"` — 8,031 statements, 92% total coverage.
- `python manage.py check` — passed with no issues.
- `python manage.py makemigrations --check --dry-run` — no changes detected.

The suite covers registration/login/session cookies, CSRF, password recovery, friendship authorization, canonical group identity, rotation persistence and concurrency, payment idempotency and stale-version conflicts, historical snapshots, authorization, and profile image validation.

## Intentional skips

All seven skips are for the removed public Group Management API, not current auth, payment, concurrency, or data-integrity behavior:

- Dashboard: `test_exit_integrates_dashboard_group_details_rotation_and_history`.
- Groups `LifecycleApiTests`: `test_archive_request_creation_duplicate_and_response_projection`, `test_list_detail_filters_pagination_and_gets_are_read_only`, `test_authorization_and_idor_return_not_found`, `test_csrf_and_decision_endpoints_are_enforced`, `test_unanimous_approval_executes_archive_and_restore_through_api`, and `test_rejection_cancellation_restore_block_and_effective_expiration`.

The historical model/service records remain supported; the removed API was not restored.

## Environment

The suite used the existing isolated PostgreSQL test database with `--keepdb`; no user data was deleted. CI also contains a fresh PostgreSQL job definition for clean-database verification.
