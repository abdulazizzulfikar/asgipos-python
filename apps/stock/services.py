"""Stock movement rules (PRD 5.7) — the Django equivalent of
asgipos-go's `internal/stock/action/*.go`.
"""

from decimal import Decimal

from django.db import transaction

from apps.core.apperr import ValidationFailed

from .models import MovementType, OutletStock, StockMovement


@transaction.atomic
def move(*, business, outlet, catalog_item, movement_type: int, quantity: Decimal,
          checkout_item=None, reverses_movement=None, batch_no=None, expiry_date=None,
          unit_cost=Decimal("0"), remark="", created_by=None) -> StockMovement:
    """`quantity` is signed (positive = in, negative = out). Negative stock
    is allowed with a warning, never blocked (PRD 5.7) — min_stock only
    drives the low-stock report, not a hard limit.
    """
    if quantity == 0:
        raise ValidationFailed("quantity must be non-zero")

    balance, _ = OutletStock.objects.select_for_update().get_or_create(
        business=business, outlet=outlet, catalog_item=catalog_item,
    )
    new_quantity = balance.quantity + quantity
    movement = StockMovement.objects.create(
        business=business, outlet=outlet, catalog_item=catalog_item, movement_type=movement_type,
        quantity=quantity, balance_after=new_quantity, checkout_item=checkout_item,
        reverses_movement=reverses_movement, batch_no=batch_no, expiry_date=expiry_date,
        unit_cost=unit_cost, remark=remark, created_by=created_by,
    )
    balance.quantity = new_quantity
    balance.save(update_fields=["quantity", "updated_at"])
    return movement


def receive(*, business, outlet, catalog_item, quantity: Decimal, batch_no=None,
            expiry_date=None, unit_cost=Decimal("0"), remark="", created_by=None) -> StockMovement:
    if quantity <= 0:
        raise ValidationFailed("quantity must be positive for a receipt")
    return move(
        business=business, outlet=outlet, catalog_item=catalog_item, movement_type=MovementType.RECEIVE,
        quantity=quantity, batch_no=batch_no, expiry_date=expiry_date, unit_cost=unit_cost,
        remark=remark, created_by=created_by,
    )


def adjust(*, business, outlet, catalog_item, quantity: Decimal, remark="", created_by=None) -> StockMovement:
    return move(
        business=business, outlet=outlet, catalog_item=catalog_item, movement_type=MovementType.ADJUSTMENT,
        quantity=quantity, remark=remark, created_by=created_by,
    )


def record_sale(*, checkout_item, created_by=None) -> StockMovement | None:
    """Called from checkout.services.complete_checkout for every
    `track_stock` product line (PRD 5.7: "Stok berkurang saat checkout
    completed, bukan saat item ditambahkan ke draft").
    """
    catalog_item = checkout_item.catalog_item
    if catalog_item is None or not catalog_item.track_stock:
        return None
    return move(
        business=checkout_item.business, outlet=checkout_item.outlet, catalog_item=catalog_item,
        movement_type=MovementType.SALE, quantity=-checkout_item.quantity,
        checkout_item=checkout_item, created_by=created_by,
    )


def reverse_sale(sale_movement: StockMovement, *, created_by=None) -> StockMovement:
    """Called from checkout.services.void_checkout."""
    return move(
        business=sale_movement.business, outlet=sale_movement.outlet, catalog_item=sale_movement.catalog_item,
        movement_type=MovementType.REVERSAL, quantity=-sale_movement.quantity,
        checkout_item=sale_movement.checkout_item, reverses_movement=sale_movement, created_by=created_by,
    )
