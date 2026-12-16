# Foody Groups

## Identity and history

A group identity is the canonical, sorted UUID set stored in `Group.group_key`.
The key and original participant set never change. The original participant set
is represented by all `GroupMembership` rows, including rows whose status is
`exited`; membership rows are historical and cannot be deleted or reassigned.

Leaving a group changes only the authenticated user's membership to
`exited` and records `exited_at`. It never rewrites the group key, removes
another participant, resets the first payer, or deletes group/payment history.

After a participant exits, the original group is unavailable for new payment
sessions. A remaining set of participants has a different canonical identity
and can be resolved through `POST /api/v1/groups/resolve/` as a separate group
after automatic first-payer selection. The original group's persisted rotation, member
positions, current-membership reference, version, and first payer remain
unchanged; the exited participant is never skipped or automatically replaced.

The exited user is removed from the authorized group listing, details,
rotation, and dashboard projections, but may retain snapshot-filtered access
to historical payments through the sessions history endpoint. Remaining active
members continue to see the original group as historical but blocked; payment
counts and recorded spending remain unchanged, while operational and
current-turn availability become false.

## Resolution and rotation state

Resolving an existing eligible group returns its saved rotation state. Selection
order does not regenerate the rotation, reset the current payer, increment the
version, or overwrite the first payer. New groups choose the first payer with
`secrets.choice()` from all validated participants and create the group,
memberships, and initial rotation in one transaction. A preview request does not
create a group; the explicit create request does. Repeated create requests
return the persisted group and rotation. The legacy `first_payer_id` request
field is ignored during rollout. Remaining participants create or resume an
independent group identity; no rotation positions or payment obligations are
transferred from the original group.

Active members can retrieve the same persisted state with
`GET /api/v1/groups/{group_id}/rotation/`. The endpoint is read-only, does not
require CSRF for the safe GET, and returns `404` for nonmembers and exited
members. Archived groups remain readable to active members as historical data
but remain unavailable for payment operations.

Payment confirmation and transaction history authorization, including the
restricted history available to exited participants with immutable payment
snapshots, is documented in [`TRANSACTIONS.md`](TRANSACTIONS.md).

## Authorized group listing

`GET /api/v1/groups/` returns a page-number-paginated summary of groups where
the authenticated user still has an active membership. Active, archived,
operationally blocked, and uninitialized groups remain visible to that active
member. Groups where the requester has exited, unrelated groups, and groups
where the requester was never a member are excluded before filtering, counts,
pagination, and serialization.

The default page size is 20 and the maximum is 50. Supported filters are
`status=active|archived` and `operational=true|false`. Results are ordered by
`last_activity_at DESC, id DESC`. Activity is based only on group creation,
confirmed payment creation, membership exit, and the existing archived
timestamp; reads, failed attempts, replays, and pending lifecycle requests do
not count as activity.

Each summary includes optional display-only `name` metadata, original and
active participant counts, member summaries, actionable and historical payer
state, rotation version, confirmed payment count, INR recorded spending,
creation/activity timestamps, and links to the existing rotation and sessions
endpoints. Empty names are represented as `null`; names never participate in
canonical group identity or rotation state.

## Group details

`GET /api/v1/groups/{group_id}/` returns the authorized read-only details
projection for an active member. It includes the immutable group identity and
name, all historical membership rows with `joined_at`/`exited_at`, the same
persisted rotation projection used by the rotation endpoint, aggregate
confirmed-payment statistics, and the five newest confirmed transactions.
Transaction payer and participant data comes from
`PaymentParticipantSnapshot`, so later profile or membership changes cannot
rewrite historical details.

The endpoint is available to active members of active, blocked, uninitialized,
and archived groups. Exited members, nonmembers, and nonexistent groups all
receive the same `404` response; unauthenticated requests receive `401`.
Authorization is applied before the group lookup, related-object loading,
recent-payment limit, and serialization. Results are read-only and use the
existing cookie JWT authentication policy; this safe GET does not require
CSRF.

