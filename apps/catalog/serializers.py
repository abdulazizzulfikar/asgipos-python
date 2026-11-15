from rest_framework import serializers

from apps.core.enumfields import EnumField
from apps.core.serializers import PublicUUIDRelatedField, UUIDModelSerializer

from .models import CatalogItem, ItemType, PackageComponent, RedemptionMode


class CatalogItemSerializer(UUIDModelSerializer):
    type = EnumField(ItemType)
    redemption_mode = EnumField(RedemptionMode, required=False, allow_null=True)

    class Meta:
        model = CatalogItem
        fields = [
            "id", "type", "name", "price", "is_active", "sku", "track_stock",
            "unit", "min_stock", "duration_minutes", "redemption_mode",
        ]

    def validate(self, attrs):
        item_type = attrs.get("type", getattr(self.instance, "type", None))
        if item_type == ItemType.PACKAGE and not attrs.get(
            "redemption_mode", getattr(self.instance, "redemption_mode", None)
        ):
            raise serializers.ValidationError(
                {"redemption_mode": "required for type=package"}
            )
        return attrs


class PackageComponentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="uuid", read_only=True)
    component_item_id = PublicUUIDRelatedField(
        source="component_item", slug_field="uuid", queryset=CatalogItem.objects.all()
    )
    type = EnumField(ItemType)

    class Meta:
        model = PackageComponent
        fields = ["id", "component_item_id", "type", "quantity"]

    def validate(self, attrs):
        component = attrs.get("component_item") or getattr(self.instance, "component_item", None)
        item_type = attrs.get("type") or getattr(self.instance, "type", None)
        if component and component.type != item_type:
            raise serializers.ValidationError("component_item's type does not match `type`")
        if component and component.type == ItemType.PACKAGE:
            raise serializers.ValidationError("a package cannot contain another package")
        return attrs
