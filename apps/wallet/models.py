from django.db import models

from apps.core.models import TenantModel


class CustomerWallet(TenantModel):
    customer = models.OneToOneField("customer.Customer", on_delete=models.CASCADE, related_name="wallet")
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        db_table = "customer_wallet"


class WalletEntryType(models.IntegerChoices):
    TOPUP = 1, "topup"
    SPEND = 2, "spend"
    REFUND = 3, "refund"
    ADJUSTMENT = 4, "adjustment"
    REVERSAL = 5, "reversal"


class CustomerWalletEntry(TenantModel):
    """Append-only ledger (PRD 5.3) — never UPDATE/DELETE (enforced by the
    `ledger_immutable` trigger, same function as `payment`/`stock_movement`).
    """

    customer = models.ForeignKey("customer.Customer", on_delete=models.CASCADE, related_name="wallet_entries")
    checkout_item = models.ForeignKey(
        "checkout.CheckoutItem", null=True, blank=True, on_delete=models.PROTECT
    )
    payment = models.ForeignKey("checkout.Payment", null=True, blank=True, on_delete=models.PROTECT)
    reverses_entry = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_by"
    )
    idempotency_key = models.CharField(max_length=100, null=True, blank=True)
    balance_after = models.DecimalField(max_digits=12, decimal_places=2)
    entry_type = models.SmallIntegerField(choices=WalletEntryType.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    remark = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "customer_wallet_entry"
        constraints = [
            models.UniqueConstraint(
                fields=["business", "idempotency_key"],
                condition=models.Q(idempotency_key__isnull=False),
                name="uq_wallet_entry_idempotency",
            ),
        ]
        indexes = [models.Index(fields=["business", "created_at"])]


class PackageStatus(models.IntegerChoices):
    ACTIVE = 1, "active"
    COMPLETED = 2, "completed"
    VOID = 3, "void"


class CustomerPackage(TenantModel):
    """Only for `deferred` packages (PRD 5.4) — `immediate` packages are
    expanded straight into checkout_item rows and never create this.
    Never expires: status is only active/completed/void.
    """

    customer = models.ForeignKey("customer.Customer", on_delete=models.CASCADE, related_name="packages")
    subject = models.ForeignKey(
        "customer.CustomerSubject", null=True, blank=True, on_delete=models.SET_NULL
    )
    package = models.ForeignKey("catalog.CatalogItem", on_delete=models.PROTECT, related_name="+")
    checkout_item = models.ForeignKey("checkout.CheckoutItem", on_delete=models.PROTECT)
    status = models.SmallIntegerField(choices=PackageStatus.choices, default=PackageStatus.ACTIVE)

    class Meta:
        db_table = "customer_package"


class CustomerPackageItem(TenantModel):
    """`quantity_total` never mutates; remaining = total - sum(redemptions).
    `allocated_unit_value` is this component's slice of the package price —
    used for commission and reporting (PRD 5.4).
    """

    customer_package = models.ForeignKey(CustomerPackage, on_delete=models.CASCADE, related_name="components")
    component_item = models.ForeignKey("catalog.CatalogItem", on_delete=models.PROTECT, related_name="+")
    quantity_total = models.DecimalField(max_digits=10, decimal_places=2)
    allocated_unit_value = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        db_table = "customer_package_item"
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity_total__gt=0), name="ck_cpi_qty_pos"),
            models.CheckConstraint(
                condition=models.Q(allocated_unit_value__gte=0), name="ck_cpi_value_nonneg"
            ),
            models.UniqueConstraint(
                fields=["customer_package", "component_item"], name="uq_cpi_package_component"
            ),
        ]


class CustomerPackageRedemption(TenantModel):
    """Append-only consumption ledger; remaining allowance is always
    computed, never stored (PRD 5.4).
    """

    customer_package_item = models.ForeignKey(
        CustomerPackageItem, on_delete=models.CASCADE, related_name="redemptions"
    )
    checkout_item = models.ForeignKey("checkout.CheckoutItem", on_delete=models.PROTECT)
    payment = models.ForeignKey("checkout.Payment", null=True, blank=True, on_delete=models.PROTECT)
    reverses_redemption = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_by"
    )
    quantity = models.DecimalField(max_digits=10, decimal_places=2)  # negative = reversal
    created_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "customer_package_redemption"
        constraints = [
            models.CheckConstraint(condition=~models.Q(quantity=0), name="ck_cpr_qty_nonzero"),
        ]
