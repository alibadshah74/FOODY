from rest_framework import serializers

from apps.groups.models import Group
from apps.groups.serializers import GroupSummarySerializer
from apps.transactions.serializers import PaymentHistoryItemSerializer


class DashboardUserSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    display_name = serializers.CharField()
    profile_image = serializers.URLField(allow_null=True, required=False)


class DashboardStatisticsSerializer(serializers.Serializer):
    friends_count = serializers.IntegerField(min_value=0)
    total_groups = serializers.IntegerField(min_value=0)
    active_groups = serializers.IntegerField(min_value=0)
    operational_groups = serializers.IntegerField(min_value=0)
    my_turn_groups = serializers.IntegerField(min_value=0)
    total_confirmed_payments = serializers.IntegerField(min_value=0)
    total_recorded_spending = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )
    total_personally_paid = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )
    currency = serializers.CharField()


class DashboardTransactionSerializer(PaymentHistoryItemSerializer):
    group_name = serializers.CharField(allow_null=True)


class DashboardActionAvailabilitySerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    reason = serializers.CharField(allow_null=True)


class DashboardAvailableActionsSerializer(serializers.Serializer):
    confirm_payment = DashboardActionAvailabilitySerializer()
    view_rotation = DashboardActionAvailabilitySerializer()
    view_transaction_history = DashboardActionAvailabilitySerializer()
    leave_group = DashboardActionAvailabilitySerializer()
    archive_group = DashboardActionAvailabilitySerializer()
    restore_group = DashboardActionAvailabilitySerializer()


class DashboardGroupSummarySerializer(GroupSummarySerializer):
    available_actions = DashboardAvailableActionsSerializer()


class DashboardLinksSerializer(serializers.Serializer):
    groups = serializers.CharField()
    resolve_group = serializers.CharField()


class DashboardDataSerializer(serializers.Serializer):
    user = DashboardUserSerializer()
    stats = DashboardStatisticsSerializer()
    groups = DashboardGroupSummarySerializer(many=True)
    recent_transactions = DashboardTransactionSerializer(many=True)
    links = DashboardLinksSerializer()


class DashboardResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = DashboardDataSerializer()
    message = serializers.CharField()
