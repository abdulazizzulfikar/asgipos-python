import uuid

import pytest
from rest_framework.test import APIClient


@pytest.fixture
def api():
    return APIClient()


def _register(api, *, business_category="vet", plan_code=None):
    """Registers a fresh business + owner, returns (api, tokens_dict).
    `api` comes back with the Authorization header already set.
    """
    email = f"owner-{uuid.uuid4().hex[:12]}@example.test"
    resp = api.post("/v1/auth/register", {
        "first_name": "Owner", "last_name": "Test", "email": email,
        "password": "supersecret123", "business_name": f"Biz {uuid.uuid4().hex[:8]}",
        "business_category": business_category, "country_code2": "ID",
    }, format="json")
    assert resp.status_code == 201, resp.content
    data = resp.json()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access_token']}")

    if plan_code:
        from apps.business.models import Business
        from apps.member.models import BusinessEntitlement

        business = Business.objects.get(uuid=data["business_id"])
        BusinessEntitlement.all_objects.filter(business=business).update(plan_code=plan_code)
        # perm_version-independent: plan is re-read fresh every request, no new token needed.

    return data


@pytest.fixture
def business(api, db):
    """A fresh business on the `clinic` plan (every module included) with
    its owner authenticated on `api`. Returns the register response body.
    """
    return _register(api, plan_code="clinic")


@pytest.fixture
def outlet_id(api, business):
    resp = api.get("/v1/outlets")
    assert resp.status_code == 200
    return resp.json()["results"][0]["id"]


@pytest.fixture
def service_item_id(api, business):
    resp = api.post("/v1/catalog/items", {"type": "service", "name": "Grooming", "price": "50000"}, format="json")
    assert resp.status_code == 201, resp.content
    return resp.json()["id"]


@pytest.fixture
def product_item_id(api, business):
    resp = api.post("/v1/catalog/items", {
        "type": "product", "name": "Shampoo", "price": "25000",
        "track_stock": True, "sku": uuid.uuid4().hex[:10], "unit": "bottle",
    }, format="json")
    assert resp.status_code == 201, resp.content
    return resp.json()["id"]


@pytest.fixture
def team_member_id(api, business):
    resp = api.post("/v1/team/members", {"first_name": "Dr. Test", "is_bookable": True}, format="json")
    assert resp.status_code == 201, resp.content
    return resp.json()["id"]


@pytest.fixture
def customer_id(api, business, outlet_id):
    resp = api.post("/v1/customers", {
        "outlet_id": outlet_id, "first_name": "Cust", "last_name": "Test",
        "phone_code": "62", "phone_number": str(uuid.uuid4().int)[:10],
    }, format="json")
    assert resp.status_code == 201, resp.content
    return resp.json()["id"]


@pytest.fixture
def cash_enabled(api, business):
    resp = api.put("/v1/payment-methods", {"code": "cash", "is_active": True}, format="json")
    assert resp.status_code == 200, resp.content
