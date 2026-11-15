"""PRD section 10: the remaining apps.report queries (sales, cash,
open-deposits, commissions, performance, packages, voids-refunds). The
wallet and stock-expiry reports are already covered in
tests/test_stock_and_reports.py.
"""

from decimal import Decimal

import pytest

pytestmark = pytest.mark.django_db


def _complete_checkout(api, outlet_id, customer_id, service_item_id, *, price="800000", pay=None):
    """Creates, pays, and completes a checkout; returns its id. `pay`
    defaults to the full price (a straightforward sale); pass a smaller
    amount plus a follow-up payment to model a deposit (PRD 10's DP
    example).
    """
    checkout = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json").json()
    api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": price,
    }, format="json")
    api.post(f"/v1/checkouts/{checkout['id']}/payments", {
        "payment_method_code": "cash", "amount": pay or price,
    }, format="json")
    return checkout


@pytest.fixture
def cash(api, business):
    resp = api.put("/v1/payment-methods", {"code": "cash", "is_active": True}, format="json")
    assert resp.status_code == 200


def test_sales_report_excludes_dp_and_groups_by_category(
    api, business, cash, outlet_id, customer_id, service_item_id,
):
    checkout = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json").json()
    api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "800000",
    }, format="json")
    # A deposit on a still-draft checkout: must not count as a sale yet.
    api.post(f"/v1/checkouts/{checkout['id']}/payments", {"payment_method_code": "cash", "amount": "500000"}, format="json")
    assert api.get("/v1/reports/sales").json()["grand_total"] == "0"

    api.post(f"/v1/checkouts/{checkout['id']}/payments", {"payment_method_code": "cash", "amount": "300000"}, format="json")
    completed = api.post(f"/v1/checkouts/{checkout['id']}/complete")
    assert completed.status_code == 200

    sales = api.get("/v1/reports/sales")
    assert sales.json()["grand_total"] == "800000.00"

    by_category = api.get("/v1/reports/sales", {"group": "category"}).json()
    assert sum(float(r["total"]) for r in by_category["data"]) == 800000.0


def test_cash_report_matches_the_prd_dp_example(
    api, business, cash, outlet_id, customer_id, service_item_id,
):
    """PRD 10's worked example: a 500k deposit on day 12, completed day 15
    at 800k total. Cash report: day12=500k, day15=300k. Sales: day15=800k.
    Here both payments happen "on the same day" (no clock control in a
    test), so the assertion is on cash *totals*, not per-day buckets — the
    DP + completion payment summing to the full 800k either way.
    """
    checkout = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json").json()
    api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "800000",
    }, format="json")
    api.post(f"/v1/checkouts/{checkout['id']}/payments", {"payment_method_code": "cash", "amount": "500000"}, format="json")
    api.post(f"/v1/checkouts/{checkout['id']}/payments", {"payment_method_code": "cash", "amount": "300000"}, format="json")
    api.post(f"/v1/checkouts/{checkout['id']}/complete")

    cash_report = api.get("/v1/reports/cash").json()
    assert cash_report["gross_total"] == "800000.00"
    row = next(r for r in cash_report["data"] if r["method"] == "cash")
    assert row["total"] == "800000.00"


def test_cash_report_includes_refunds_as_negative_and_expense_cash_out(
    api, business, cash, outlet_id, customer_id, service_item_id,
):
    checkout = _complete_checkout(api, outlet_id, customer_id, service_item_id, price="100000")
    import apps.checkout.models as checkout_models

    payment = checkout_models.Payment.objects.get(checkout__uuid=checkout["id"])

    refund = api.post(f"/v1/payments/{payment.uuid}/refund", {"amount": "40000", "remark": "partial refund"}, format="json")
    assert refund.status_code == 201

    category_id = api.get("/v1/expense-categories").json()["results"][0]["id"]
    api.post("/v1/expenses", {
        "outlet_id": outlet_id, "expense_category_id": category_id, "title": "Snacks",
        "amount": "10000", "spent_at": "2027-01-01T08:00:00Z", "payment_method_code": "cash",
    }, format="json")

    report = api.get("/v1/reports/cash").json()
    assert report["gross_total"] == "60000.00"  # 100000 - 40000 refund
    assert report["expense_cash_out"] == "-10000.00"
    assert report["net_cash_after_expenses"] == "50000.00"


