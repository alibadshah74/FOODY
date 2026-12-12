"""API serializers for payment confirmation."""

from collections.abc import Mapping

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .services import normalize_payment_request


class PaymentConfirmationRequestSerializer(serializers.Serializer):
    """Validate the public request while preserving the service's strict types."""

    amount = serializers.CharField(
        help_text='INR amount from 0.01 through 10000.00, with at most two decimals.',
    )
    notes = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        max_length=500,
        help_text='Optional notes, normalized for storage and limited to 500 characters.',
    )
    idempotency_key = serializers.CharField(
        max_length=128,
        min_length=1,
        help_text='Unique request token using ASCII letters, digits, dots, underscores, hyphens, or tildes.',
    )
    expected_rotation_version = serializers.IntegerField(
        min_value=1,
        help_text='Persisted rotation version expected by this confirmation.',
    )

    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            raise serializers.ValidationError(
                {'non_field_errors': ['Payment request must be an object.']}
            )
        try:
            normalized = normalize_payment_request(data)
        except DjangoValidationError as exc:
            details = getattr(exc, 'message_dict', None)
            if details is None:
                details = {'non_field_errors': exc.messages}
            raise serializers.ValidationError(details) from exc
        return {'normalized_request': normalized}


class PaymentParticipantSnapshotSerializer(serializers.Serializer):
    membership_id = serializers.UUIDField()
    user_id = serializers.UUIDField()
    display_name = serializers.CharField()
    profile_image = serializers.ImageField(allow_null=True, required=False)
    rotation_position = serializers.IntegerField(min_value=0)


class PaymentPayerSnapshotSerializer(serializers.Serializer):
    membership_id = serializers.UUIDField()
    user_id = serializers.UUIDField()
    display_name = serializers.CharField()
    profile_image = serializers.ImageField(allow_null=True, required=False)


class PaymentDetailsSerializer(serializers.Serializer):
    id = serializers.UUIDField(help_text='Immutable payment UUID.')
    group_id = serializers.UUIDField(help_text='Owning group UUID.')
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )
    currency = serializers.CharField(help_text='Server-assigned payment currency.')
    notes = serializers.CharField(allow_null=True, help_text='Historical payment notes.')
    status = serializers.CharField(help_text='Confirmed payment status.')
    payer = PaymentPayerSnapshotSerializer()
    participants = PaymentParticipantSnapshotSerializer(many=True)
    rotation_version_before = serializers.IntegerField(min_value=1)
    rotation_version_after = serializers.IntegerField(min_value=2)
    created_at = serializers.DateTimeField(help_text='Server-assigned confirmation timestamp.')


class PaymentConfirmationDataSerializer(PaymentDetailsSerializer):
    replayed = serializers.BooleanField()


class PaymentHistoryItemSerializer(PaymentDetailsSerializer):
    pass


class PaymentConfirmationResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = PaymentConfirmationDataSerializer()
    message = serializers.CharField()


class PaymentHistoryPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = PaymentHistoryItemSerializer(many=True)


class PaymentHistoryResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = PaymentHistoryPageSerializer()
    message = serializers.CharField()
