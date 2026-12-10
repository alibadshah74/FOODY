from django.contrib.auth import get_user_model
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Friendship


User = get_user_model()


class FriendRequestCreateSerializer(serializers.Serializer):
    receiver_id = serializers.UUIDField(required=True)


class FriendRequestResponseSerializer(serializers.ModelSerializer):
    sender_id = serializers.UUIDField(read_only=True)
    receiver_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = Friendship
        fields = (
            'id',
            'sender_id',
            'receiver_id',
            'status',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields


class FriendRequestResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = FriendRequestResponseSerializer()
    message = serializers.CharField()


class PublicFriendProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ('id', 'name', 'profile_image')
        read_only_fields = fields


class FriendshipListItemSerializer(serializers.ModelSerializer):
    other_user = serializers.SerializerMethodField()

    class Meta:
        model = Friendship
        fields = ('id', 'other_user', 'status', 'created_at', 'updated_at')
        read_only_fields = fields

    @extend_schema_field(PublicFriendProfileSerializer)
    def get_other_user(self, friendship):
        current_user_id = self.context['request'].user.pk
        other_user = (
            friendship.receiver
            if friendship.sender_id == current_user_id
            else friendship.sender
        )
        return PublicFriendProfileSerializer(
            other_user,
            context=self.context,
        ).data


class FriendshipListDataSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = FriendshipListItemSerializer(many=True)


class FriendshipListResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = FriendshipListDataSerializer()
    message = serializers.CharField()


class FriendshipActionResponseEnvelopeSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = serializers.JSONField(allow_null=True)
    message = serializers.CharField()


class FriendRequestDirectionSerializer(serializers.Serializer):
    direction = serializers.ChoiceField(choices=('received', 'sent'))
