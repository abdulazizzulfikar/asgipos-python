"""PRD 5.7/10/15.3: stock receive/adjust (negative allowed), reports."""

import pytest

pytestmark = pytest.mark.django_db


def test_receive_and_adjust_allows_negative_balance(api, business, outlet_id, product_item_id):
    api.post("/v1/stock/receive", {
        "outlet_id": outlet_id, "catalog_item_id": product_item_id, "quantity": "5", "unit_cost": "1000",
    }, format="json")
    adjust = api.post("/v1/stock/adjust", {
        "outlet_id": outlet_id, "catalog_item_id": product_item_id, "quantity": "-20", "remark": "damaged",
    }, format="json")
    assert adjust.status_code == 201

    row = next(r for r in api.get("/v1/stock").json()["results"] if r["catalog_item_id"] == product_item_id)
    assert row["quantity"] == "-15.00"  # negative allowed, not blocked (PRD 5.7)


def test_low_stock_flag(api, business, outlet_id):
    low_item = api.post("/v1/catalog/items", {
        "type": "product", "name": "Low stock item", "price": "1000",
        "track_stock": True, "sku": "LOW-1", "unit": "unit", "min_stock": "10",
    }, format="json").json()
    api.post("/v1/stock/receive", {
        "outlet_id": outlet_id, "catalog_item_id": low_item["id"], "quantity": "3",
    }, format="json")

    row = next(r for r in api.get("/v1/stock").json()["results"] if r["catalog_item_id"] == low_item["id"])
    assert row["low_stock"] is True


def test_stock_expiry_report_lists_receive_rows_with_expiry(api, business, outlet_id, product_item_id):
    api.post("/v1/stock/receive", {
        "outlet_id": outlet_id, "catalog_item_id": product_item_id, "quantity": "5",
        "batch_no": "B-001", "expiry_date": "2028-01-01",
    }, format="json")

    rows = api.get("/v1/reports/stock-expiry").json()["data"]
    assert any(r["batch_no"] == "B-001" and r["expiry_date"] == "2028-01-01" for r in rows)


def test_wallet_report_totals_the_liability(api, business, outlet_id, customer_id):
    checkout = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json").json()
    item = api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "description": "Top-up", "line_type": "topup", "quantity": "1", "unit_price": "75000",
    }, format="json").json()
    api.post(f"/v1/customers/{customer_id}/wallet/topup", {
        "amount": "75000", "checkout_item_id": item["id"],
    }, format="json")

    report = api.get("/v1/reports/wallet").json()
    assert report["total_liability"] == "75000.00"
