# Regression Report

## Results

- Backend full regression: 370 passed, 7 intentional skips.
- Backend critical regression: 315 passed, 6 intentional skips.
- PostgreSQL concurrency regression: 18 passed.
- Frontend unit/integration regression: 33 passed.
- Frontend production build: passed.
- Browser regression: 3 authenticated tests passed; repeated auth 10/10 passed; public smoke passed.
- Migration consistency: passed; no model changes detected.
- Django system check: passed.
- ESLint: passed with 0 errors and 0 warnings.
- npm audit and pip-audit: clean.

## Remaining visual-QA follow-up

Responsive screenshot comparison at 360/390/768/1024/1440px remains a visual-QA follow-up; the requested functional authenticated workflow and isolated browser-context payment path are green.
