"""PRD section 8 "Flag alur checkout" — `business.checkout_flow` decides
whether a `team_member` gets any checkout access at all. Under `cashier`
(default) a team member has no checkout permissions whatsoever; under
`provider_draft` they gain `checkout.read` + `checkout.draft` (so they can
draft a service themselves) but never `checkout.complete` or
`payment.create` — those stay with the cashier/manager/owner
(`apps.core.access.role_permissions`).
"""

import uuid

import pytest

pytestmark = pytest.mark.django_db


def _team_member_client(api, business):
    from apps.business.models import Business
    from apps.core.auth_service import issue_token_pair
    from apps.core.models import User
    from apps.member.models import BusinessUser, Role

    biz = Business.objects.get(uuid=business["business_id"])
    user = User.objects.create(
        email=f"tm-{uuid.uuid4().hex[:8]}@example.test", first_name="Team", last_name="Member",
    )
    user.set_password("whatever-not-used")
    user.save(update_fields=["password"])
    member_bu = BusinessUser.all_objects.create(business=biz, user=user, role=Role.TEAM_MEMBER)

    tokens = issue_token_pair(user=user, business_user=member_bu)
    member_api = api.__class__()
    member_api.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access_token']}")
    return member_api, member_bu


def test_cashier_flow_denies_team_member_any_checkout_access(api, business, outlet_id, customer_id):
    member_api, _ = _team_member_client(api, business)

    assert member_api.get("/v1/checkouts").status_code == 403
    created = member_api.post(
        "/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json",
    )
    assert created.status_code == 403


def test_provider_draft_flow_lets_team_member_draft_but_not_complete_or_pay(
    api, business, outlet_id, customer_id, service_item_id,
):
    patch = api.patch("/v1/business", {"checkout_flow": "provider_draft"}, format="json")
    assert patch.status_code == 200, patch.content

    member_api, _ = _team_member_client(api, business)

    assert member_api.get("/v1/checkouts").status_code == 200

    created = member_api.post(
        "/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json",
    )
    assert created.status_code == 201, created.content
    checkout = created.json()

    item = member_api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "100000",
    }, format="json")
    assert item.status_code == 201, item.content

    # checkout.complete and payment.create stay cashier/manager/owner-only,
    # even under provider_draft (PRD 8's "Siapa boleh apa" table).
    pay = member_api.post(f"/v1/checkouts/{checkout['id']}/payments", {
        "payment_method_code": "cash", "amount": "100000",
    }, format="json")
    assert pay.status_code == 403, pay.content

    complete = member_api.post(f"/v1/checkouts/{checkout['id']}/complete")
    assert complete.status_code == 403, complete.content

    # The owner can still take it from there.
    api.put("/v1/payment-methods", {"code": "cash", "is_active": True}, format="json")
    assert api.post(f"/v1/checkouts/{checkout['id']}/payments", {
        "payment_method_code": "cash", "amount": "100000",
    }, format="json").status_code == 201
    assert api.post(f"/v1/checkouts/{checkout['id']}/complete").status_code == 200
