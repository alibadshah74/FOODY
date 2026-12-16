# Foody rotations

Phase 7.2 added the normalized, historical database foundation for payment
rotations. Phases 7.3–7.5 added initialization, backfill, advancement, and
lifecycle integration. Phase 7.6 adds a read-only, member-authorized rotation
retrieval API. Payment confirmation and public rotation mutation remain
deferred.

## Models

`GroupRotation` is a one-to-one historical record for a `Group`:

- `id` is a UUID primary key.
- `group` is protected and uniquely identifies the owning group.
- `current_membership` is a protected reference to the historical current
  membership. The derived current payer is `current_membership.user`; there is
  no duplicate user foreign key.
- `version` starts at `1` and has a database check requiring `version >= 1`.
- `initialized_at` is set once and is immutable through the model save path.
- `updated_at` records later supported changes.

`RotationMember` stores one permanent queue position per original
`GroupMembership`:

- `id` is a UUID primary key.
- `rotation` and `membership` are protected foreign keys.
- `position` is nonnegative and ordered by `(position, id)`.
- `(rotation, membership)` and `(rotation, position)` are database-unique.
- `created_at` records the historical row creation time.

Cross-table membership ownership is validated by `clean()` and by the model
save paths: a current membership and every rotation member must belong to the
same group as the rotation. Database constraints handle the same-table
invariants and remain the final protection against duplicate or invalid rows.

The models prevent reassignment of rotation identity, membership identity, and
historical positions. Supported `delete()` calls are rejected, and protected
foreign keys prevent dependent historical data from being removed through
related-object deletion. Rotation members remain present when their group
membership later becomes `exited`.

## First payer and lifecycle history

`Group.first_payer` remains nullable for legacy and uninitialized groups. No
first payer is invented by this migration. Once a `GroupRotation` exists, the
Group model rejects changes to the stored first payer through its supported
save path; the Group admin also exposes it as read-only. New group creation and
initializes a valid saved first payer without changing the existing response
envelope or lifecycle semantics. For newly created groups, the creation service
chooses that payer uniformly from all validated participants with
`secrets.choice()` inside the group-creation transaction. A canonical-key race
loser returns the winner's persisted payer and rotation. Existing groups and
legacy rows are never rerandomized.

An archived group may have a historical rotation snapshot without being
activated. Permanent membership exit does not rewrite rotation members or the
current-membership reference, including when that reference points to an
exited member. Operational eligibility and complete-queue validation are
deferred to the atomic initialization and advancement services.

## Initialization

`initialize_group_rotation(group)` locks and validates one group before doing
any writes. It requires at least two original memberships, a canonical group
key matching those memberships, a saved first payer, and an active first-payer
membership. It creates one `GroupRotation` and one `RotationMember` per
original membership in one transaction. Position zero is the saved first
payer; all remaining users are sorted by their canonical UUID strings.

The service is idempotent. A valid existing rotation is returned unchanged;
its current membership, version, first payer, and historical positions are not
reset. Existing invalid rotations are reported as integrity failures rather
than repaired. New group creation calls the service inside the same atomic
transaction as group membership creation, so initialization failure rolls the
whole group creation back. Active group resolution initializes a valid legacy
group using its saved first payer; missing or inconsistent legacy data remains
uninitialized without inventing a payer.

## Existing-group backfill

Run the repeatable command only after explicitly reviewing the target database:

```powershell
python manage.py backfill_rotations --dry-run
python manage.py backfill_rotations --batch-size 100
```

The command processes groups in bounded iterator batches and uses a separate
atomic, row-locked initialization transaction per group. It initializes valid
active groups and archived historical snapshots, skips missing/invalid first
payers and exited memberships, and reports inconsistent existing rotations as
integrity failures. It never changes group identity or membership history,
creates payment records, advances a rotation, or activates an archived group.
Dry-run performs the same validation and locking but creates no records. The
command emits a JSON summary containing inspected, initialized, already
initialized, archived, skipped, and integrity-failure counts plus reason
counts.

## Circular advancement

The internal `advance_rotation(group_id, expected_version,
expected_current_membership_id)` service advances exactly one persisted queue
position. It locks rows in this order:

`Group -> GroupRotation -> GroupMembership -> RotationMember`

It rejects archived or permanently exited groups, uninitialized or corrupt
rotations, inactive current memberships, fewer than two active memberships,
stale versions, and mismatched expected current memberships. It then finds the
current member's position, wraps to position zero after the final member, sets
`current_membership` to the next member, increments `version` once, and updates
`updated_at`. Rotation members and their positions are never rewritten.

