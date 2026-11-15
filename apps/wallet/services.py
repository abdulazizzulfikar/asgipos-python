"""Wallet and deferred-package business rules (PRD 5.3, 5.4) — the Django
equivalent of asgipos-go's `internal/wallet/action/*.go`.
"""

from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.core.apperr import Conflict, ValidationFailed

from .models import (
    CustomerPackage,
    CustomerPackageItem,
    CustomerPackageRedemption,
    CustomerWallet,
    CustomerWalletEntry,
    WalletEntryType,
)


def get_or_create_wallet(customer) -> CustomerWallet:
    wallet, _ = CustomerWallet.objects.get_or_create(business=customer.business, customer=customer)
    return wallet


@transaction.atomic
def _write_entry(customer, *, entry_type: int, amount: Decimal, checkout_item=None,
                  payment=None, reverses_entry=None, remark="", created_by=None,
                  idempotency_key=None) -> CustomerWalletEntry:
    if idempotency_key:
        existing = CustomerWalletEntry.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            return existing

    get_or_create_wallet(customer)
    wallet = CustomerWallet.objects.select_for_update().get(customer=customer)
    new_balance = wallet.balance + amount
    if new_balance < 0:
        raise Conflict("wallet balance cannot go negative", fields={"balance": str(wallet.balance)})

    try:
        entry = CustomerWalletEntry.objects.create(
            business=customer.business, customer=customer, checkout_item=checkout_item,
            payment=payment, reverses_entry=reverses_entry, idempotency_key=idempotency_key,
            balance_after=new_balance, entry_type=entry_type, amount=amount, remark=remark,
            created_by=created_by,
        )
    except IntegrityError as exc:
        raise Conflict("duplicate idempotency key") from exc

    wallet.balance = new_balance
    wallet.save(update_fields=["balance", "updated_at"])
    return entry


def top_up(customer, *, amount: Decimal, checkout_item, created_by=None, idempotency_key=None):
    if amount <= 0:
        raise ValidationFailed("amount must be positive", fields={"amount": str(amount)})
    if checkout_item is None:
        raise ValidationFailed("checkout_item_id is required for a top-up")
    return _write_entry(
        customer, entry_type=WalletEntryType.TOPUP, amount=amount, checkout_item=checkout_item,
        created_by=created_by, idempotency_key=idempotency_key,
    )


def spend(customer, *, amount: Decimal, payment, created_by=None, idempotency_key=None):
    if amount <= 0:
        raise ValidationFailed("amount must be positive (stored as negative)")
    if payment is None:
        raise ValidationFailed("payment_id is required for a spend entry")
    return _write_entry(
        customer, entry_type=WalletEntryType.SPEND, amount=-amount, payment=payment,
        created_by=created_by, idempotency_key=idempotency_key,
    )


def refund(customer, *, amount: Decimal, remark: str, created_by=None):
    if amount <= 0:
        raise ValidationFailed("amount must be positive (stored as negative)")
    if not remark:
        raise ValidationFailed("remark is required", fields={"remark": "required"})
    return _write_entry(
        customer, entry_type=WalletEntryType.REFUND, amount=-amount, remark=remark, created_by=created_by,
    )


def adjust(customer, *, amount: Decimal, remark: str, created_by=None):
    if amount == 0:
        raise ValidationFailed("amount must be non-zero")
    if not remark:
        raise ValidationFailed("remark is required", fields={"remark": "required"})
    return _write_entry(
        customer, entry_type=WalletEntryType.ADJUSTMENT, amount=amount, remark=remark, created_by=created_by,
    )


def reverse_entry(entry: CustomerWalletEntry, *, created_by=None):
    return _write_entry(
        entry.customer, entry_type=WalletEntryType.REVERSAL, amount=-entry.amount,
        reverses_entry=entry, created_by=created_by,
    )


# --- Deferred packages (PRD 5.4) ---


def allocate_component_values(package_price: Decimal, components: list[dict]) -> list[Decimal]:
    """Proportional allocation by each component's (list price * quantity)
    weight; the last line absorbs the rounding remainder (PRD 5.4).
    """
    weights = [c["component_item"].price * c["quantity_total"] for c in components]
    total_weight = sum(weights, Decimal("0"))
    if total_weight == 0:
        per = (package_price / len(components)) if components else Decimal("0")
        values = [per.quantize(Decimal("0.01")) for _ in components]
    else:
        values = [(package_price * w / total_weight).quantize(Decimal("0.01")) for w in weights]
    if values:
        values[-1] = package_price - sum(values[:-1])
    return values


@transaction.atomic
def purchase_deferred_package(*, customer, package_catalog_item, checkout_item, subject=None,
                               components: list[dict]) -> CustomerPackage:
    """`components`: [{"component_item": CatalogItem, "quantity_total": Decimal}, ...]"""
    if not components:
        raise ValidationFailed("a package purchase needs at least one component")

    customer_package = CustomerPackage.objects.create(
        business=customer.business, customer=customer, subject=subject,
        package=package_catalog_item, checkout_item=checkout_item,
    )
    values = allocate_component_values(package_catalog_item.price, components)
    CustomerPackageItem.objects.bulk_create([
        CustomerPackageItem(
            business=customer.business, customer_package=customer_package,
            component_item=c["component_item"], quantity_total=c["quantity_total"],
            allocated_unit_value=values[i],
        )
        for i, c in enumerate(components)
    ])
    return customer_package


def remaining_quantity(package_item: CustomerPackageItem) -> Decimal:
    redeemed = package_item.redemptions.aggregate(total=Sum("quantity"))["total"] or Decimal("0")
    return package_item.quantity_total - redeemed


@transaction.atomic
def redeem(package_item: CustomerPackageItem, *, checkout_item, quantity: Decimal,
           payment=None, created_by=None) -> CustomerPackageRedemption:
    if quantity <= 0:
        raise ValidationFailed("quantity must be positive")
    if remaining_quantity(package_item) < quantity:
        raise Conflict(
            "not enough package allowance remaining",
            fields={"remaining": str(remaining_quantity(package_item))},
        )
    return CustomerPackageRedemption.objects.create(
        business=package_item.business, customer_package_item=package_item, checkout_item=checkout_item,
        payment=payment, quantity=quantity, created_by=created_by,
    )


def reverse_redemption(redemption: CustomerPackageRedemption, *, created_by=None):
    return CustomerPackageRedemption.objects.create(
        business=redemption.business, customer_package_item=redemption.customer_package_item,
        checkout_item=redemption.checkout_item, reverses_redemption=redemption,
        quantity=-redemption.quantity, created_by=created_by,
    )
