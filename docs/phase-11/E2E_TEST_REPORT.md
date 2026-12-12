# End-to-End Test Report

## Executed

- Public authentication smoke test: 1 passed.
- Authenticated suite: 3 passed — fresh registration/login with invalid-credential check, multi-tab logout/stale-cookie rejection, and the full two-user workflow.
- Repeated critical authentication workflow: 10/10 passed.
- Full two-user workflow: friend request and acceptance, automatic group resolution, first-payer selection, direct group details, two payment confirmations with rotation advancement, payment count/history projection, profile photo upload, and second-context visibility.
- The tests start Vite and Django readiness servers and use isolated browser contexts with unique test accounts; no API mocks are used for these flows.

## Important observations

The original client-side auth boundary was missing the credentialed CSRF/session setup required by the backend. The corrected client sends the CSRF header on unsafe requests and excludes session endpoints from refresh replay. Final browser runs returned successful login responses and produced no unexpected login 403s. A group-preview navigation race and a group-detail update loop were also found and fixed during the workflow.

## Environment note

The local harness uses unique test data in the existing PostgreSQL test environment and never deletes existing user data. CI is configured to run the same browser job with its own PostgreSQL service.
