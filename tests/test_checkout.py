"""PRD 5.1/5.2/5.6/5.7: checkout lifecycle, commission freeze, stock
side-effects, and "void requires refunds first".
"""

import pytest

pytestmark = pytest.mark.django_db


def _create_checkout(api, outlet_id, customer_id):
    resp = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json")
    assert resp.status_code == 201, resp.content
    return resp.json()


def test_full_checkout_lifecycle_with_commission_and_stock(
    api, business, outlet_id, customer_id, product_item_id, team_member_id, cash_enabled,
):
    # 10% commission rate on this product for this team member.
    resp = api.post(f"/v1/team/members/{team_member_id}/commission-rates", {
        "catalog_item_id": product_item_id, "rate_percent": "10.00",
    }, format="json")
    assert resp.status_code == 201

    api.post("/v1/stock/receive", {
        "outlet_id": outlet_id, "catalog_item_id": product_item_id, "quantity": "10", "unit_cost": "5000",
    }, format="json")

    checkout = _create_checkout(api, outlet_id, customer_id)
    item = api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": product_item_id, "line_type": "product", "quantity": "3", "unit_price": "25000",
    }, format="json").json()

    split = api.put(f"/v1/checkouts/{checkout['id']}/items/{item['id']}/team-members", {
        "splits": [{"team_member_id": team_member_id, "share_percent": "100"}],
    }, format="json")
    assert split.status_code == 200

    pay = api.post(f"/v1/checkouts/{checkout['id']}/payments", {
        "payment_method_code": "cash", "amount": "75000",
    }, format="json")
    assert pay.status_code == 201
    payment_id = pay.json()["id"]

    completed = api.post(f"/v1/checkouts/{checkout['id']}/complete")
    assert completed.status_code == 200, completed.content
    body = completed.json()
    assert body["status"] == "completed"
    assert body["number"]  # gapless number assigned only now

    stock = api.get("/v1/stock").json()["results"]
    row = next(r for r in stock if r["catalog_item_id"] == product_item_id)
    assert row["quantity"] == "7.00"  # 10 - 3

    commissions = api.get("/v1/reports/commissions").json()["data"]
    row = next(r for r in commissions if r["team_member_id"] == team_member_id)
    assert row["total"] == "7500.00"  # 75000 * 100% * 10%

    # Void requires refunds first.
    blocked = api.post(f"/v1/checkouts/{checkout['id']}/void", {"void_reason": "test"}, format="json")
    assert blocked.status_code == 409

    refund = api.post(f"/v1/payments/{payment_id}/refund", {"amount": "75000", "remark": "test refund"}, format="json")
    assert refund.status_code == 201

    voided = api.post(f"/v1/checkouts/{checkout['id']}/void", {"void_reason": "test"}, format="json")
    assert voided.status_code == 200
    assert voided.json()["status"] == "void"

    stock_after_void = api.get("/v1/stock").json()["results"]
    row = next(r for r in stock_after_void if r["catalog_item_id"] == product_item_id)
    assert row["quantity"] == "10.00"  # restored


def test_cannot_complete_without_payments_equal_to_total(api, business, outlet_id, customer_id, service_item_id):
    checkout = _create_checkout(api, outlet_id, customer_id)
    api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "50000",
    }, format="json")
    resp = api.post(f"/v1/checkouts/{checkout['id']}/complete")
    assert resp.status_code == 409


def test_items_locked_once_pending_payment(api, business, outlet_id, customer_id, service_item_id):
    checkout = _create_checkout(api, outlet_id, customer_id)
    api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "50000",
    }, format="json")
    pending = api.post(f"/v1/checkouts/{checkout['id']}/pending")
    assert pending.status_code == 200

    blocked = api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "50000",
    }, format="json")
    assert blocked.status_code == 409

    reopened = api.post(f"/v1/checkouts/{checkout['id']}/reopen")
    assert reopened.status_code == 200
    unblocked = api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "50000",
    }, format="json")
    assert unblocked.status_code == 201


def test_commission_split_must_total_100(api, business, outlet_id, customer_id, service_item_id, team_member_id):
    checkout = _create_checkout(api, outlet_id, customer_id)
    item = api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "50000",
    }, format="json").json()

    resp = api.put(f"/v1/checkouts/{checkout['id']}/items/{item['id']}/team-members", {
        "splits": [{"team_member_id": team_member_id, "share_percent": "50"}],
    }, format="json")
    assert resp.status_code == 422
