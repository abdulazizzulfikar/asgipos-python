"""PRD 15.9: expense categories (seeded on signup), create/void, summary."""

import pytest

pytestmark = pytest.mark.django_db


def test_default_categories_seeded_on_signup(api, business):
    names = {c["name"] for c in api.get("/v1/expense-categories").json()["results"]}
    assert names == {"Sewa", "Listrik dan air", "Perlengkapan", "Transportasi", "Lain-lain"}


def test_create_expense_and_cannot_edit_amount_or_date(api, business, outlet_id):
    category_id = api.get("/v1/expense-categories").json()["results"][0]["id"]
    expense = api.post("/v1/expenses", {
        "outlet_id": outlet_id, "expense_category_id": category_id, "title": "Lightbulb",
        "amount": "150000", "spent_at": "2027-01-01T08:00:00Z",
    }, format="json")
    assert expense.status_code == 201
    expense_id = expense.json()["id"]

    updated = api.put(f"/v1/expenses/{expense_id}", {
        "outlet_id": outlet_id, "expense_category_id": category_id, "title": "Lightbulb (edited)",
        "amount": "999999", "spent_at": "2099-01-01T08:00:00Z",
    }, format="json")
    assert updated.status_code == 200
    body = updated.json()
    assert body["title"] == "Lightbulb (edited)"
    assert body["amount"] == "150000.00"  # unchanged
    assert body["spent_at"] == "2027-01-01T08:00:00Z"  # unchanged


def test_void_expense_then_cannot_edit_again(api, business, outlet_id):
    category_id = api.get("/v1/expense-categories").json()["results"][0]["id"]
    expense = api.post("/v1/expenses", {
        "outlet_id": outlet_id, "expense_category_id": category_id, "title": "Mistake",
        "amount": "50000", "spent_at": "2027-01-01T08:00:00Z",
    }, format="json").json()

    voided = api.post(f"/v1/expenses/{expense['id']}/void", {"void_reason": "wrong amount"}, format="json")
    assert voided.status_code == 200
    assert voided.json()["status"] == "void"

    blocked = api.put(f"/v1/expenses/{expense['id']}", {
        "outlet_id": outlet_id, "expense_category_id": category_id, "title": "Try again",
        "amount": "50000", "spent_at": "2027-01-01T08:00:00Z",
    }, format="json")
    assert blocked.status_code == 409


def test_summary_separates_expenses_from_stock_receiving(api, business, outlet_id, product_item_id):
    category_id = api.get("/v1/expense-categories").json()["results"][0]["id"]
    api.post("/v1/expenses", {
        "outlet_id": outlet_id, "expense_category_id": category_id, "title": "Rent",
        "amount": "1000000", "spent_at": "2027-01-01T08:00:00Z",
    }, format="json")
    api.post("/v1/stock/receive", {
        "outlet_id": outlet_id, "catalog_item_id": product_item_id, "quantity": "10", "unit_cost": "5000",
    }, format="json")

    summary = api.get("/v1/expenses/summary").json()
    assert sum(float(row["total"]) for row in summary["data"]) == 1000000.0
    assert summary["stock_receipts"]["total"] == "50000.0000"
    assert summary["stock_receipts"]["count"] == 1
