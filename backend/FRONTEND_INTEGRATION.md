# Foody frontend integration guide

This document is the Phase 9.7 integration contract for the dashboard, group,
rotation, transaction, membership, and lifecycle APIs. It describes the
existing backend behavior. Phase 10.1 now wires the Vite client to the real
cookie-JWT authentication and profile endpoints; domain data mappings below
remain the planned follow-up integration and are intentionally outside Phase
10.1.

## Shared API contract

Use the versioned base URL `/api/v1`. Every successful response has this shape:

```json
{
  "success": true,
  "data": {},
  "message": "Human-readable result"
}
```

Errors use the same envelope and never expose another user's resource:

```json
{
  "success": false,
  "error": {
    "code": "not_found",
    "message": "The requested resource was not found.",
    "details": null
  }
}
```

Cookie JWT authentication is required for all Phase 9 endpoints. Browser
requests must include credentials so the HTTP-only access and refresh cookies
are sent. First call `GET /api/v1/accounts/csrf/`; store
`data.csrf_token` or read the non-HTTP-only CSRF cookie, then send
`X-CSRFToken` on every unsafe request. Safe GET requests do not require the
header. A 401 first uses the one shared refresh request; the client clears
authenticated state only when that refresh is expired, revoked, or invalid. A
403 is an authenticated authorization or CSRF failure; 404 is intentionally
also used for unauthorized group/request IDs.

```js
const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1/',
  withCredentials: true,
})

await api.get('/accounts/csrf/')
await api.get('/groups/<group-id>/')
```

The Phase 10.1 client keeps the CSRF token in memory and never stores access or
refresh JWTs in browser storage. Expired access-token responses share one
refresh request; only safe requests are replayed automatically.

## Phase 10.2 friend and group-resolution integration

The friend screens use the following existing endpoints and keep their UUIDs
from the server:

| UI surface | API call | Behavior |
| --- | --- | --- |
| Add friends search | `GET /users/search/?q=&page_size=` | Debounced search; stale requests are aborted/ignored. Results include `friendship_status`. |
| Friend directory | `GET /friends/?page=&page_size=` | Accepted friendships only; pagination links are retained. |
| Pending requests | `GET /friend-requests/?direction=received|sent&page=&page_size=` | Incoming and outgoing pending requests are displayed separately. |
| Send request | `POST /friend-requests/` | Body is `{ "receiver_id": "<user-uuid>" }`; 409 conflicts are shown as real API errors. |
| Accept/reject | `POST /friend-requests/{id}/accept|reject/` | Only the receiver can transition a pending request; the directory is refetched after mutation. |
| Remove friend | `DELETE /friends/{id}/` | Deletes only the authenticated user's accepted friendship. |

Participant selection loads accepted-friend UUIDs and always prepends the
authenticated user's UUID. The client never builds a canonical group key. It
first posts `participant_ids` to `POST /groups/resolve/`; an `EXISTING`
response opens `data.group_id`, while a `NEW` response previews the participants.
The create action sends `create: true`. The backend selects the first payer with
`secrets.choice()` and initializes the rotation atomically. The client never
submits a payer choice. `CREATED`, concurrent `EXISTING`, archived, and
lifecycle-conflict responses are handled from the server response. Older
clients may still submit `first_payer_id`, which is ignored.

## Endpoint-to-component mapping

| UI surface/component | API call | State and behavior |
| --- | --- | --- |
| `DashboardPage`, `ActiveGroupCard`, `RecentPaymentsCard`, `StatCard`, `UpNextCard` | `GET /dashboard/` | Replace demo dashboard data with `dashboard`; retain stats, up to ten groups, and up to ten recent payments. |
| Groups page/list | `GET /groups/?page=&page_size=&status=&operational=` | Store page metadata and results; default page size is 20, maximum 50. Apply server filters before rendering. |
| `GroupDetailPage` | `GET /groups/{group_id}/` | Store one read-only details projection, including members, rotation, statistics, recent transactions, and `available_actions`. |
| Rotation panel/detail | `GET /groups/{group_id}/rotation/` | Store persisted rotation separately from group details when refreshed; historical/blocked responses are still readable to active members. |
| `TransactionHistoryPage` | `GET /groups/{group_id}/sessions/?page=&page_size=` | Store paginated immutable payments; newest-first ordering is server-defined. Use `count`, `next`, and `previous` for navigation. |
| `PaymentConfirmationPage` | `POST /groups/{group_id}/sessions/` | Send only `amount`, optional `notes`, `idempotency_key`, and `expected_rotation_version`. On success refresh dashboard, group details, rotation, and history. |

The existing routes are `/dashboard`, `/groups`, `/groups/:groupId`,
`/groups/:groupId/confirm-payment`, and `/payments`.

## Response structures

Group list and history use the same page shape:

```json
{
  "count": 2,
  "next": "http://.../groups/?page=2",
  "previous": null,
  "results": []
}
```

