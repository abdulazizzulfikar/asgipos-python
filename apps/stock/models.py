from django.db import models

from apps.core.models import TenantModel


class OutletStock(TenantModel):
    outlet = models.ForeignKey("outlet.Outlet", on_delete=models.CASCADE)
    catalog_item = models.ForeignKey("catalog.CatalogItem", on_delete=models.CASCADE)
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=0)  # may go negative (PRD 5.7)

    class Meta:
        db_table = "outlet_stock"
        constraints = [
            models.UniqueConstraint(fields=["business", "outlet", "catalog_item"], name="uq_outlet_stock"),
        ]


class MovementType(models.IntegerChoices):
    RECEIVE = 1, "receive"
    SALE = 2, "sale"
    ADJUSTMENT = 3, "adjustment"
    RETURN = 4, "return"
    REVERSAL = 5, "reversal"


class StockMovement(TenantModel):
    """Append-only ledger (PRD 5.7). `batch_no`/`expiry_date`/`unit_cost`
    are only meaningful for `receive` (PRD 15.3) — `unit_cost` defaults 0
    for every other movement type.
    """

    outlet = models.ForeignKey("outlet.Outlet", on_delete=models.CASCADE)
    catalog_item = models.ForeignKey("catalog.CatalogItem", on_delete=models.CASCADE)
    movement_type = models.SmallIntegerField(choices=MovementType.choices)
    quantity = models.DecimalField(max_digits=12, decimal_places=2)  # signed
    balance_after = models.DecimalField(max_digits=12, decimal_places=2)
    checkout_item = models.ForeignKey(
        "checkout.CheckoutItem", null=True, blank=True, on_delete=models.PROTECT
    )
    reverses_movement = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_by"
    )
    batch_no = models.CharField(max_length=100, null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    remark = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "stock_movement"
        constraints = [
            models.CheckConstraint(condition=~models.Q(quantity=0), name="ck_stock_movement_qty_nonzero"),
        ]
        indexes = [models.Index(fields=["business", "outlet", "catalog_item", "created_at"])]
