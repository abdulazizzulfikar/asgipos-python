"""Checkout business rules (PRD 5.1, 5.2, 5.6, 8) — the Django equivalent
of asgipos-go's `internal/checkout/action/*.go`. Kept as plain functions
(not a view) so they stay testable and HTTP-free, mirroring the Go
Action/Query split.
"""

from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.core.apperr import Conflict, ValidationFailed
from apps.team.models import CommissionRate

from .models import (
    Checkout,
    CheckoutCounter,
    CheckoutItem,
    CheckoutItemTeamMember,
    CheckoutStatus,
    Payment,
    PaymentKind,
    TeamMemberCommission,
)

TWOPLACES = Decimal("0.01")


def _q2(value: Decimal) -> Decimal:
    return Decimal(value).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def recompute_totals(checkout: Checkout) -> None:
    items = checkout.items.all()
    sub_total = sum((i.quantity * i.unit_price for i in items), Decimal("0"))
    discount_total = sum((i.discount_amount for i in items), Decimal("0"))
    tax_total = sum((i.tax_amount for i in items), Decimal("0"))
    total = sum((i.line_total for i in items), Decimal("0"))
    Checkout.objects.filter(pk=checkout.pk).update(
        sub_total=_q2(sub_total), discount_total=_q2(discount_total),
        tax_total=_q2(tax_total), total=_q2(total),
    )
    checkout.refresh_from_db(fields=["sub_total", "discount_total", "tax_total", "total"])


def require_draft(checkout: Checkout) -> None:
    if checkout.status != CheckoutStatus.DRAFT:
        raise Conflict(
            "items can only be changed while the checkout is a draft",
            fields={"status": checkout.get_status_display()},
        )


@transaction.atomic
def add_item(checkout: Checkout, *, catalog_item, description, line_type, quantity,
             unit_price, discount_amount=Decimal("0"), tax_amount=Decimal("0"),
             subject=None, created_by=None) -> CheckoutItem:
    require_draft(checkout)
    line_total = _q2(quantity * unit_price - discount_amount + tax_amount)
    item = CheckoutItem.objects.create(
        business=checkout.business, outlet=checkout.outlet, checkout=checkout,
        catalog_item=catalog_item, description=description, line_type=line_type,
        quantity=quantity, unit_price=unit_price, discount_amount=discount_amount,
        tax_amount=tax_amount, line_total=line_total, subject=subject, created_by=created_by,
    )
    recompute_totals(checkout)
    return item


@transaction.atomic
def remove_item(checkout: Checkout, item: CheckoutItem) -> None:
    require_draft(checkout)
    item.delete()
    recompute_totals(checkout)


def _team_member_id_for(business_user) -> int | None:
    from apps.team.models import TeamMember

    return TeamMember.objects.filter(business_user=business_user).values_list("id", flat=True).first()


def is_owned_by_team_member(checkout: Checkout, business_user) -> bool:
    """PRD section 8: a `provider_draft` team member's draft is "theirs" if
    they created it, or they're assigned (via `appointment_item_team_member`)
    to the appointment it's linked to.
    """
    if checkout.created_by_id == business_user.id:
        return True
    if checkout.appointment_id is None:
        return False

    team_member_id = _team_member_id_for(business_user)
    if team_member_id is None:
        return False

    from apps.appointment.models import AppointmentItemTeamMember

    return AppointmentItemTeamMember.objects.filter(
        appointment_item__appointment_id=checkout.appointment_id, team_member_id=team_member_id,
    ).exists()


def scope_to_own_drafts(queryset, business_user):
    """Same ownership test as `is_owned_by_team_member`, applied to a
    `Checkout` queryset (for listing).
    """
    team_member_id = _team_member_id_for(business_user)
    from apps.appointment.models import AppointmentItemTeamMember

    appointment_ids = (
        AppointmentItemTeamMember.objects.filter(team_member_id=team_member_id)
        .values_list("appointment_item__appointment_id", flat=True)
        if team_member_id is not None else []
    )
    return queryset.filter(Q(created_by=business_user) | Q(appointment_id__in=list(appointment_ids)))


def auto_assign_team_member(item: CheckoutItem, business_user) -> None:
    """PRD section 8: an item a team member adds themselves automatically
    gets its own `checkout_item_team_member` row at 100% — the cashier can
    still change the split before completion.
    """
    from apps.team.models import TeamMember

    team_member = TeamMember.objects.filter(business_user=business_user).first()
    if team_member is None:
        return
    CheckoutItemTeamMember.objects.get_or_create(
        checkout_item=item, team_member=team_member,
        defaults={"business": item.business, "outlet": item.outlet, "share_percent": Decimal("100")},
    )


