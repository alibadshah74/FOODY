# Foody transactions

The transactions app provides immutable confirmed payment history, an atomic
confirmation service, the Phase 8.5 confirmation API, and the Phase 8.6
paginated history API. Payment reversal remains deferred.

## Payment

`Payment` is an immutable confirmed record for one group rotation turn.

- UUID primary key.
- Protected references to `Group` and the historical payer `GroupMembership`.
- INR-only amount between `0.01` and `10000.00`, stored with two decimal places.
- Optional notes, normalized so omitted, empty, and whitespace-only values are
  stored as `NULL`; notes are limited to 500 characters.
- `confirmed` is the only supported status.
- Required opaque idempotency key, limited to 128 ASCII characters matching
  `[A-Za-z0-9._~-]+`.
- Both the prior and resulting rotation versions are stored. The resulting
  version must be exactly one greater than the prior version.
- Server-generated `created_at` timestamp.

The database permanently enforces unique `(group, idempotency_key)` and
unique `(group, rotation_version_before)`. The latter guarantees that two
confirmed payments cannot claim the same rotation turn, even with different
idempotency keys.

## Participant snapshots

`PaymentParticipantSnapshot` stores one normalized row per participant at the
time of confirmation:

- Protected `Payment` and `GroupMembership` references.
- Snapshot user UUID and display name.
- Original circular rotation position.

Snapshots are not rebuilt from current profiles. A later profile-name change or
permanent membership exit therefore cannot alter historical payment output.
The database enforces unique `(payment, membership)`, unique
`(payment, rotation_position)`, and nonnegative positions. The membership
foreign key index supports lookup of payments involving a historical
membership; no redundant index is added.

## Immutability and admin access

Payment and snapshot model `save()` methods validate supported changes and
reject changes to historical fields. Their `delete()` methods reject deletion.
Their querysets also reject ordinary `update()`, `delete()`, and
`bulk_update()` calls. The
models use protected foreign keys and have read-only Django admin registrations
with creation, editing, deletion, and bulk actions disabled.

These are supported application and ORM protections, not absolute database
immutability. Raw SQL, database-owner operations, and ORM operations that
bypass model/queryset methods can bypass application guards. Future services
must validate objects before any bulk insert and must never use bulk updates for
historical records.

## Confirmation service invariants

The atomic confirmation service enforces the invariants that ordinary
model constraints cannot express:

- The payer is the current active rotation payer.
- The group is eligible for new payments.
- The expected rotation version matches the locked rotation.
- Every original participant has exactly one snapshot.
- The payer appears in the snapshot set.
- Snapshot positions match the persisted rotation order.
- Payment creation and `advance_rotation()` commit or roll back together.

The existing rotation service remains unchanged. Models do not call it from
`save()` or signals.

## Payment request validation

`transactions.services.normalize_payment_request()` is the reusable,
non-mutating request boundary for payment confirmation. It accepts only:

- `amount`
- `notes`
- `idempotency_key`
- `expected_rotation_version`

Currency is assigned internally as `INR`. Payer identity, status, snapshots,
timestamps, next payer, and currency fields supplied by a client are rejected.

The normalized representation contains a `Decimal` amount quantized to two
decimal places, canonical notes, the unchanged case-sensitive idempotency key,
the validated expected rotation version, and server-assigned `INR` currency.
Invalid precision, floats, booleans, non-finite values, malformed amounts,
invalid versions, malformed tokens, and oversized notes are rejected without
rounding or truncation.

## Idempotency lookup and replay

`transactions.services.check_payment_idempotency()` is a non-mutating helper
for the permanent `(group, idempotency_key)` scope. It returns one of four
structured outcomes:

- `new_request` when no payment owns the key.
- `authorized_replay` with the original `Payment` and persisted participant
  snapshots.
- `idempotency_conflict` when normalized amount, notes, currency, or expected
  rotation version differs from the stored request.
- `unauthorized_replay` when the requester is not the original payer.

