"""OpenAPI response schemas for shared infrastructure endpoints."""

from rest_framework import serializers


class ErrorResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    error = serializers.DictField()


class HealthDataSerializer(serializers.Serializer):
    status = serializers.CharField()


class HealthResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = HealthDataSerializer()
    message = serializers.CharField()


class ReadinessChecksSerializer(serializers.Serializer):
    database = serializers.CharField()


class ReadinessDataSerializer(serializers.Serializer):
    status = serializers.CharField()
    checks = ReadinessChecksSerializer()


class ReadinessResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    data = ReadinessDataSerializer()
    message = serializers.CharField()
