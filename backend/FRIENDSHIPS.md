# Foody Friendship API

Phase 5 provides user discovery, friend requests, request decisions, accepted-friend listings, removal, and read-only group participant eligibility.

## Authentication and privacy

All friendship endpoints require the authenticated user's `foody_access` HTTP-only cookie. Cookie-authenticated `POST` and `DELETE` requests also require the CSRF token returned by `GET /api/v1/accounts/csrf/` in the `X-CSRFToken` header.

Search and listing responses expose only `id`, `name`, and `profile_image` for public profiles. They never expose email addresses, passwords, tokens, permission flags, or account timestamps.

## Workflow

1. Search active users with `GET /api/v1/users/search/?q=<term>`.
2. Send a request with `POST /api/v1/friend-requests/` and `{ "receiver_id": "<uuid>" }`.
3. The original receiver accepts or rejects the pending request with `/friend-requests/<id>/accept/` or `/friend-requests/<id>/reject/`.
4. Accepted relationships appear for both participants in `GET /api/v1/friends/`.
5. Either participant can remove an accepted relationship with `DELETE /api/v1/friends/<id>/`.
6. After removal, either user can send a new request. A previously rejected relationship is also reusable and transitions back to `PENDING` when requested again.

The only valid status transitions are:

| Current status | Operation | Result |
| --- | --- | --- |
| — | Send request | `PENDING` |
| `PENDING` | Receiver accepts | `ACCEPTED` |
| `PENDING` | Receiver rejects | `REJECTED` |
| `ACCEPTED` | Either participant removes | Relationship row deleted |
| `REJECTED` | New request | `PENDING` on the existing row |

Repeated decisions, duplicate pending requests, reverse pending requests, and requests between accepted friends are rejected.

## API contracts

All successful responses use the standard envelope:

```json
{
  "success": true,
  "data": {},
  "message": "..."
}
```

| Endpoint | Success | Contract |
| --- | --- | --- |
| `GET /api/v1/users/search/?q=<term>` | `200` | Paginated active public profiles. Query length is at least two characters; the current user is excluded. |
| `POST /api/v1/friend-requests/` | `201` | Creates a pending request. Returns `200` when reviving a rejected relationship. |
| `GET /api/v1/friend-requests/?direction=received` | `200` | Paginated incoming `PENDING` requests. |
| `GET /api/v1/friend-requests/?direction=sent` | `200` | Paginated outgoing `PENDING` requests. |
| `POST /api/v1/friend-requests/<id>/accept/` | `200` | Receiver-only transition to `ACCEPTED`. |
| `POST /api/v1/friend-requests/<id>/reject/` | `200` | Receiver-only transition to `REJECTED`. |
| `GET /api/v1/friends/` | `200` | Paginated accepted friends in either relationship direction. |
| `DELETE /api/v1/friends/<id>/` | `200` | Participant-only removal of an accepted relationship. |

List responses put pagination under `data`:

```json
{
  "success": true,
  "data": {
    "count": 1,
    "next": null,
    "previous": null,
    "results": [
      {
        "id": "friendship-uuid",
        "other_user": {
          "id": "user-uuid",
          "name": "Public Name",
          "profile_image": null
        },
        "status": "accepted",
        "created_at": "2026-12-09T12:00:00Z",
        "updated_at": "2026-12-09T12:00:00Z"
      }
    ]
  },
  "message": "..."
}
```

## Error cases

Errors use the standard envelope with `success: false` and an `error` object.

| Status | Meaning |
| --- | --- |
| `400` | Invalid UUID/query/body, missing direction, inactive receiver, or self-request. |
| `401` | Missing, invalid, expired, or inactive authentication. |
| `403` | Missing CSRF token or an authenticated user who is not allowed to act on the relationship. |
| `404` | Friendship/request ID does not exist. |
| `409` | Duplicate relationship, already accepted friendship, repeated decision, or invalid removal state. |
| `429` | Friend-request send throttle exceeded. User search is also throttled. |

## Integrity and eligibility guarantees

The friendship table uses a UUID primary key, a self-link check constraint, and a database unique expression over the unordered sender/receiver pair. This prevents reverse duplicates even under concurrent inserts. Friend-request creation and status decisions use atomic transactions; row locks serialize decisions and the database constraint is the final concurrent-insert guard.

`apps.friendships.services.are_accepted_friends()` checks accepted relationships in either direction. `apps.groups.services.get_eligible_group_participants(user)` returns a lazy queryset containing only active, accepted friends and excludes the authenticated user. It does not create or modify group membership, rotation, or historical payment records.

Friendship list queries use `select_related('sender', 'receiver')`, deterministic `-created_at, -id` ordering, and the sender/status and receiver/status indexes defined on the model.

