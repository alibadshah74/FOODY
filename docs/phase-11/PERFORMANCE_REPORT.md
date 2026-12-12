# Performance Report

## Measurements captured

- Frontend production build: 11.87 seconds; 1,754 modules; JS 484.33 kB raw / 150.20 kB gzip; CSS 84.60 kB raw / 14.46 kB gzip.
- Final full backend regression: 207.285 seconds for 370 tests, including concurrency and schema checks.
- Targeted PostgreSQL concurrency suite: 19.549 seconds for 18 tests.
- Backend coverage run: 148.077 seconds for 370 tests.

## Not measured

No controlled request-timing benchmark was run for login, group resolution, group details, or payment confirmation. The requested sub-second targets therefore remain unverified; a repeatable benchmark with a seeded database and request-count capture is a deployment follow-up.