`available_actions` is descriptive only. Payment confirmation is enabled only
for the current actionable payer in an operational group. Rotation viewing,
history viewing, and leaving are exposed as permitted read/action links for an
active member. Archive and restore are approval-driven actions; execution
requires unanimous approval. A historical details response never grants rotation access, payment
confirmation, or group reactivation to an exited member.

The details response is a single object rather than a paginated collection.
Recent transactions are deterministic newest-first, ordered by `created_at`
and UUID, and capped at five. Full transaction history remains available from
`GET /api/v1/groups/{group_id}/sessions/` under the policy documented in
[`TRANSACTIONS.md`](TRANSACTIONS.md).

Archived or blocked groups expose `operational=false`, a blocked-state reason,
and `null` actionable current/next payers. Historical current-payer data may
remain visible to an active member. Corrupt persisted rotation state is treated
as non-operational without exposing invalid payer data; the existing rotation
detail endpoint retains its established conflict response.

The listing is read-only and uses PostgreSQL read-committed behavior. Its
separate aggregate, rotation, and membership queries may observe different
committed states during a concurrent payment confirmation. Clients should
refresh group data after a successful confirmation.

Frontend endpoint mapping, Redux invalidation, cookie JWT/CSRF handling, and
archive/restore/exit UI workflows are maintained in
[`FRONTEND_INTEGRATION.md`](FRONTEND_INTEGRATION.md).

Rotation data distinguishes historical state from operational eligibility. A
persisted current-membership reference may point to a member who later exited,
but the group is then blocked for payment-session and advancement operations.
That historical payer is not an actionable next payer.

## Lifecycle states

| State | Meaning |
| --- | --- |
| `active` | The group is open and has no permanently exited membership. |
| `archived` | The group is historical and requires explicit restoration before reuse. |
| `permanently_exited` | The authenticated user's membership has ended permanently. |
| `UNANIMOUS_APPROVAL_REQUIRED` | Archive/restore execution waits for every captured active member to approve. |

The resolution endpoint never silently restores an archived group. It returns
`409 ARCHIVED_REQUIRES_RESTORATION`. It also returns a lifecycle conflict when
any selected historical membership has permanently exited.

Rotation advancement uses the compatible lock order `Group -> GroupRotation ->
GroupMembership -> RotationMember`. A membership exit locks the group before
the membership, so exit and advancement serialize without rewriting rotation
history. If advancement commits first, its new version/current membership is
preserved and the subsequent exit blocks the group. If exit commits first,
advancement fails without changing the rotation.

## Archived historical state

Archive, restore, leave, and approval-request endpoints are not part of the
current product surface. Existing archived groups, exited memberships, and
their lifecycle records remain readable where the existing group, rotation,
and payment authorization rules allow it. No migration deletes or rewrites
those historical rows.

## Lifecycle request model foundation

`GroupLifecycleRequest` and `GroupLifecycleApproval` provide the persisted
foundation for a later archive/restore approval service. Requests use UUID
identity, protect their group and initiating membership with `PROTECT`, allow
only one pending request per group, expire through an explicit `expires_at`,
and preserve terminal resolution and execution timestamps. Approval rows
capture the membership UUID, user UUID, and display name at request creation;
later profile changes do not rewrite those snapshots.

Lifecycle records cannot be deleted, bulk-updated, or changed through Django
admin. Immutable identity fields remain protected while the lifecycle request service
may transition a pending request or pending approval through its model `save`
path. Terminal records cannot be silently rewritten. Raw SQL and privileged
database access remain outside these application-level protections.

Database constraints enforce valid enum values, pending-request uniqueness,
timestamp ordering, terminal timestamp requirements, and unique request/
membership approvals. Cross-table rules—requesting membership ownership,
approval membership ownership, snapshot identity, active-member capture, and
ensuring the initiator is included in the captured approval set—must be
validated by the lifecycle request service because ordinary Django
`CheckConstraint` expressions cannot safely enforce them across tables.

