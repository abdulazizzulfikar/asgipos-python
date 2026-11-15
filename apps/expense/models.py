from django.db import models

from apps.core.models import TenantModel

DEFAULT_CATEGORIES = ["Sewa", "Listrik dan air", "Perlengkapan", "Transportasi", "Lain-lain"]


class ExpenseCategory(TenantModel):
    """Seeded per new business (PRD 15.9); freely editable/extendable
    afterward, can diverge between businesses.
    """

    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)  # disabled, never deleted

    class Meta:
        db_table = "expense_category"
        constraints = [
            models.UniqueConstraint(fields=["business", "name"], name="uq_expense_category_name"),
        ]

    def __str__(self):
        return self.name


class ExpenseStatus(models.IntegerChoices):
    RECORDED = 1, "recorded"
    VOID = 2, "void"


class Expense(TenantModel):
    """Money record — never deleted; mistakes corrected via void + reason,
    then re-recorded (PRD 15.9). `amount`/`spent_at` are immutable once
    recorded.
    """

    outlet = models.ForeignKey("outlet.Outlet", on_delete=models.PROTECT)
    expense_category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT)
    title = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    spent_at = models.DateTimeField()
    payment_method = models.ForeignKey(
        "core.PaymentMethod", null=True, blank=True, on_delete=models.SET_NULL
    )
    reference = models.CharField(max_length=100, blank=True, default="")
    remark = models.TextField(blank=True, default="")
    receipt_storage_key = models.CharField(max_length=255, null=True, blank=True)
    status = models.SmallIntegerField(choices=ExpenseStatus.choices, default=ExpenseStatus.RECORDED)
    void_reason = models.TextField(blank=True, default="")
    voided_by = models.ForeignKey(
        "member.BusinessUser", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    voided_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        db_table = "expense"
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="ck_expense_amount_pos"),
        ]
        indexes = [models.Index(fields=["business", "outlet", "spent_at"])]
