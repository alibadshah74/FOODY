# Frontend Test Report

## Executed

- `npm run test:coverage -- --reporter=dot` — 6 test files, 33 tests passed.
- `npm run lint` — passed with 0 errors and 0 warnings.
- `npm run build` — passed; 1,754 modules transformed; JavaScript 484.33 kB raw / 150.20 kB gzip.

## Coverage

- Overall statements: 17.81% (259/1,454).
- Overall branches: 19.31% (203/1,051).
- Overall functions: 18.45% (86/466).
- Overall lines: 19.41% (241/1,241).
- LoginForm: 93.33% statements, 88.23% branches, 90% functions.
- API service: 88.07% statements, 72.72% branches, 91.48% functions.
- Services aggregate: 89.92% statements and 92.72% functions.
- Auth reducer: 100% statements, 87.5% branches, 100% functions.
- Domain mappers: 100% statements and functions.
- Components aggregate: 87.87% statements and 70% functions.
- Avatar: 100% statements and functions.

The 80% critical-module target is met for the authentication, API, mapping, and business-facing component modules measured above. Overall coverage remains lower because the remaining page/layout presentation surface is not in the meaningful critical-module set.
