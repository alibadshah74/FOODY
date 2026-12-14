from decimal import Decimal

from django.db.models import Prefetch, Q

from apps.accounts.image_processing import profile_image_url
from apps.friendships.models import Friendship
from apps.groups.models import GroupMembership
from apps.groups.services import (
    build_group_action_availability,
    build_group_listing_summary,
    get_group_listing_queryset,
)
from apps.transactions.models import Payment, PaymentParticipantSnapshot
from apps.transactions.services import payment_details_data


DASHBOARD_GROUP_LIMIT = 10
DASHBOARD_TRANSACTION_LIMIT = 10
ZERO_AMOUNT = Decimal('0.00')


def get_dashboard_group_queryset(user):
    """Return the complete authorized dashboard group scope."""

    return get_group_listing_queryset(
        user,
        include_personal_paid=True,
    )


def get_dashboard_payment_queryset(user, *, limit=DASHBOARD_TRANSACTION_LIMIT):
    """Return bounded confirmed payments for the user's active group scope."""

    if not isinstance(limit, int) or limit < 1:
        raise ValueError('limit must be a positive integer.')

    return (
        Payment.objects
        .filter(
            status=Payment.Status.CONFIRMED,
            group__memberships__user_id=user.pk,
            group__memberships__status=GroupMembership.Status.ACTIVE,
        )
        .select_related('group')
        .prefetch_related(
            Prefetch(
                'participant_snapshots',
                queryset=(
                    PaymentParticipantSnapshot.objects
                    .select_related('membership__user')
                    .only(
                        'id',
                        'payment_id',
                        'membership_id',
                        'user_id_snapshot',
                        'display_name_snapshot',
                        'rotation_position',
                        'membership__user__id',
                        'membership__user__profile_image',
                    )
                    .order_by('rotation_position', 'id')
                ),
            ),
        )
        .order_by('-created_at', '-id')
        .distinct()[:limit]
    )


def _money(value):
    return value if value is not None else ZERO_AMOUNT


def _build_statistics(groups, summaries, user):
    total_recorded_spending = ZERO_AMOUNT
    total_personally_paid = ZERO_AMOUNT
    total_confirmed_payments = 0
    active_groups = 0
    operational_groups = 0
    my_turn_groups = 0

    for group, summary in zip(groups, summaries, strict=True):
        if group.status == group.Status.ACTIVE:
            active_groups += 1
        if summary['operational']:
            operational_groups += 1
            current_payer = summary['current_payer']
            if current_payer and str(current_payer['user_id']) == str(user.pk):
                my_turn_groups += 1
        total_confirmed_payments += summary['confirmed_payment_count']
        total_recorded_spending += _money(summary['total_recorded_spending'])
        total_personally_paid += _money(getattr(group, 'total_personally_paid', ZERO_AMOUNT))

    return {
        'total_groups': len(groups),
        'active_groups': active_groups,
        'operational_groups': operational_groups,
        'my_turn_groups': my_turn_groups,
        'total_confirmed_payments': total_confirmed_payments,
        'total_recorded_spending': total_recorded_spending,
        'total_personally_paid': total_personally_paid,
        'currency': 'INR',
    }


def _transaction_data(payment):
    snapshots = tuple(payment.participant_snapshots.all())
    data = payment_details_data(payment, snapshots)
    data['group_name'] = payment.group.name
    return data


def _dashboard_group_summary(group, user, request=None):
    summary = build_group_listing_summary(group, request)
    summary['available_actions'] = build_group_action_availability(summary, user.pk)
    return summary


def build_dashboard_projection(user, request=None):
    """Build the complete personalized dashboard read projection.

    The complete authorized group scope is used for statistics and reused for
    the first ten dashboard summaries. The payment queryset independently
    limits recent history.
    """

    scope_groups = list(get_dashboard_group_queryset(user))
    scope_summaries = [
        build_group_listing_summary(group, request)
        for group in scope_groups
    ]

    # The full authorized scope is already materialized for statistics. Reuse
    # that ordered result instead of executing the expensive group projection
    # query a second time for the dashboard cards.
    summary_groups = scope_groups[:DASHBOARD_GROUP_LIMIT]
    summary_data = [
        _dashboard_group_summary(group, user, request)
        for group in summary_groups
    ]

    recent_transactions = [
        _transaction_data(payment)
        for payment in get_dashboard_payment_queryset(user)
    ]
    friends_count = Friendship.objects.filter(
        status=Friendship.Status.ACCEPTED,
    ).filter(
        Q(sender_id=user.pk) | Q(receiver_id=user.pk),
    ).count()

    return {
        'user': {
            'id': user.pk,
            'display_name': user.name,
            'profile_image': profile_image_url(user),
        },
        'stats': {
            **_build_statistics(scope_groups, scope_summaries, user),
            'friends_count': friends_count,
        },
        'groups': summary_data,
        'recent_transactions': recent_transactions,
        'links': {
            'groups': '/api/v1/groups/',
            'resolve_group': '/api/v1/groups/resolve/',
        },
    }
