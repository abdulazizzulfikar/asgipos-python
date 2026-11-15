from rest_framework import serializers

from apps.core.enumfields import EnumField
from apps.core.serializers import PublicUUIDRelatedField, UUIDModelSerializer

from .models import (
    CustomerPackage,
    CustomerPackageItem,
    CustomerWallet,
    CustomerWalletEntry,
    PackageStatus,
    WalletEntryType,
)


class WalletSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerWallet
        fields = ["balance"]


class WalletEntrySerializer(UUIDModelSerializer):
    entry_type = EnumField(WalletEntryType, read_only=True)

    class Meta:
        model = CustomerWalletEntry
        fields = ["id", "entry_type", "amount", "balance_after", "remark", "created_at"]


class TopUpSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    checkout_item_id = serializers.UUIDField()


class AdjustSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    remark = serializers.CharField()


class RefundWalletSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    remark = serializers.CharField()


class PackageItemSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="uuid", read_only=True)
    component_item_id = PublicUUIDRelatedField(source="component_item", slug_field="uuid", read_only=True)
    remaining = serializers.SerializerMethodField()

    class Meta:
        model = CustomerPackageItem
        fields = [
            "id", "component_item_id", "quantity_total", "allocated_unit_value", "remaining",
        ]

    def get_remaining(self, obj):
        from .services import remaining_quantity

        return str(remaining_quantity(obj))


class CustomerPackageSerializer(UUIDModelSerializer):
    package_id = PublicUUIDRelatedField(source="package", slug_field="uuid", read_only=True)
    status = EnumField(PackageStatus, read_only=True)
    components = PackageItemSerializer(many=True, read_only=True)

    class Meta:
        model = CustomerPackage
        fields = ["id", "package_id", "status", "components"]


class RedeemSerializer(serializers.Serializer):
    package_item_id = serializers.UUIDField()
    checkout_item_id = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=10, decimal_places=2)


class PackagePurchaseSerializer(serializers.Serializer):
    catalog_item_id = serializers.UUIDField()  # a type=package, redemption_mode=deferred CatalogItem
    checkout_item_id = serializers.UUIDField()  # the checkout_item the package was sold as
    subject_id = serializers.UUIDField(required=False, allow_null=True)
