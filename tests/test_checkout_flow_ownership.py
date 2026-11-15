"""PRD section 8's ownership rules for `provider_draft`, the part
tests/test_checkout_flow_permissions.py deliberately left uncovered: a
team member's `checkout.read`/`checkout.draft` only ever reach a draft
they created or are assigned to via the appointment, item deletion is
further restricted to items they personally added, commission splits stay
cashier/manager-only even here, and adding an item auto-creates the team
member's own 100% split.
"""

import uuid

import pytest

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _provider_draft(api, business):
    resp = api.patch("/v1/business", {"checkout_flow": "provider_draft"}, format="json")
    assert resp.status_code == 200, resp.content


def _team_member(api, business, *, first_name="Team"):
    """A TEAM_MEMBER business_user (login) plus its own `team.TeamMember`
    row (the thing `services.auto_assign_team_member`/ownership checks key
    off), and an authenticated client for it.
    """
    from apps.business.models import Business
    from apps.core.auth_service import issue_token_pair
    from apps.core.models import User
    from apps.member.models import BusinessUser, Role
    from apps.team.models import TeamMember

    biz = Business.objects.get(uuid=business["business_id"])
    user = User.objects.create(
        email=f"tm-{uuid.uuid4().hex[:8]}@example.test", first_name=first_name, last_name="Member",
    )
    user.set_password("whatever-not-used")
    user.save(update_fields=["password"])
    member_bu = BusinessUser.all_objects.create(business=biz, user=user, role=Role.TEAM_MEMBER)
    team_member = TeamMember.objects.create(business=biz, business_user=member_bu, first_name=first_name)

    tokens = issue_token_pair(user=user, business_user=member_bu)
    member_api = api.__class__()
    member_api.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access_token']}")
    return member_api, member_bu, team_member


def test_adding_an_item_as_team_member_auto_creates_a_full_commission_split(
    api, business, outlet_id, customer_id, service_item_id,
):
    member_api, _, team_member = _team_member(api, business)

    checkout = member_api.post(
        "/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json",
    ).json()
    item = member_api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "100000",
    }, format="json").json()

    splits = item["team_members"]
    assert len(splits) == 1
    assert splits[0]["team_member_id"] == str(team_member.uuid)
    assert splits[0]["share_percent"] == "100.00"


def test_team_member_cannot_see_or_touch_another_team_members_draft(
    api, business, outlet_id, customer_id, service_item_id,
):
    member_a, bu_a, _ = _team_member(api, business, first_name="A")
    member_b, bu_b, _ = _team_member(api, business, first_name="B")

    checkout = member_a.post(
        "/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json",
    ).json()
    item = member_a.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "100000",
    }, format="json").json()

    # B doesn't even see A's draft in the list, nor by id, nor can touch its items.
    assert checkout["id"] not in [c["id"] for c in member_b.get("/v1/checkouts").json()["results"]]
    assert member_b.get(f"/v1/checkouts/{checkout['id']}").status_code == 404
    assert member_b.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "50000",
    }, format="json").status_code == 404
    assert member_b.delete(f"/v1/checkouts/{checkout['id']}/items/{item['id']}").status_code == 404

    # A, naturally, can still see and use their own draft.
    assert checkout["id"] in [c["id"] for c in member_a.get("/v1/checkouts").json()["results"]]
    assert member_a.get(f"/v1/checkouts/{checkout['id']}").status_code == 200


def test_team_member_can_only_delete_items_they_personally_added(
    api, business, outlet_id, customer_id, service_item_id, product_item_id,
):
    member_api, member_bu, _ = _team_member(api, business)

    checkout = member_api.post(
        "/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json",
    ).json()
    own_item = member_api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "100000",
    }, format="json").json()

    # The cashier/owner adds a second item to the same (shared) draft.
    cashier_item = api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": product_item_id, "line_type": "product", "quantity": "1", "unit_price": "25000",
    }, format="json").json()

    # The team member can't delete the cashier's item, even though the
    # checkout itself is theirs...
    assert member_api.delete(f"/v1/checkouts/{checkout['id']}/items/{cashier_item['id']}").status_code == 404
    # ...but can delete their own.
    assert member_api.delete(f"/v1/checkouts/{checkout['id']}/items/{own_item['id']}").status_code == 204


def test_team_member_cannot_set_commission_splits(
    api, business, outlet_id, customer_id, service_item_id, team_member_id,
):
    member_api, _, _ = _team_member(api, business)

    checkout = member_api.post(
        "/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json",
    ).json()
    item = member_api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "100000",
    }, format="json").json()

    resp = member_api.put(f"/v1/checkouts/{checkout['id']}/items/{item['id']}/team-members", {
        "splits": [{"team_member_id": team_member_id, "share_percent": "100"}],
    }, format="json")
    assert resp.status_code == 403, resp.content

    # The cashier/owner still can.
    assert api.put(f"/v1/checkouts/{checkout['id']}/items/{item['id']}/team-members", {
        "splits": [{"team_member_id": team_member_id, "share_percent": "100"}],
    }, format="json").status_code == 200


def test_activity_log_records_team_member_item_add_and_delete(
    api, business, outlet_id, customer_id, service_item_id,
):
    from apps.audit.models import ActivityLog

    member_api, _, _ = _team_member(api, business)

    checkout = member_api.post(
        "/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json",
    ).json()
    item = member_api.post(f"/v1/checkouts/{checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "100000",
    }, format="json").json()
    member_api.delete(f"/v1/checkouts/{checkout['id']}/items/{item['id']}")

    actions = set(ActivityLog.objects.values_list("action", flat=True))
    assert "checkout_item.create_by_team_member" in actions
    assert "checkout_item.delete_by_team_member" in actions