`get_next_membership(group)` and `get_next_rotation_member(group)` perform the
same integrity and operational checks without changing database state. They
read the persisted order and never skip an exited member; a group with any
permanent exit is unavailable instead.

Version validation is optimistic concurrency protection in addition to row
locks. Two operations using the same expected version cannot both succeed:
the winner commits version `n + 1`, and the loser receives a stale-version
failure without retrying against the latest state. This is not payment
idempotency; Phase 8 must supply that separately.

The advancement service uses `transaction.atomic()` as a savepoint when called
inside an outer transaction. It does not independently commit, so Phase 8 can
authenticate and authorize the designated payer, validate and deduplicate the
payment, persist the payment record, invoke advancement with the locked
expected version/current membership, and commit payment plus rotation together.
Any exception rolls back the rotation update and the surrounding payment
transaction.

## Read-only rotation API

`GET /api/v1/groups/{group_id}/rotation/` requires the HTTP-only JWT cookie and
an active membership in the requested group. Safe GET requests do not require a
CSRF header. Nonexistent groups, nonmembers, and permanently exited members
receive the same `404` response so a group UUID cannot be used for enumeration.

The response uses the standard Foody success envelope and returns the group
lifecycle, first payer, persisted rotation state, ordered members, historical
current payer, operational current payer, next payer, version, timestamps, and
operational blocking reason. Member data contains only membership ID, user ID,
display name, position, and membership status; private email addresses and
authentication data are never exposed.

An operational response has the existing Phase 7.5 shape with enriched member
and payer data:

```json
{
  "status": "initialized",
  "initialized": true,
  "data": {
    "version": 2,
    "operational": true,
    "historical_current_payer": {"user_id": "...", "display_name": "..."},
    "operational_current_payer": {"user_id": "...", "display_name": "..."},
    "next_payer": {"user_id": "...", "display_name": "..."},
    "members": []
  }
}
```

Blocked groups still return historical state, but set `operational` to `false`
and return `null` for operational current and next payers. Archived groups use
`operational_blocked_reason: "archived_group"`; groups with exited
memberships use `"permanently_exited_membership"`. A missing rotation returns
the established `{ "status": "uninitialized", "initialized": false,
"data": null }` representation and does not initialize anything. Corrupt
persisted rotations return a conflict response without database details.

Retrieval never creates, repairs, advances, or timestamps a rotation. The
endpoint performs authorization before loading sensitive rotation data and
does not expose POST, PUT, PATCH, or DELETE operations. The existing group
resolution endpoint uses the same persisted representation and remains the
only group-creation workflow.

## Migration strategy

`rotations.0001_initial` depends on `groups.0002_group_first_payer_and_membership_uuid`
and creates only the two rotation tables and their constraints. It performs no
data migration, creates no placeholder rotations, changes no group keys or
memberships, and introduces no payment records. Existing Phase 6 groups remain
uninitialized until the backfill command is explicitly run.

## Administrative access and write-path limitations

Both rotation models are registered for read-only administrative visibility.
Administrators cannot add, edit, or delete rotation records there. The model
save and delete protections cover supported application and administrative
model writes. As with other Django model guards, direct `QuerySet.update()`,
`bulk_create()`, raw SQL, and database-owner operations bypass `save()` and
`clean()`; the database constraints still protect same-table invariants, but
cross-table ownership and historical immutability require trusted service
write paths. Initialization and advancement must therefore use explicit model
validation and transactions.

## Approved future policy

- The first payer occupies position `0`.
- Remaining participants are ordered deterministically by UUID.
- Rotation order is immutable after initialization.
- A permanent exit blocks new payment sessions in the original group.
- The remaining participants resolve as a separate group.
- A current payer exit preserves the historical reference and blocks
  advancement.
- A group with fewer than two active members cannot accept new payment
  sessions.
- Archive and restore are approval-driven lifecycle endpoints. They preserve
  the persisted rotation and require unanimous approval; they do not rebuild
  or advance rotation state.

Payment confirmation and future rotation integrations must use expected version
checks and the atomic lock order of:

`Group -> GroupRotation -> GroupMembership -> RotationMember`

Payment confirmation, idempotency, and transaction history are implemented in
the transactions app. Transaction history access does not grant rotation
access or payment-operation permissions; see [`TRANSACTIONS.md`](TRANSACTIONS.md)
for the approved history policy.
