from rest_framework import serializers

from apps.catalog.models import CatalogItem, LineType
from apps.core.enumfields import EnumField
from apps.core.models import PaymentMethod
from apps.core.serializers import PublicUUIDRelatedField, UUIDModelSerializer
from apps.customer.models import Customer, CustomerSubject
from apps.outlet.models import Outlet
from apps.team.models import TeamMember

from .models import (
    BusinessPaymentMethod,
    Checkout,
    CheckoutItem,
    CheckoutItemTeamMember,
    CheckoutStatus,
    Payment,
    PaymentKind,
)


class CheckoutItemTeamMemberSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="uuid", read_only=True)
    team_member_id = PublicUUIDRelatedField(
        source="team_member", slug_field="uuid", queryset=TeamMember.objects.all()
    )

    class Meta:
        model = CheckoutItemTeamMember
        fields = ["id", "team_member_id", "share_percent", "remark"]


class CheckoutItemSerializer(UUIDModelSerializer):
    catalog_item_id = PublicUUIDRelatedField(
        source="catalog_item", slug_field="uuid", queryset=CatalogItem.objects.all(),
        required=False, allow_null=True,
    )
    subject_id = PublicUUIDRelatedField(
        source="subject", slug_field="uuid", queryset=CustomerSubject.objects.all(),
        required=False, allow_null=True,
    )
    line_type = EnumField(LineType)
    description = serializers.CharField(required=False, allow_blank=True)
    team_members = CheckoutItemTeamMemberSerializer(many=True, read_only=True)

    class Meta:
        model = CheckoutItem
        fields = [
            "id", "catalog_item_id", "description", "subject_id", "line_type", "quantity",
            "unit_price", "discount_amount", "tax_amount", "line_total", "team_members",
        ]
        read_only_fields = ["line_total"]


class CheckoutSerializer(UUIDModelSerializer):
    outlet_id = PublicUUIDRelatedField(source="outlet", slug_field="uuid", queryset=Outlet.objects.all())
    customer_id = PublicUUIDRelatedField(
        source="customer", slug_field="uuid", queryset=Customer.objects.all(),
        required=False, allow_null=True,
    )
    status = EnumField(CheckoutStatus, read_only=True)
    items = CheckoutItemSerializer(many=True, read_only=True)

    class Meta:
        model = Checkout
        fields = [
            "id", "number", "outlet_id", "customer_id", "status", "sub_total",
            "discount_total", "tax_total", "total", "void_reason", "voided_at",
            "completed_at", "version", "items",
        ]
        read_only_fields = [
            "number", "status", "sub_total", "discount_total", "tax_total", "total",
            "void_reason", "voided_at", "completed_at", "version",
        ]


class PaymentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="uuid", read_only=True)
    payment_method_code = serializers.SlugRelatedField(
        source="payment_method", slug_field="code", queryset=PaymentMethod.objects.all(),
    )
    kind = EnumField(PaymentKind, read_only=True)
    paid_at = serializers.DateTimeField(required=False)

    class Meta:
        model = Payment
        fields = ["id", "payment_method_code", "amount", "reference", "kind", "remark", "paid_at"]
        read_only_fields = ["kind"]


class RefundSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    remark = serializers.CharField()


class BusinessPaymentMethodSerializer(serializers.ModelSerializer):
    code = serializers.CharField(source="payment_method.code", read_only=True)
    name = serializers.CharField(source="payment_method.name", read_only=True)
    kind = serializers.SerializerMethodField()

    class Meta:
        model = BusinessPaymentMethod
        fields = ["code", "name", "kind", "sort_order", "is_active"]

    def get_kind(self, obj):
        from apps.core.models import PaymentMethodKind

        for value, label in PaymentMethodKind.choices:
            if value == obj.payment_method.kind:
                return label
        return None