Authorization is evaluated before a payment or snapshot is returned. The
original payer may replay their historical payment even after the rotation has
advanced, their turn has returned, the group is archived, or their membership
has permanently exited. This is historical replay only; it does not restore
membership or authorize a new payment.

Replay data is loaded from the immutable payment row and its participant
snapshot rows. It is never reconstructed from current profile names, current
membership status, or current rotation state. Unauthorized callers receive no
payment object or identifying details.

The lookup helper does not acquire locks and does not create or modify records.
Phase 8.4 must call it after acquiring the existing group-first locks inside
the outer confirmation transaction. A standalone lookup is not sufficient for
concurrent duplicate protection; the database uniqueness constraints remain
authoritative.

## Atomic confirmation service

`transactions.services.confirm_payment(user, group_id,
normalized_request)` is the internal confirmation boundary. It does not expose
an endpoint and accepts only a `NormalizedPaymentRequest`.

The service opens one outer `transaction.atomic()` block and locks rows in this
order:

```text
Group -> GroupRotation -> GroupMembership -> RotationMember
```

It performs the idempotency lookup after acquiring those locks. Authorized
replays return the original payment and snapshots without checking current
payment eligibility, creating rows, or advancing the rotation. New requests
then validate active membership, group lifecycle eligibility, rotation
integrity, current-payer identity, and expected version.

For a new confirmation, both rotation versions are calculated before the
immutable payment is inserted. One snapshot is saved for every locked rotation
member, preserving membership ID, user ID, display name, and position. The
service then calls the existing `advance_rotation()` implementation and verifies
that the actual result is exactly the stored after-version and advances from
the stored payer. Any failure, including a failure after advancement, raises
out of the outer transaction and rolls back the payment, snapshots, and
rotation update together.

Payment uniqueness conflicts are isolated in a savepoint and rechecked through
the idempotency helper so a concurrent authorized retry can replay safely.
The database uniqueness constraints remain the final safeguard.

## Payment confirmation API

`POST /api/v1/groups/{group_id}/sessions/` is the only transaction write API
implemented in Phase 8.5. It uses the HTTP-only cookie JWT authentication
scheme, `IsAuthenticated`, and the required `X-CSRFToken` header. The request
body contains only `amount`, optional `notes`, `idempotency_key`, and
`expected_rotation_version`; server-controlled fields such as currency,
status, payer, timestamps, snapshots, and rotation results are rejected.

Successful new confirmations return `201` and successful authorized replays
return `200`. Both use the standard Foody response envelope. The response
contains the persisted payment data, historical payer identity, historical
participant snapshots, before/after rotation versions, creation time, and a
`replayed` flag. It never exposes the idempotency token or private profile
fields, and names come from persisted snapshots rather than current profiles.

The view delegates validation and all authorization/state decisions to the
normalizer and `confirm_payment()`. In particular, idempotency is checked
before new-payment eligibility so an original payer can replay after a later
turn, membership exit, or group archival. New confirmations require the
current active payer and an eligible, initialized, internally consistent
rotation.

Expected failures are mapped to the versioned API envelope: malformed input
is `400`, missing or unauthorized group access is `404`, a non-current payer
is `403`, stale/blocked/invalid-rotation/idempotency conflicts are `409`, and
rate limiting is `429`. Error details contain only stable safe reason codes,
not payment values, profile data, or implementation messages.

The endpoint has its own per-user `payment_confirmation` throttle, configurable
with `DJANGO_PAYMENT_CONFIRMATION_THROTTLE_RATE` and defaulting to
`10/minute`. This allows ordinary browser retries while bounding repeated
state-changing submissions independently of group resolution and lifecycle
limits. Payment reversal and frontend history flow remain outside this phase.

### Confirmation request example

```json
{
  "amount": "120.00",
  "notes": "Chai and snacks",
  "idempotency_key": "foody-payment-example-001",
  "expected_rotation_version": 1
}
```

