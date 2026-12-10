"""Reusable friendship relationship queries."""

from django.db.models import Q

from .models import Friendship


def are_accepted_friends(user, other_user):
    """Return whether two users have an accepted friendship in either direction."""

    user_id = getattr(user, 'pk', user)
    other_user_id = getattr(other_user, 'pk', other_user)
    if user_id is None or other_user_id is None or user_id == other_user_id:
        return False

    return Friendship.objects.filter(
        status=Friendship.Status.ACCEPTED,
    ).filter(
        Q(sender_id=user_id, receiver_id=other_user_id)
        | Q(sender_id=other_user_id, receiver_id=user_id)
    ).exists()


def is_accepted_friend(user, other_user):
    """Compatibility alias for callers that prefer a singular predicate name."""

    return are_accepted_friends(user, other_user)