The migration adds a request history index by group and creation time, a
partial pending-expiration index for expiry processing, and an approval
request/decision index. The migration itself does not provide lifecycle
execution, approval submission, scheduling, or archive/restore transitions;
those behaviors are provided by the lifecycle services and APIs described
below.

## Lifecycle request creation and expiration services

Phase 9.6.2 adds internal, non-HTTP services for creating and expiring
archive/restore requests. `create_lifecycle_request` accepts a group UUID,
requesting user, and `archive` or `restore` operation. It returns a structured
result identifying whether a new request was created or an existing same-
operation pending request was reused; a different pending operation is a
stable conflict. It never archives, restores, changes rotation state, changes
payments, or enables a public endpoint.

Creation is transactional and serializes on the parent group before taking
the pending request, membership, and approval locks in that order:
`Group -> GroupLifecycleRequest -> GroupMembership -> GroupLifecycleApproval`.
The caller must be an active member. Archive requests require an active group;
restore requests require an archived group and are rejected if any historical
membership is permanently exited. At least two active memberships are required
for a request. Every active membership receives exactly one approval row with
its immutable user and display-name snapshot; the initiating membership is
approved immediately and all other approvals begin pending. The group and
all operational records remain unchanged until a later phase defines and
executes the unanimous approval policy.

Requests expire after 24 hours. Expiration is evaluated at
`expires_at <= timezone.now()`, locks the group before the request, rechecks
that the request is still pending, and records `expired`, `resolved_at`, and
the stable `expired` reason. Repeating expiration is safe and leaves terminal
requests unchanged. Request creation also expires one stale pending request
before creating its replacement in the same transaction. Approval rows,
rotations, memberships, and payments are never deleted or rewritten by
expiration.

Phase 9.6.3 adds internal approval resolution and execution services, and
Phase 9.6.4 exposes those services through authenticated lifecycle endpoints.
An active member whose
membership was captured in the request may submit one approval. Repeating the
same approval is idempotent; a different prior decision cannot be overwritten.
Approval decisions are evaluated against the immutable membership snapshot,
not only an approval count. Partial approval leaves the group and request
unchanged apart from the recorded approval.

Any eligible captured member may reject a pending request. Rejection records
that member's decision, marks the request `rejected`, and preserves every
approval row. The original initiator alone may voluntarily cancel a pending
request. Rejection and cancellation never change group, rotation, or payment
state, and repeated identical terminal requests are idempotent. Expired,
rejected, cancelled, and executed requests cannot accept new decisions or be
reopened.

When every captured membership is still active, the current active-membership
set exactly matches the approval snapshot, every approval is `approved`, the
request is pending and unexpired, and the requested lifecycle state remains
valid, the final approval and transition execute in one transaction. Archive
execution changes only the group to `archived` and records `archived_at`;
restore execution requires an archived group with no exited membership, at
least two active memberships, and a valid persisted rotation, then clears
`archived_at`. Neither operation resets, advances, rebuilds, or transfers the
rotation, and neither changes payments or participant snapshots.

The transition is marked `executed` with resolution and execution timestamps
only after the group update succeeds. Any execution failure rolls back the
final approval, group transition, and request terminal update together. The
group-first lock order remains `Group -> GroupLifecycleRequest ->
GroupMembership -> GroupLifecycleApproval`; rotation rows used for restore
integrity are locked only after the lifecycle graph. Membership exit acquires
the same group and pending-request locks, exits the membership, and cancels a
live pending request atomically with reason `membership_exit` (or expires an
already stale request). This prevents approval, execution, payment
confirmation, expiration, and exit races from producing partial transitions.

Single-active-member requests are not created, so Phase 9.6.3 never leaves an
unresolvable approval request. Approval submission, rejection, cancellation,
expiration, and execution remain internal services only; public lifecycle API
work is outside this phase.