@transaction.atomic
def set_item_team_members(item: CheckoutItem, splits: list[dict]) -> None:
    """`splits`: [{"team_member": TeamMember, "share_percent": Decimal, "remark": str}].
    Total share must be exactly 100 (PRD 5.6).
    """
    require_draft(item.checkout)
    total_share = sum((Decimal(s["share_percent"]) for s in splits), Decimal("0"))
    if splits and total_share != Decimal("100"):
        raise ValidationFailed(
            "share_percent must total 100", fields={"share_percent": str(total_share)}
        )
    CheckoutItemTeamMember.objects.filter(checkout_item=item).delete()
    CheckoutItemTeamMember.objects.bulk_create([
        CheckoutItemTeamMember(
            business=item.business, outlet=item.outlet, checkout_item=item,
            team_member=s["team_member"], share_percent=s["share_percent"],
            remark=s.get("remark", ""),
        )
        for s in splits
    ])


def mark_pending_payment(checkout: Checkout) -> None:
    require_draft(checkout)
    checkout.status = CheckoutStatus.PENDING_PAYMENT
    checkout.version += 1
    checkout.save(update_fields=["status", "version", "updated_at"])


def reopen_to_draft(checkout: Checkout) -> None:
    if checkout.status != CheckoutStatus.PENDING_PAYMENT:
        raise Conflict("only a pending_payment checkout can be reopened to draft")
    checkout.status = CheckoutStatus.DRAFT
    checkout.version += 1
    checkout.save(update_fields=["status", "version", "updated_at"])


@transaction.atomic
def add_payment(checkout: Checkout, *, payment_method, amount: Decimal, reference="",
                 remark="", paid_at=None, created_by=None) -> Payment:
    """DP is just a `payment` row on a draft/pending_payment checkout (PRD
    5.2) — nothing special to do here; it's the sales report that excludes
    non-completed checkouts, not this function.
    """
    if checkout.status not in (CheckoutStatus.DRAFT, CheckoutStatus.PENDING_PAYMENT):
        raise Conflict("payments can only be added to a draft or pending_payment checkout")
    if amount <= 0:
        raise ValidationFailed("amount must be positive", fields={"amount": str(amount)})
    return Payment.objects.create(
        business=checkout.business, outlet=checkout.outlet, checkout=checkout,
        payment_method=payment_method, amount=amount, reference=reference, remark=remark,
        kind=PaymentKind.PAYMENT, paid_at=paid_at or timezone.now(), created_by=created_by,
    )


@transaction.atomic
def refund_payment(original: Payment, *, amount: Decimal, remark: str, created_by=None) -> Payment:
    """Manager-only at the permission layer; `remark` required, `amount`
    stored negative, never edits/deletes the original (PRD 5.2).
    """
    if amount <= 0:
        raise ValidationFailed("amount must be a positive number (stored as negative)")
    if not remark:
        raise ValidationFailed("remark is required for a refund", fields={"remark": "required"})
    refund = Payment.objects.create(
        business=original.business, outlet=original.outlet, checkout=original.checkout,
        payment_method=original.payment_method, amount=-amount, kind=PaymentKind.REFUND,
        refund_payment=original, remark=remark, paid_at=timezone.now(), created_by=created_by,
    )

    from apps.audit.services import log

    log(
        business=original.business, outlet=original.outlet, action="payment.refund",
        entity_type="payment", entity_id=original.id, entity_label=str(original.uuid),
        actor_business_user=created_by, after={"amount": str(-amount), "remark": remark},
    )
    return refund


def _net_payments(checkout: Checkout) -> Decimal:
    return checkout.payments.aggregate(s=Sum("amount"))["s"] or Decimal("0")


def _commission_rate_percent(team_member_id: int, catalog_item_id: int | None, line_type: int) -> Decimal:
    """Lookup order: item-specific, then line-type default, then 0 (PRD 5.6)."""
    if catalog_item_id:
        rate = CommissionRate.objects.filter(
            team_member_id=team_member_id, catalog_item_id=catalog_item_id
        ).values_list("rate_percent", flat=True).first()
        if rate is not None:
            return rate
    rate = CommissionRate.objects.filter(
        team_member_id=team_member_id, line_type=line_type
    ).values_list("rate_percent", flat=True).first()
    return rate if rate is not None else Decimal("0")


def _commission_unit_price(business, item: CheckoutItem) -> Decimal:
    """`business.commission_base` (README: "commission base of a consumed
    deferred package") decides what price a line's commission is based
    on. A checkout_item created by redeeming a deferred package carries
    its own `unit_price` — typically 0, since the customer already paid
    when they *bought* the package, not now — so `list_price` (the
    default) would always earn zero commission on redemption lines.
    `allocated_value` instead uses that component's slice of the original
    package price (PRD 5.4's `allocated_unit_value`), computed once at
    purchase time via `apps.wallet.services.allocate_component_values`.
    Lines that aren't a redemption (the common case) are unaffected
    either way: `unit_price` is what they were actually sold for.
    """
    from apps.business.models import CommissionBase
    from apps.wallet.models import CustomerPackageRedemption

    if business.commission_base != CommissionBase.ALLOCATED_VALUE:
        return item.unit_price

    redemption = (
        CustomerPackageRedemption.objects.filter(checkout_item=item)
        .select_related("customer_package_item")
        .first()
    )
    if redemption is None:
        return item.unit_price
    return redemption.customer_package_item.allocated_unit_value


