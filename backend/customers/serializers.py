"""Serializers for Customer API."""

from rest_framework import serializers

from customers.models import Customer


class CustomerSerializer(serializers.ModelSerializer):
    """Serializer for creating, viewing, and updating dealership customers."""

    dealership_id = serializers.UUIDField(required=False, write_only=True)

    class Meta:
        model = Customer
        fields = (
            "id",
            "dealership",
            "dealership_id",
            "full_name",
            "phone",
            "email",
            "preferred_language",
            "city",
            "metadata",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "dealership", "created_at", "updated_at")
