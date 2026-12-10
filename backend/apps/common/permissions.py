"""Reusable object-level permissions shared by API applications."""

from rest_framework.permissions import BasePermission


class IsOwner(BasePermission):
    """Allow access only when the authenticated user owns the object.

    Supported ownership conventions are ``owner``/``owner_id`` and
    ``user``/``user_id``. Endpoints should still filter querysets by the
    authenticated user; this permission protects the object-level fallback.
    """

    message = 'You do not have permission to access this object.'

    def has_object_permission(self, request, view, obj):
        owner = getattr(obj, 'owner', None)
        if owner is None:
            owner = getattr(obj, 'user', None)
        if owner is not None:
            return owner == request.user

        owner_id = getattr(obj, 'owner_id', None)
        if owner_id is None:
            owner_id = getattr(obj, 'user_id', None)
        return owner_id == request.user.pk
