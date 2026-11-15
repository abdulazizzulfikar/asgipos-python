from rest_framework import serializers

from apps.core.enumfields import EnumField

from .models import Business, CheckoutFlow, CommissionBase


class BusinessSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="uuid", read_only=True)
    category = serializers.SlugRelatedField(slug_field="name", read_only=True)
    checkout_flow = EnumField(CheckoutFlow, required=False)
    commission_base = EnumField(CommissionBase, required=False)

    class Meta:
        model = Business
        fields = [
            "id", "slug", "name", "display_name", "description", "email", "phone",
            "address_line_1", "address_line_2", "address_line_3", "category",
            "checkout_flow", "commission_base",
        ]
        read_only_fields = ["id", "slug", "category"]