def test_open_deposits_report_lists_unresolved_deposits_per_customer(
    api, business, cash, outlet_id, customer_id, service_item_id,
):
    checkout = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json").json()
    api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "800000",
    }, format="json")
    api.post(f"/v1/checkouts/{checkout['id']}/payments", {"payment_method_code": "cash", "amount": "500000"}, format="json")

    report = api.get("/v1/reports/open-deposits").json()
    assert report["total"] == "500000.00"
    row = next(r for r in report["data"] if r["customer_id"] == customer_id)
    assert row["customer_total"] == "500000.00"

    # Completing the checkout resolves the deposit.
    api.post(f"/v1/checkouts/{checkout['id']}/payments", {"payment_method_code": "cash", "amount": "300000"}, format="json")
    api.post(f"/v1/checkouts/{checkout['id']}/complete")
    after = api.get("/v1/reports/open-deposits").json()
    assert after["total"] == "0"


def test_commission_report_excludes_void_and_restricts_team_member_to_own_rows(
    api, business, cash, outlet_id, customer_id, service_item_id, team_member_id,
):
    rate = api.post(f"/v1/team/members/{team_member_id}/commission-rates", {
        "catalog_item_id": service_item_id, "rate_percent": "10.00",
    }, format="json")
    assert rate.status_code == 201

    checkout = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json").json()
    item = api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "100000",
    }, format="json").json()
    api.put(f"/v1/checkouts/{checkout['id']}/items/{item['id']}/team-members", {
        "splits": [{"team_member_id": team_member_id, "share_percent": "100"}],
    }, format="json")
    api.post(f"/v1/checkouts/{checkout['id']}/payments", {"payment_method_code": "cash", "amount": "100000"}, format="json")
    api.post(f"/v1/checkouts/{checkout['id']}/complete")

    report = api.get("/v1/reports/commissions").json()
    row = next(r for r in report["data"] if r["team_member_id"] == team_member_id)
    assert row["total"] == "10000.00"
    assert row["count"] == 1

    # Refund then void: the earned commission flips to void and drops out.
    import apps.checkout.models as checkout_models

    payment_row = checkout_models.Payment.objects.get(checkout__uuid=checkout["id"])
    api.post(f"/v1/payments/{payment_row.uuid}/refund", {"amount": "100000", "remark": "refund"}, format="json")
    api.post(f"/v1/checkouts/{checkout['id']}/void", {"void_reason": "customer cancelled"}, format="json")

    after_void = api.get("/v1/reports/commissions").json()
    assert not any(r["team_member_id"] == team_member_id for r in after_void["data"])


def test_performance_report_counts_sales_per_team_member(
    api, business, cash, outlet_id, customer_id, service_item_id, team_member_id,
):
    checkout = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json").json()
    item = api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "200000",
    }, format="json").json()
    api.put(f"/v1/checkouts/{checkout['id']}/items/{item['id']}/team-members", {
        "splits": [{"team_member_id": team_member_id, "share_percent": "100"}],
    }, format="json")
    api.post(f"/v1/checkouts/{checkout['id']}/payments", {"payment_method_code": "cash", "amount": "200000"}, format="json")
    api.post(f"/v1/checkouts/{checkout['id']}/complete")

    report = api.get("/v1/reports/performance").json()
    row = next(r for r in report["data"] if r["team_member_id"] == team_member_id)
    assert row["sales_amount"] == "200000.00"
    assert row["service_count"] == 1


