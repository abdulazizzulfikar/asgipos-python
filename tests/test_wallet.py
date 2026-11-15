"""PRD 5.3: wallet ledger — balance tracking, never goes negative."""

import pytest

pytestmark = pytest.mark.django_db


def _topup_checkout_item(api, outlet_id, customer_id, amount="100000"):
    checkout = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json").json()
    item = api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "description": "Wallet top-up", "line_type": "topup", "quantity": "1", "unit_price": amount,
    }, format="json").json()
    return item["id"]


def test_topup_then_adjust_then_refund(api, business, outlet_id, customer_id):
    checkout_item_id = _topup_checkout_item(api, outlet_id, customer_id)

    topup = api.post(f"/v1/customers/{customer_id}/wallet/topup", {
        "amount": "100000", "checkout_item_id": checkout_item_id,
    }, format="json")
    assert topup.status_code == 201
    assert api.get(f"/v1/customers/{customer_id}/wallet").json()["balance"] == "100000.00"

    adjust = api.post(f"/v1/customers/{customer_id}/wallet/adjust", {
        "amount": "-20000", "remark": "correction",
    }, format="json")
    assert adjust.status_code == 201
    assert api.get(f"/v1/customers/{customer_id}/wallet").json()["balance"] == "80000.00"

    refund = api.post(f"/v1/customers/{customer_id}/wallet/refund", {
        "amount": "30000", "remark": "customer asked for it back",
    }, format="json")
    assert refund.status_code == 201
    assert api.get(f"/v1/customers/{customer_id}/wallet").json()["balance"] == "50000.00"


def test_adjust_cannot_drive_balance_negative(api, business, outlet_id, customer_id):
    checkout_item_id = _topup_checkout_item(api, outlet_id, customer_id, amount="10000")
    api.post(f"/v1/customers/{customer_id}/wallet/topup", {
        "amount": "10000", "checkout_item_id": checkout_item_id,
    }, format="json")

    resp = api.post(f"/v1/customers/{customer_id}/wallet/adjust", {
        "amount": "-999999", "remark": "too much",
    }, format="json")
    assert resp.status_code == 409
    assert api.get(f"/v1/customers/{customer_id}/wallet").json()["balance"] == "10000.00"


def test_refund_requires_remark(api, business, outlet_id, customer_id):
    resp = api.post(f"/v1/customers/{customer_id}/wallet/refund", {"amount": "1000"}, format="json")
    assert resp.status_code in (400, 422)
