from django.db import models

from apps.core.models import OutletScopedModel, TenantModel


class CheckoutStatus(models.IntegerChoices):
    DRAFT = 1, "draft"
    PENDING_PAYMENT = 2, "pending_payment"
    COMPLETED = 3, "completed"
    VOID = 4, "void"


class PaymentKind(models.IntegerChoices):
    PAYMENT = 1, "payment"
    REFUND = 2, "refund"


class CommissionStatus(models.IntegerChoices):
    EARNED = 1, "earned"
    VOID = 2, "void"


class BusinessPaymentMethod(TenantModel):
    payment_method = models.ForeignKey("core.PaymentMethod", on_delete=models.PROTECT)
    sort_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "business_payment_method"
        constraints = [
            models.UniqueConstraint(fields=["business", "payment_method"], name="uq_bpm_business_method"),
        ]


class CheckoutCounter(TenantModel):
    """`INSERT ... ON CONFLICT DO UPDATE ... RETURNING last_value` in the
    same transaction as completion — PRD 5.1 gapless numbering.
    """

    outlet = models.ForeignKey("outlet.Outlet", on_delete=models.CASCADE)
    period = models.CharField(max_length=20)  # "YYYY-MM"
    last_value = models.IntegerField(default=0)

    class Meta:
        db_table = "checkout_counter"
        constraints = [
            models.UniqueConstraint(fields=["business", "outlet", "period"], name="uq_checkout_counter"),
        ]


class Checkout(OutletScopedModel):
    """number stays NULL until `completed` (PRD 15.5: drafts identified by
    uuid, so a cancelled draft never burns a number).
    """

    number = models.CharField(max_length=20, null=True, blank=True)
    appointment = models.ForeignKey(
        "appointment.Appointment", null=True, blank=True, on_delete=models.SET_NULL
    )
    customer = models.ForeignKey("customer.Customer", null=True, blank=True, on_delete=models.PROTECT)
    status = models.SmallIntegerField(choices=CheckoutStatus.choices, default=CheckoutStatus.DRAFT)
    sub_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    void_reason = models.TextField(blank=True, default="")
    voided_by = models.ForeignKey(
        "member.BusinessUser", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    voided_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    version = models.IntegerField(default=1)

    class Meta:
        db_table = "checkout"
        constraints = [
            models.UniqueConstraint(fields=["business", "outlet", "number"], name="uq_checkout_number"),
        ]
        indexes = [
            models.Index(fields=["business", "outlet", "completed_at"]),
            models.Index(fields=["business", "outlet", "voided_at"]),
        ]


class CheckoutItem(OutletScopedModel):
    checkout = models.ForeignKey(Checkout, on_delete=models.CASCADE, related_name="items")
    package_source = models.ForeignKey(
        "catalog.CatalogItem", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    catalog_item = models.ForeignKey(
        "catalog.CatalogItem", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    description = models.CharField(max_length=255)  # snapshot: name at time of sale
    subject = models.ForeignKey(
        "customer.CustomerSubject", null=True, blank=True, on_delete=models.PROTECT
    )
    line_type = models.SmallIntegerField()  # catalog.LineType
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)
    created_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    package_group = models.UUIDField(null=True, blank=True)  # groups lines expanded from one immediate package

    class Meta:
        db_table = "checkout_item"
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="ck_checkout_item_qty_pos"),
            models.CheckConstraint(
                condition=models.Q(discount_amount__gte=0), name="ck_checkout_item_discount_nonneg"
            ),
        ]
        indexes = [models.Index(fields=["business", "checkout"])]


class CheckoutItemTeamMember(OutletScopedModel):
    checkout_item = models.ForeignKey(
        CheckoutItem, on_delete=models.CASCADE, related_name="team_members"
    )
    team_member = models.ForeignKey("team.TeamMember", on_delete=models.CASCADE)
    remark = models.CharField(max_length=255, blank=True, default="")
    share_percent = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        db_table = "checkout_item_team_member"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(share_percent__gte=0) & models.Q(share_percent__lte=100),
                name="ck_citm_share_0_100",
            ),
            models.UniqueConstraint(
                fields=["checkout_item", "team_member"], name="uq_citm_item_team_member"
            ),
        ]


class Payment(OutletScopedModel):
    """No `updated_at`: payments are never edited (PRD 6: "payment.updated_at
    boleh dibuang"). Enforced here by not exposing it and by the
    `payment_immutable` trigger added in the RLS/ledger migration.
    """

    checkout = models.ForeignKey(Checkout, on_delete=models.CASCADE, related_name="payments")
    payment_method = models.ForeignKey("core.PaymentMethod", on_delete=models.PROTECT)
    created_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reference = models.CharField(max_length=100, blank=True, default="")
    kind = models.SmallIntegerField(choices=PaymentKind.choices, default=PaymentKind.PAYMENT)
    refund_payment = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="refunds"
    )
    remark = models.TextField(blank=True, default="")
    paid_at = models.DateTimeField()

    class Meta:
        db_table = "payment"
        indexes = [
            models.Index(fields=["business", "outlet", "paid_at"]),
            models.Index(fields=["business", "checkout"]),
        ]


class TeamMemberCommission(OutletScopedModel):
    """Frozen at completion time (PRD 5.6): rate/amount never change even if
    `commission_rate` changes afterward. `status` flips to void on checkout
    void.
    """

    team_member = models.ForeignKey("team.TeamMember", on_delete=models.CASCADE, related_name="commissions")
    checkout_item_team_member = models.OneToOneField(
        CheckoutItemTeamMember, on_delete=models.CASCADE, related_name="commission"
    )
    sales_amount = models.DecimalField(max_digits=12, decimal_places=2)
    rate_percent = models.DecimalField(max_digits=5, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.SmallIntegerField(choices=CommissionStatus.choices, default=CommissionStatus.EARNED)
    earned_at = models.DateTimeField()
    voided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "team_member_commission"
        indexes = [models.Index(fields=["business", "team_member", "earned_at"])]
