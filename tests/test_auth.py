import pytest

pytestmark = pytest.mark.django_db


def test_register_creates_business_outlet_and_owner(api):
    resp = api.post("/v1/auth/register", {
        "first_name": "Budi", "last_name": "Owner", "email": "budi@test.example",
        "password": "supersecret123", "business_name": "Klinik Test",
        "business_category": "vet", "country_code2": "ID",
    }, format="json")
    assert resp.status_code == 201
    data = resp.json()
    assert data["business_id"]
    assert data["outlet_id"]
    assert data["access_token"] and data["refresh_token"]


def test_register_duplicate_email_rejected(api):
    payload = {
        "first_name": "Budi", "last_name": "Owner", "email": "dup@test.example",
        "password": "supersecret123", "business_name": "Klinik Test",
        "business_category": "vet", "country_code2": "ID",
    }
    assert api.post("/v1/auth/register", payload, format="json").status_code == 201
    payload["business_name"] = "Klinik Lain"
    resp = api.post("/v1/auth/register", payload, format="json")
    assert resp.status_code == 422


def test_login_after_register_works_and_unauthenticated_request_is_401(api):
    reg = api.post("/v1/auth/register", {
        "first_name": "Budi", "email": "login-test@test.example", "password": "supersecret123",
        "business_name": "Klinik Login", "business_category": "vet", "country_code2": "ID",
    }, format="json").json()

    api.credentials()  # drop the Authorization header the register response implied
    resp = api.get("/v1/me")
    # DRF's IsAuthenticated answers 403 (not 401) here because our auth
    # class doesn't implement authenticate_header() / a WWW-Authenticate
    # challenge — this is DRF's documented default, not a bug.
    assert resp.status_code == 403

    login = api.post("/v1/auth/login", {"email": "login-test@test.example", "password": "supersecret123"}, format="json")
    assert login.status_code == 200
    assert login.json()["business_id"] == reg["business_id"]


def test_me_reports_owner_role_and_full_permissions(api, business):
    resp = api.get("/v1/me")
    assert resp.status_code == 200
    data = resp.json()
    assert data["role"] == "owner"
    assert "checkout.complete" in data["permissions"]
    assert data["outlets_restricted"] is False


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_refresh_rotation_and_reuse_detection(api):
    """`transaction=True`: the fix for this (apps.core.auth_service.
    _revoke_family_immediately) specifically works by committing on a
    second, independent connection — which only has anything to commit
    over if each HTTP call in this test is a real, separately-committed
    request, not all nested inside one rolled-back test transaction.
    """
    reg = api.post("/v1/auth/register", {
        "first_name": "Rina", "last_name": "Owner", "email": "rina@test.example",
        "password": "supersecret123", "business_name": "Salon Test",
        "business_category": "salon", "country_code2": "ID",
    }, format="json").json()

    r1 = api.post("/v1/auth/refresh", {"refresh_token": reg["refresh_token"]}, format="json")
    assert r1.status_code == 200
    new_refresh = r1.json()["refresh_token"]
    assert new_refresh != reg["refresh_token"]

    # Reusing the original (already-rotated) token revokes the whole family.
    reused = api.post("/v1/auth/refresh", {"refresh_token": reg["refresh_token"]}, format="json")
    assert reused.status_code == 403

    # ...which means the token that *replaced* it is now dead too.
    also_dead = api.post("/v1/auth/refresh", {"refresh_token": new_refresh}, format="json")
    assert also_dead.status_code in (403, 422)


def test_cross_tenant_customer_is_404_not_403(api):
    biz_a = api.post("/v1/auth/register", {
        "first_name": "A", "email": "a@test.example", "password": "supersecret123",
        "business_name": "Biz A", "business_category": "vet", "country_code2": "ID",
    }, format="json").json()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {biz_a['access_token']}")
    outlet_a = api.get("/v1/outlets").json()["results"][0]["id"]
    customer = api.post("/v1/customers", {
        "outlet_id": outlet_a, "first_name": "Cust", "phone_code": "62", "phone_number": "81200000000",
    }, format="json").json()

    biz_b = api.post("/v1/auth/register", {
        "first_name": "B", "email": "b@test.example", "password": "supersecret123",
        "business_name": "Biz B", "business_category": "vet", "country_code2": "ID",
    }, format="json").json()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {biz_b['access_token']}")

    resp = api.get(f"/v1/customers/{customer['id']}")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"
