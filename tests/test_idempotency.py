"""PRD 15.5: `Idempotency-Key` on write endpoints — replay, mismatch, and
the "still processing" race (simulated directly against the model since
reproducing real concurrency in a single-threaded test isn't practical)."""

import uuid

import pytest

pytestmark = pytest.mark.django_db


def test_same_key_same_body_replays_the_stored_response(api, business, outlet_id):
    key = str(uuid.uuid4())
    payload = {"name": "Idempotent Outlet", "timezone": "Asia/Jakarta"}
    headers = {"HTTP_IDEMPOTENCY_KEY": key}

    first = api.post("/v1/outlets", payload, format="json", **headers)
    assert first.status_code == 201
    second = api.post("/v1/outlets", payload, format="json", **headers)
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]

    outlets = api.get("/v1/outlets").json()["results"]
    assert sum(1 for o in outlets if o["name"] == "Idempotent Outlet") == 1


def test_same_key_different_body_is_422(api, business):
    key = str(uuid.uuid4())
    headers = {"HTTP_IDEMPOTENCY_KEY": key}
    first = api.post("/v1/outlets", {"name": "A", "timezone": "Asia/Jakarta"}, format="json", **headers)
    assert first.status_code == 201

    second = api.post("/v1/outlets", {"name": "B", "timezone": "Asia/Jakarta"}, format="json", **headers)
    assert second.status_code == 422
    assert second.json()["error"]["code"] == "validation_failed"


def test_concurrent_claim_on_same_key_is_409(api, business):
    """Simulates a second request arriving while the first is still being
    processed: `claim()` is called directly to install the NULL-status
    placeholder a real in-flight request would hold.
    """
    from apps.core import idempotency, tenant
    from apps.member.models import BusinessUser

    business_user = BusinessUser.all_objects.order_by("-id").first()
    tenant.apply_rls(business_id=business_user.business_id)
    key = str(uuid.uuid4())
    record = idempotency.claim(business_user.business_id, key, request_hash_value="whatever")
    assert record is not None

    resp = api.post("/v1/outlets", {"name": "X", "timezone": "Asia/Jakarta"},
                     format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "conflict"
