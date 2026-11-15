from rest_framework import serializers

from apps.core.enumfields import EnumField
from apps.core.serializers import PublicUUIDRelatedField

from .models import MovementType, OutletStock, StockMovement


class OutletStockSerializer(serializers.ModelSerializer):
    outlet_id = PublicUUIDRelatedField(source="outlet", slug_field="uuid", read_only=True)
    catalog_item_id = PublicUUIDRelatedField(source="catalog_item", slug_field="uuid", read_only=True)
    catalog_item_name = serializers.CharField(source="catalog_item.name", read_only=True)
    min_stock = serializers.DecimalField(source="catalog_item.min_stock", max_digits=10, decimal_places=2, read_only=True)
    low_stock = serializers.SerializerMethodField()

    class Meta:
        model = OutletStock
        fields = ["outlet_id", "catalog_item_id", "catalog_item_name", "quantity", "min_stock", "low_stock"]

    def get_low_stock(self, obj):
        return obj.catalog_item.min_stock is not None and obj.quantity < obj.catalog_item.min_stock


class StockMovementSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="uuid", read_only=True)
    outlet_id = PublicUUIDRelatedField(source="outlet", slug_field="uuid", read_only=True)
    catalog_item_id = PublicUUIDRelatedField(source="catalog_item", slug_field="uuid", read_only=True)
    movement_type = EnumField(MovementType, read_only=True)

    class Meta:
        model = StockMovement
        fields = [
            "id", "outlet_id", "catalog_item_id", "movement_type", "quantity", "balance_after",
            "batch_no", "expiry_date", "unit_cost", "remark", "created_at",
        ]


class ReceiveSerializer(serializers.Serializer):
    outlet_id = serializers.UUIDField()
    catalog_item_id = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=2)
    batch_no = serializers.CharField(required=False, allow_blank=True)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, default=0)
    remark = serializers.CharField(required=False, allow_blank=True, default="")


class AdjustStockSerializer(serializers.Serializer):
    outlet_id = serializers.UUIDField()
    catalog_item_id = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=2)
    remark = serializers.CharField(required=False, allow_blank=True, default="")
