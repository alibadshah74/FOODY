# Foody Dashboard

## Endpoint

`GET /api/v1/dashboard/` returns a personalized, read-only overview for the
authenticated user. Authentication uses the HTTP-only cookie JWT. The safe GET
does not require CSRF.

```json
{
  "success": true,
  "data": {
    "user": { "id": "user-uuid", "display_name": "Majid" },
    "stats": {
      "total_groups": 5,
      "active_groups": 4,
      "operational_groups": 3,
      "my_turn_groups": 2,
      "total_confirmed_payments": 24,
      "total_recorded_spending": "4800.00",
      "total_personally_paid": "1200.00",
      "currency": "INR"
    },
    "groups": [],
    "recent_transactions": [],
    "links": {
      "groups": "/api/v1/groups/",
      "resolve_group": "/api/v1/groups/resolve/"
    }
  },
  "message": "Dashboard retrieved successfully."
}
```

## Scope and statistics

The dashboard is derived only from groups where the authenticated user has an
active membership. Archived and operationally blocked groups remain visible
and contribute historical statistics. Exited-only groups and groups belonging
to other users contribute nothing.

`total_groups` counts the complete authorized group scope. `active_groups`
counts groups whose lifecycle status is active. `operational_groups` and
`my_turn_groups` use the existing group listing and rotation-integrity
projection; archived, blocked, uninitialized, and corrupt rotations do not
count as operational or as the user's turn. `total_recorded_spending` is the
sum of confirmed payment amounts, while `total_personally_paid` is the sum of
confirmed payments whose payer is the authenticated user. These are recorded
payment facts, not debt, outstanding balances, or money owed. Monetary values
use Decimal aggregation and are serialized as strings with INR currency.

The statistics cover all authorized groups even though only the ten newest
group summaries are returned. Empty scopes return HTTP 200 with zero counts,
`"0.00"` monetary values, empty arrays, and valid navigation links.

## Groups and transactions

The `groups` array contains at most ten summaries ordered by
`last_activity_at DESC, id DESC`. Each summary reuses the group listing
projection, including member summaries, lifecycle and operational state,
actionable and historical payer fields, persisted rotation order and version,
payment aggregates, timestamps, optional name, and related links.

`recent_transactions` contains at most ten confirmed payments ordered by
`created_at DESC, id DESC`. Payer and participant identity comes from
immutable payment snapshots. Each item includes the group ID and optional group
name, amount, currency, notes, status, confirmation timestamp, participants,
and rotation versions. Idempotency keys and private account fields are never
returned.

Historical snapshot access for exited members remains limited to the existing
transaction-history endpoint. It does not expand dashboard visibility.

When an active member exits, the original group disappears from that user's
dashboard and its payments no longer contribute to that user's dashboard
scope. Remaining active members continue to see the same group with
`operational=false` and `permanently_exited_membership`; historical confirmed
payment totals remain visible, but payment confirmation and current-turn
availability are disabled. The original group identity and rotation history
are not replaced or reset.

## Consistency and errors

Unauthenticated requests return the standard HTTP 401 envelope. Dashboard GETs
do not mutate groups, memberships, rotations, payments, or timestamps, and do
not initialize, repair, or advance rotations. Dashboard reads use PostgreSQL
READ COMMITTED behavior; separate authorized-scope, summary, and transaction
queries may observe different committed states during a concurrent payment
confirmation. Clients should refresh after a successful mutation.
