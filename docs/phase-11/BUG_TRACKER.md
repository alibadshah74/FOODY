# Phase 11 Bug Tracker

| ID | Severity | Reproduction | Root cause | Resolution | Status |
|---|---|---|---|---|---|
| QA-001 | Medium | Run Django tests with an existing test database in a noninteractive shell | Django prompts before deleting the stale database and receives EOF | Baseline documented; CI uses a fresh PostgreSQL service and local runs use `--keepdb` | Documented |
| API-001 | Low | Run `python manage.py check` before the schema fix | Three password compatibility routes reused the same decorated view and generated duplicate operation IDs | Added explicit compatibility wrappers and unique schema operation IDs | Resolved |
| AUTH-001 | High | Visit guest routes while the API is running and inspect 401 traffic | `verify/` 401 responses were eligible for generic refresh replay | Added `accounts/verify/` to session endpoints excluded from refresh replay | Resolved |
| UI-001 | High | Render Avatar with null, object, array, number, or broken image URL | Unvalidated avatar values reached string operations or image rendering | Centralized safe name/src normalization and broken-image fallback | Resolved |
| TEST-001 | Medium | Attempt to run frontend tests before Phase 11 setup | No frontend test runner or browser configuration existed | Added Vitest, RTL, Playwright, coverage, and CI configuration | Resolved |
| AUTH-002 | High | Fresh-browser registration followed by login against the cookie-authenticated API | The original client did not establish credentialed CSRF/session handling; the reported historical 403 was not reproducible after the fix | Added credentialed Axios requests, CSRF bootstrap/header injection, and session-endpoint refresh exclusions | Resolved; 10/10 repeated auth runs pass |
| GROUP-001 | High | Create a group through the real browser and open its detail page | Group preview cleared Redux selection before navigation, so its empty-selection effect redirected to creation | Guarded the preview redirect during resolved-group navigation | Resolved |
| GROUP-002 | High | Open a newly-created group detail page after resolution | Redux cache updates changed the loader callback identity and caused a maximum-update-depth loop | Stabilized the cached detail reference | Resolved |
| DEP-001 | High | Run `pip-audit -r requirements/base.txt` | Pillow 12.3.0 had 42 known advisories | Upgraded Pillow to 13.0.0 and reran the audit | Resolved; no known vulnerabilities |