The authenticated cookie-JWT user is the only possible payer. The client does
not provide payer identity, currency, status, snapshots, timestamps, or the
next payer. New confirmations return `201`; an identical authorized replay
returns `200` with the original payment and replay metadata. The response
amount is serialized as a string, and replay responses are not history records.

Confirmation errors use the standard API envelope: `400` for validation,
`401` for missing or invalid authentication, `403` for missing CSRF or a
non-current payer, `404` for missing or unauthorized group access, `409` for
stale/lifecycle/rotation/idempotency conflicts, and `429` for the dedicated
payment-confirmation throttle.

## Transaction history API

`GET /api/v1/groups/{group_id}/sessions/` is a read-only, page-number-paginated
history endpoint. It uses the standard success envelope with `count`, `next`,
`previous`, and `results`. Results are ordered deterministically by
`created_at DESC, id DESC`, with a default page size of 20 and a maximum of 50.
The endpoint shares the sessions URL with POST confirmation, but has its own
OpenAPI operation ID, response serializer, and safe GET behavior. GET does not
require CSRF and does not consume the payment-confirmation throttle.

The approved history authorization policy is:

- Active members may retrieve the complete payment history for the group,
  including when the group is archived or lifecycle-blocked.
- Permanently exited members may retrieve only payments whose immutable
  `PaymentParticipantSnapshot` set contains their historical membership.
- Exited members without a matching payment snapshot, nonmembers, and users
  requesting nonexistent groups receive the same `404` response.
- Exited-member history access never grants rotation access, payment
  confirmation authority, membership restoration, or group reactivation.

Authorization is resolved before the payment queryset is paginated or counted.
Exited-member filtering is applied at the payment queryset level, while each
returned item still contains its complete persisted historical payer and
participant snapshot data. Current profile names, emails, membership status,
and rotation state are not used to reconstruct history. Idempotency keys,
replay metadata, credentials, and internal database details are never exposed.

History retrieval performs no writes, rotation initialization, locks,
advancement, payment mutation, or snapshot mutation. The queryset uses the
group and membership authorization filter first, then `select_related()` and a
single ordered `Prefetch()` for snapshots to avoid per-payment snapshot or
profile queries.

### History response example

```json
{
  "success": true,
  "data": {
    "count": 1,
    "next": null,
    "previous": null,
    "results": [
      {
        "id": "payment-uuid",
        "group_id": "group-uuid",
        "amount": "120.00",
        "currency": "INR",
        "notes": "Chai and snacks",
        "status": "confirmed",
        "payer": {
          "membership_id": "membership-uuid",
          "user_id": "user-uuid",
          "display_name": "Majid"
        },
        "participants": [],
        "rotation_version_before": 1,
        "rotation_version_after": 2,
        "created_at": "2026-12-10T12:00:00Z"
      }
    ]
  },
  "message": "Payment history retrieved successfully."
}
```

History results never include `idempotency_key` or `replayed`. Empty histories
return the same envelope with `count: 0`, an empty `results` array, and null
pagination links. Supported query parameters are `page` and `page_size`; page
size defaults to 20 and is capped at 50. Invalid page numbers use the standard
DRF not-found error envelope.

### Postman testing

Import `docs/postman/foody-auth-profile.postman_collection.json`, set
`baseUrl`, and run CSRF bootstrap followed by login. The
`Payment Confirmation and Transaction History` folder uses `groupId`,
`paymentExpectedRotationVersion`, `paymentIdempotencyKey`, `paymentId`,
`historyPageSize`, and `exitedMembershipId` variables. Preserve the original
idempotency key and expected version for replay; generate a new key only for a
new logical payment. Confirmation, lifecycle, and leave requests mutate
development data and must not be run against production. Collection JSON
validation is static unless requests are deliberately run against an isolated
configured backend.

## Future phases

- Payment reversal remains deferred until an approved audit and rotation policy
  exists.
