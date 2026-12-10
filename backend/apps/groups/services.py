"""Read-only group participant eligibility services."""

from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Q

from apps.friendships.models import Friendship


User = get_user_model()


def get_eligible_group_participants(user):
    """Return active users who are accepted friends of ``user``.

    The queryset excludes the authenticated user and does not create or alter
    any group, membership, rotation, or payment records.
    """

    accepted_friendship = Friendship.objects.filter(
        status=Friendship.Status.ACCEPTED,
    ).filter(
        Q(sender_id=user.pk, receiver_id=OuterRef('pk'))
        | Q(sender_id=OuterRef('pk'), receiver_id=user.pk)
    )
    return (
        User.objects.filter(is_active=True)
        .exclude(pk=user.pk)
        .filter(Exists(accepted_friendship))
        .order_by('name', 'id')
    )
