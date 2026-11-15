"""apps.business profile GET/PATCH (PRD section 3) — `checkout_flow` and
`commission_base` are the two enum settings a business can tune; any member
may view the profile, but only `business.manage` may change it.
"""

import pytest

pytestmark = pytest.mark.django_db


def test_get_business_profile_returns_defaults(api, business):
    resp = api.get("/v1/business")
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert data["checkout_flow"] == "cashier"
    assert data["commission_base"] == "list_price"
    assert data["id"] == business["business_id"]


def test_owner_can_patch_checkout_flow_and_commission_base(api, business):
    resp = api.patch("/v1/business", {
        "checkout_flow": "provider_draft", "commission_base": "allocated_value",
    }, format="json")
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert data["checkout_flow"] == "provider_draft"
    assert data["commission_base"] == "allocated_value"

    # Persisted, not just echoed back.
    resp = api.get("/v1/business")
    data = resp.json()
    assert data["checkout_flow"] == "provider_draft"
    assert data["commission_base"] == "allocated_value"


def test_patch_can_update_plain_profile_fields_too(api, business):
    resp = api.patch("/v1/business", {"display_name": "Klinik Sehat", "phone": "+6281111111"}, format="json")
    assert resp.status_code == 200, resp.content
    assert resp.json()["display_name"] == "Klinik Sehat"


def test_team_member_can_view_but_not_patch_business_profile(api, business):
    from apps.business.models import Business
    from apps.core.auth_service import issue_token_pair
    from apps.core.models import User
    from apps.member.models import BusinessUser, Role

    biz = Business.objects.get(uuid=business["business_id"])
    user = User.objects.create(email="member-only@example.test", first_name="Team", last_name="Member")
    user.set_password("whatever-not-used")
    user.save(update_fields=["password"])
    member_bu = BusinessUser.all_objects.create(business=biz, user=user, role=Role.TEAM_MEMBER)

    tokens = issue_token_pair(user=user, business_user=member_bu)
    member_api = api.__class__()
    member_api.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access_token']}")

    get_resp = member_api.get("/v1/business")
    assert get_resp.status_code == 200, get_resp.content

    patch_resp = member_api.patch("/v1/business", {"display_name": "Should Not Apply"}, format="json")
    assert patch_resp.status_code == 403, patch_resp.content