Group summaries/details include lifecycle status, operational state, member
status, historical/current payer projections, rotation version, confirmed
payment totals, timestamps, links, and action availability. A blocked or
archived group returns `operational: false`; it remains historical data and is
not implicitly reactivated by a GET.

Payment items contain `id`, `group_id`, string `amount`, `currency`, `notes`,
`status`, immutable snapshot-backed `payer`, complete `participants`,
`rotation_version_before`, `rotation_version_after`, and `created_at`.
`idempotency_key` and replay metadata are not returned in history. The payment
confirmation response adds `replayed` and returns HTTP 201 for a new payment or
HTTP 200 for an authorized exact replay.

Lifecycle request items contain the request/operation/status, initiator and
approval snapshots, required and received approval counts, the authenticated
user's decision, `created_at`, `expires_at`, effective `resolved_at` and
`resolution_reason`, `available_actions`, and the resulting group lifecycle
status. A pending request whose deadline has passed is projected as expired on
reads and cannot execute.

## Redux state requirements

Keep the existing `auth`, `groups`, `groupSelection`, `friendsDirectory`, and
`settings` slices. Add API-backed state (as separate slices or RTK query
equivalents) for:

- `dashboard`: `status`, `data`, `error`, `lastLoadedAt`.
- `groups`: `results`, `count`, `next`, `previous`, active filters, load/error state.
- `groupDetails[groupId]`: details projection, load/error state, and refresh timestamp.
- `rotation[groupId]`: persisted rotation projection and load/error state.
- `transactions[groupId]`: results, pagination links/count, and load/error state.
- `csrfToken`: bootstrap state and token; never put JWT values in Redux or local storage.

Use server `id`/UUID values as keys. Treat group and payment projections as
read-only snapshots; do not locally advance rotation or synthesize a confirmed
payment. A successful mutation should invalidate the affected group, rotation,
history, lifecycle, and dashboard queries as applicable.

## Loading, empty, and error states

Each page should distinguish initial loading from a refresh. Show skeleton or
busy content during the initial request, an explicit empty state for zero
  groups/transactions, and an inline retry action for 5xx or
network errors. Preserve existing data during a background refresh where
possible.

Map 400 to field/filter validation, 401 to session recovery, 403 to a denied
action or CSRF failure, 404 to a missing/unauthorized resource, 409 to a stale
or lifecycle conflict that requires refetching, and 429 to a retry-after delay.
Do not display raw `details` values as trusted HTML. For history, an empty page
is valid for an exited member whose snapshot-filtered history is empty only if
the endpoint authorizes that membership; an exited nonparticipant receives 404.

## Payment confirmation refresh

The payment form must generate one stable idempotency key per logical submit and
send the rotation version read from the latest server projection. Disable the
submit control while the request is in flight. For 201 or an authorized 200
replay, invalidate/refetch, in this order or in parallel:

1. `GET /dashboard/`
2. `GET /groups/{group_id}/`
3. `GET /groups/{group_id}/rotation/`
4. `GET /groups/{group_id}/sessions/`

For 409, refetch the group and rotation before allowing another attempt. Never
advance a local rotation in response to a failed request.

## Group exit and lifecycle workflows

1. **Exit:** show a confirmation dialog, POST `/leave/` with CSRF, then remove
   the group from active dashboard/list state. The exited user may still read
   only historical payments containing their immutable membership snapshot; this
   does not restore rotation access, payment confirmation, or group reactivation.
2. **Archive:** POST `/archive/`, then poll/refetch lifecycle detail or refresh
   it after another member approves. The group changes to `archived` only after
   unanimous approval executes.
3. **Restore:** active members of an archived group POST `/restore/`. Restore
   is blocked after permanent membership exit or invalid rotation state. It
   likewise requires unanimous approval.
4. **Approve/reject/cancel:** show only actions returned as enabled by
   `available_actions`. Approve is idempotent for the same member; reject and
   cancel are terminal. After every action refetch lifecycle detail and group
   state. Expired or terminal requests must be rendered read-only.

Active members can read archived groups and historical payments. Exited members,
nonmembers, and cross-group request IDs must be treated as not found. No client
route or cached response may infer access beyond the server response.

## Related references

- [`README.md`](README.md) — backend setup, endpoint index, OpenAPI and Postman.
- [`GROUPS.md`](GROUPS.md) — group identity, listing/details and lifecycle policy.
- [`DASHBOARD.md`](DASHBOARD.md) — dashboard scope and consistency.
- [`ROTATIONS.md`](ROTATIONS.md) — persisted rotation and historical access.
- [`TRANSACTIONS.md`](TRANSACTIONS.md) — payment confirmation and snapshot-backed history.
- [`../docs/postman/foody-auth-profile.postman_collection.json`](../docs/postman/foody-auth-profile.postman_collection.json) — executable request examples.
