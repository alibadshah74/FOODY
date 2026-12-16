# Foody documentation

## Group creation rule

Group previews are read only. When the user explicitly creates a new group,
the backend selects a first payer uniformly with `secrets.choice()` from every
validated participant, then persists the group, memberships, and initial
rotation in one transaction. The canonical participant set still determines
group identity. Existing combinations return their saved payer and rotation;
retries never reroll them. See the backend [group rules](../backend/GROUPS.md)
and [frontend/API workflow](../backend/FRONTEND_INTEGRATION.md).

## API examples

The [Postman collection](postman/foody-auth-profile.postman_collection.json)
contains a participant preview and a `create: true` example for a new group.
