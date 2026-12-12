from rest_framework import serializers


class RotationPayerSerializer(serializers.Serializer):
    membership_id = serializers.UUIDField(allow_null=True)
    user_id = serializers.UUIDField()
    display_name = serializers.CharField()
    profile_image = serializers.ImageField(allow_null=True, required=False)
    membership_status = serializers.CharField()


class RotationMemberDetailSerializer(serializers.Serializer):
    membership_id = serializers.UUIDField()
    user_id = serializers.UUIDField()
    display_name = serializers.CharField()
    profile_image = serializers.ImageField(allow_null=True, required=False)
    position = serializers.IntegerField(min_value=0)
    membership_status = serializers.CharField()


class RotationStateDataSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    version = serializers.IntegerField(min_value=1)
    current_membership_id = serializers.UUIDField()
    current_payer_id = serializers.UUIDField()
    initialized_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()
    members = RotationMemberDetailSerializer(many=True)
    operational = serializers.BooleanField()
    operational_blocked_reason = serializers.CharField(allow_null=True)
    first_payer = RotationPayerSerializer(allow_null=True)
    historical_current_payer = RotationPayerSerializer()
    operational_current_payer = RotationPayerSerializer(allow_null=True)
    next_payer = RotationPayerSerializer(allow_null=True)


class RotationStateDetailSerializer(serializers.Serializer):
    status = serializers.CharField()
    initialized = serializers.BooleanField()
    data = RotationStateDataSerializer(allow_null=True)


class GroupRotationDetailDataSerializer(serializers.Serializer):
    group_id = serializers.UUIDField()
    lifecycle_status = serializers.CharField()
    first_payer = RotationPayerSerializer(allow_null=True)
    rotation = RotationStateDetailSerializer()


class GroupRotationDetailResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = GroupRotationDetailDataSerializer()
    message = serializers.CharField()