@transaction.atomic
def complete_checkout(checkout: Checkout, *, completed_by=None) -> Checkout:
    if checkout.status not in (CheckoutStatus.DRAFT, CheckoutStatus.PENDING_PAYMENT):
        raise Conflict("only a draft or pending_payment checkout can be completed")
    if not checkout.items.exists():
        raise ValidationFailed("checkout has no items")

    recompute_totals(checkout)
    checkout.refresh_from_db()
    if _net_payments(checkout) != checkout.total:
        raise Conflict(
            "payments must equal the total before completing",
            fields={"total": str(checkout.total), "paid": str(_net_payments(checkout))},
        )

    now = timezone.now()
    period = now.strftime("%Y-%m")
    counter, _ = CheckoutCounter.objects.select_for_update().get_or_create(
        business=checkout.business, outlet=checkout.outlet, period=period,
    )
    counter.last_value += 1
    counter.save(update_fields=["last_value", "updated_at"])
    number = f"{period}-{counter.last_value:04d}"

    checkout.status = CheckoutStatus.COMPLETED
    checkout.number = number
    checkout.completed_at = now
    checkout.version += 1
    checkout.save(update_fields=["status", "number", "completed_at", "version", "updated_at"])

    for citm in CheckoutItemTeamMember.objects.filter(checkout_item__checkout=checkout).select_related(
        "checkout_item"
    ):
        item = citm.checkout_item
        unit_price = _commission_unit_price(checkout.business, item)
        sales_amount = _q2(
            (item.quantity * unit_price - item.discount_amount) * citm.share_percent / Decimal("100")
        )
        rate_percent = _commission_rate_percent(citm.team_member_id, item.catalog_item_id, item.line_type)
        amount = _q2(sales_amount * rate_percent / Decimal("100"))
        TeamMemberCommission.objects.create(
            business=checkout.business, outlet=checkout.outlet, team_member=citm.team_member,
            checkout_item_team_member=citm, sales_amount=sales_amount, rate_percent=rate_percent,
            amount=amount, earned_at=now,
        )

    from apps.stock import services as stock_services

    for item in checkout.items.select_related("catalog_item"):
        stock_services.record_sale(checkout_item=item, created_by=completed_by)

    # Package consumption (PRD 5.4) is recorded by the caller via
    # apps.wallet.services.redeem before/at completion — not auto-triggered
    # here, since which package item a line consumes isn't inferable from
    # the checkout_item alone.
    from apps.audit.services import log

    log(
        business=checkout.business, outlet=checkout.outlet, action="checkout.complete",
        entity_type="checkout", entity_id=checkout.id, entity_label=checkout.number or str(checkout.uuid),
        actor_business_user=completed_by, after={"status": "completed", "total": str(checkout.total)},
    )
    return checkout


@transaction.atomic
def void_checkout(checkout: Checkout, *, reason: str, voided_by=None) -> Checkout:
    if checkout.status == CheckoutStatus.VOID:
        raise Conflict("checkout is already void")
    if not reason:
        raise ValidationFailed("void_reason is required", fields={"void_reason": "required"})
    if _net_payments(checkout) != 0:
        raise Conflict("all payments must be refunded before voiding (README: "
                        "\"Void requires refunds first\")")

    was_completed = checkout.status == CheckoutStatus.COMPLETED
    checkout.status = CheckoutStatus.VOID
    checkout.void_reason = reason
    checkout.voided_by = voided_by
    checkout.voided_at = timezone.now()
    checkout.version += 1
    checkout.save(update_fields=["status", "void_reason", "voided_by", "voided_at", "version", "updated_at"])

    if was_completed:
        TeamMemberCommission.objects.filter(
            checkout_item_team_member__checkout_item__checkout=checkout
        ).update(status=2, voided_at=timezone.now())  # CommissionStatus.VOID

        from apps.stock.models import StockMovement
        from apps.stock import services as stock_services

        for sale in StockMovement.objects.filter(checkout_item__checkout=checkout, movement_type=2):
            stock_services.reverse_sale(sale, created_by=voided_by)

    from apps.audit.services import log

    log(
        business=checkout.business, outlet=checkout.outlet, action="checkout.void",
        entity_type="checkout", entity_id=checkout.id, entity_label=checkout.number or str(checkout.uuid),
        actor_business_user=voided_by, before={"status": "completed" if was_completed else "draft/pending"},
        after={"status": "void", "void_reason": reason},
    )
    return checkout