def test_voids_refunds_report_lists_both(
    api, business, cash, outlet_id, customer_id, service_item_id,
):
    checkout = _complete_checkout(api, outlet_id, customer_id, service_item_id, price="50000")
    import apps.checkout.models as checkout_models

    payment_row = checkout_models.Payment.objects.get(checkout__uuid=checkout["id"])
    api.post(f"/v1/payments/{payment_row.uuid}/refund", {"amount": "50000", "remark": "customer cancelled"}, format="json")
    api.post(f"/v1/checkouts/{checkout['id']}/void", {"void_reason": "customer cancelled"}, format="json")

    report = api.get("/v1/reports/voids-refunds").json()
    assert any(v["checkout_id"] == checkout["id"] for v in report["voids"])
    assert any(r["remark"] == "customer cancelled" and r["amount"] == "-50000.00" for r in report["refunds"])


@pytest.fixture
def deferred_package_id(api, business, service_item_id, product_item_id):
    package = api.post("/v1/catalog/items", {
        "type": "package", "name": "Grooming package", "price": "150000", "redemption_mode": "deferred",
    }, format="json").json()
    api.post(f"/v1/catalog/items/{package['id']}/components", {
        "component_item_id": service_item_id, "type": "service", "quantity": "3",
    }, format="json")
    api.post(f"/v1/catalog/items/{package['id']}/components", {
        "component_item_id": product_item_id, "type": "product", "quantity": "2",
    }, format="json")
    return package["id"]


def test_purchase_deferred_package_then_redeem_and_report_remaining(
    api, business, outlet_id, customer_id, deferred_package_id, service_item_id,
):
    checkout = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json").json()
    sale_item = api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": deferred_package_id, "line_type": "package", "quantity": "1", "unit_price": "150000",
    }, format="json").json()

    purchase = api.post(f"/v1/customers/{customer_id}/packages", {
        "catalog_item_id": deferred_package_id, "checkout_item_id": sale_item["id"],
    }, format="json")
    assert purchase.status_code == 201, purchase.content
    components = purchase.json()["components"]
    service_component = next(c for c in components if c["remaining"] == "3.00")
    assert service_component["allocated_unit_value"]  # proportionally allocated, non-zero

    listed = api.get(f"/v1/customers/{customer_id}/packages").json()
    assert len(listed) == 1

    # Redeem one unit against a fresh checkout item for that service.
    redeem_checkout = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json").json()
    redeem_item = api.post(f"/v1/checkouts/{redeem_checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "0",
    }, format="json").json()

    redeem = api.post(f"/v1/checkouts/{redeem_checkout['id']}/package-redemptions", {
        "package_item_id": service_component["id"], "checkout_item_id": redeem_item["id"], "quantity": "1",
    }, format="json")
    assert redeem.status_code == 201

    after = api.get(f"/v1/customers/{customer_id}/packages").json()
    remaining_now = next(
        c["remaining"] for p in after for c in p["components"] if c["id"] == service_component["id"]
    )
    assert remaining_now == "2.00"

    report = api.get("/v1/reports/packages").json()
    row = next(r for r in report["data"] if r["remaining"] == "2.00")
    assert row["customer_id"] == customer_id


def test_cannot_redeem_more_than_the_remaining_allowance(
    api, business, outlet_id, customer_id, deferred_package_id, service_item_id,
):
    checkout = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json").json()
    sale_item = api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": deferred_package_id, "line_type": "package", "quantity": "1", "unit_price": "150000",
    }, format="json").json()
    purchase = api.post(f"/v1/customers/{customer_id}/packages", {
        "catalog_item_id": deferred_package_id, "checkout_item_id": sale_item["id"],
    }, format="json").json()
    service_component = next(c for c in purchase["components"] if c["remaining"] == "3.00")

    redeem_checkout = api.post("/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json").json()
    redeem_item = api.post(f"/v1/checkouts/{redeem_checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "0",
    }, format="json").json()

    too_much = api.post(f"/v1/checkouts/{redeem_checkout['id']}/package-redemptions", {
        "package_item_id": service_component["id"], "checkout_item_id": redeem_item["id"], "quantity": "99",
    }, format="json")
    assert too_much.status_code == 409
