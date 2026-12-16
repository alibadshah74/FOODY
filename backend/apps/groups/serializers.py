from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.rotations.serializers import RotationStateDetailSerializer
from apps.transactions.serializers import PaymentHistoryItemSerializer

from .models import Group


User = get_user_model()


class GroupResolutionRequestSerializer(serializers.Serializer):
    participant_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=True,
        allow_empty=False,
    )
    create = serializers.BooleanField(
        required=False,
        default=False,
        help_text='Set true to create a new group and persist its random first payer and rotation.',
    )
    name = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        max_length=100,
        trim_whitespace=True,
    )


class GroupParticipantSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ('id', 'name', 'profile_image')
        read_only_fields = fields


class GroupRotationSerializer(serializers.Serializer):
    status = serializers.CharField()
    initialized = serializers.BooleanField()
    data = serializers.JSONField(allow_null=True)


class GroupResolutionDataSerializer(serializers.Serializer):
    group_id = serializers.UUIDField(allow_null=True)
    name = serializers.CharField(allow_null=True)
    participants = GroupParticipantSerializer(many=True)
    first_payer = GroupParticipantSerializer(allow_null=True)
    lifecycle_status = serializers.ChoiceField(
        choices=Group.Status.choices,
        allow_null=True,
    )
    resolution_status = serializers.CharField()
    rotation = GroupRotationSerializer()


class GroupResolutionResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = GroupResolutionDataSerializer()
    message = serializers.CharField()


class GroupMembershipExitSerializer(serializers.Serializer):
    group_id = serializers.UUIDField()
    membership_id = serializers.UUIDField()
    user_id = serializers.UUIDField()
    status = serializers.CharField()
    joined_at = serializers.DateTimeField()
    exited_at = serializers.DateTimeField(allow_null=True)


class GroupMembershipExitResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = GroupMembershipExitSerializer()
    message = serializers.CharField()


class GroupMemberSummarySerializer(serializers.Serializer):
    membership_id = serializers.UUIDField()
    user_id = serializers.UUIDField()
    display_name = serializers.CharField()
    profile_image = serializers.URLField(allow_null=True, required=False)
    membership_status = serializers.CharField()


class GroupPayerSummarySerializer(serializers.Serializer):
    membership_id = serializers.UUIDField()
    user_id = serializers.UUIDField()
    display_name = serializers.CharField()
    profile_image = serializers.URLField(allow_null=True, required=False)
    membership_status = serializers.CharField(required=False)


class GroupSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField(allow_null=True)
    lifecycle_status = serializers.ChoiceField(choices=Group.Status.choices)
    operational = serializers.BooleanField()
    operational_blocked_reason = serializers.CharField(allow_null=True)
    participant_count = serializers.IntegerField(min_value=0)
    active_participant_count = serializers.IntegerField(min_value=0)
    members = GroupMemberSummarySerializer(many=True)
    current_payer = GroupPayerSummarySerializer(allow_null=True)
    next_payer = GroupPayerSummarySerializer(allow_null=True)
    historical_current_payer = GroupPayerSummarySerializer(allow_null=True)
    rotation_version = serializers.IntegerField(allow_null=True, min_value=1)
    rotation = RotationStateDetailSerializer()
    confirmed_payment_count = serializers.IntegerField(min_value=0)
    total_recorded_spending = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )
    currency = serializers.CharField()
    created_at = serializers.DateTimeField()
    last_activity_at = serializers.DateTimeField()
    links = serializers.DictField(child=serializers.CharField())


class GroupListPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = GroupSummarySerializer(many=True)


class GroupListResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = GroupListPageSerializer()
    message = serializers.CharField()


class GroupMemberDetailSerializer(GroupMemberSummarySerializer):
    joined_at = serializers.DateTimeField()
    exited_at = serializers.DateTimeField(allow_null=True)


class GroupStatisticsSerializer(serializers.Serializer):
    confirmed_payment_count = serializers.IntegerField(min_value=0)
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


class GroupActionAvailabilitySerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    reason = serializers.CharField(allow_null=True)


class GroupAvailableActionsSerializer(serializers.Serializer):
    confirm_payment = GroupActionAvailabilitySerializer()
    view_rotation = GroupActionAvailabilitySerializer()
    view_transaction_history = GroupActionAvailabilitySerializer()
    leave_group = GroupActionAvailabilitySerializer()
    archive_group = GroupActionAvailabilitySerializer()
    restore_group = GroupActionAvailabilitySerializer()


class GroupDetailsSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField(allow_null=True)
    lifecycle_status = serializers.ChoiceField(choices=Group.Status.choices)
    operational = serializers.BooleanField()
    operational_blocked_reason = serializers.CharField(allow_null=True)
    original_participant_count = serializers.IntegerField(min_value=0)
    active_participant_count = serializers.IntegerField(min_value=0)
    members = GroupMemberDetailSerializer(many=True)
    rotation = RotationStateDetailSerializer()
    statistics = GroupStatisticsSerializer()
    recent_transactions = PaymentHistoryItemSerializer(many=True)
    available_actions = GroupAvailableActionsSerializer()
    created_at = serializers.DateTimeField()
    last_activity_at = serializers.DateTimeField()
    archived_at = serializers.DateTimeField(allow_null=True)
    links = serializers.DictField(child=serializers.CharField())


class GroupDetailsResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = GroupDetailsSerializer()
    message = serializers.CharField()


class LifecycleInitiatorSerializer(serializers.Serializer):
    membership_id = serializers.UUIDField()
    user_id = serializers.UUIDField()
    display_name = serializers.CharField()


class LifecycleApprovalSerializer(serializers.Serializer):
    membership_id = serializers.UUIDField()
    user_id = serializers.UUIDField()
    display_name = serializers.CharField()
    decision = serializers.CharField()
    created_at = serializers.DateTimeField()
    decided_at = serializers.DateTimeField(allow_null=True)


class LifecycleActionAvailabilitySerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    reason = serializers.CharField(allow_null=True)


class LifecycleAvailableActionsSerializer(serializers.Serializer):
    approve = LifecycleActionAvailabilitySerializer()
    reject = LifecycleActionAvailabilitySerializer()
    cancel = LifecycleActionAvailabilitySerializer()


class LifecycleRequestSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    group_id = serializers.UUIDField()
    operation = serializers.CharField()
    status = serializers.CharField()
    initiator = LifecycleInitiatorSerializer(allow_null=True)
    required_approvals = serializers.IntegerField(min_value=0)
    received_approvals = serializers.IntegerField(min_value=0)
    approvals = LifecycleApprovalSerializer(many=True)
    authenticated_user_decision = serializers.CharField(allow_null=True)
    created_at = serializers.DateTimeField()
    expires_at = serializers.DateTimeField()
    resolved_at = serializers.DateTimeField(allow_null=True)
    resolution_reason = serializers.CharField(allow_null=True)
    available_actions = LifecycleAvailableActionsSerializer()
    resulting_group_lifecycle_status = serializers.CharField()


class LifecycleRequestPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = LifecycleRequestSerializer(many=True)


class LifecycleRequestResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = LifecycleRequestSerializer()
    message = serializers.CharField()


class LifecycleRequestListResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = LifecycleRequestPageSerializer()
    message = serializers.CharField()
