from rest_framework import serializers

from apps.core.enumfields import EnumField
from apps.core.models import PaymentMethod
from apps.core.serializers import PublicUUIDRelatedField, UUIDModelSerializer
from apps.outlet.models import Outlet

from .models import Expense, ExpenseCategory, ExpenseStatus


class ExpenseCategorySerializer(UUIDModelSerializer):
    class Meta:
        model = ExpenseCategory
        fields = ["id", "name", "is_active"]


class ExpenseSerializer(UUIDModelSerializer):
    outlet_id = PublicUUIDRelatedField(source="outlet", slug_field="uuid", queryset=Outlet.objects.all())
    expense_category_id = PublicUUIDRelatedField(
        source="expense_category", slug_field="uuid", queryset=ExpenseCategory.objects.all()
    )
    payment_method_code = serializers.SlugRelatedField(
        source="payment_method", slug_field="code", queryset=PaymentMethod.objects.all(),
        required=False, allow_null=True,
    )
    status = EnumField(ExpenseStatus, read_only=True)

    class Meta:
        model = Expense
        fields = [
            "id", "outlet_id", "expense_category_id", "title", "amount", "spent_at",
            "payment_method_code", "reference", "remark", "status", "void_reason", "voided_at",
        ]
        read_only_fields = ["status", "void_reason", "voided_at"]

    def update(self, instance, validated_data):
        # amount and spent_at are immutable once recorded (PRD 15.9)
        validated_data.pop("amount", None)
        validated_data.pop("spent_at", None)
        return super().update(instance, validated_data)


class VoidExpenseSerializer(serializers.Serializer):
    void_reason = serializers.CharField()
