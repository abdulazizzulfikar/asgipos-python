"""`business.commission_base` (PRD 5.6 / README "commission base of a
consumed deferred package") decides whether a line's commission is earned
on its own `unit_price` (the default, `list_price`) or on the slice of the
original package price it represents (`allocated_value`). A redemption
line's `unit_price` is typically 0 — the customer already paid when they
*bought* the package — so this only shows up on package-redemption lines.
"""

from decimal import Decimal

import pytest

pytestmark = pytest.mark.django_db


@pytest.fixture
def deferred_package_id(api, business, service_item_id):
    package = api.post("/v1/catalog/items", {
        "type": "package", "name": "Grooming package", "price": "150000", "redemption_mode": "deferred",
    }, format="json").json()
    api.post(f"/v1/catalog/items/{package['id']}/components", {
        "component_item_id": service_item_id, "type": "service", "quantity": "3",
    }, format="json")
    return package["id"]


def _purchase_and_redeem(api, outlet_id, customer_id, deferred_package_id, service_item_id, team_member_id):
    """Buys the package, redeems one unit against a team member, completes
    that redemption checkout. Returns (allocated_unit_value, commission_amount).
    """
    purchase_checkout = api.post(
        "/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json"
    ).json()
    sale_item = api.post(f"/v1/checkouts/{purchase_checkout['id']}/items", {
        "catalog_item_id": deferred_package_id, "line_type": "package", "quantity": "1", "unit_price": "150000",
    }, format="json").json()
    purchase = api.post(f"/v1/customers/{customer_id}/packages", {
        "catalog_item_id": deferred_package_id, "checkout_item_id": sale_item["id"],
    }, format="json").json()
    service_component = next(c for c in purchase["components"] if c["remaining"] == "3.00")
    allocated_unit_value = Decimal(service_component["allocated_unit_value"])

    redeem_checkout = api.post(
        "/v1/checkouts", {"outlet_id": outlet_id, "customer_id": customer_id}, format="json"
    ).json()
    redeem_item = api.post(f"/v1/checkouts/{redeem_checkout['id']}/items", {
        "catalog_item_id": service_item_id, "line_type": "service", "quantity": "1", "unit_price": "0",
    }, format="json").json()
    api.put(f"/v1/checkouts/{redeem_checkout['id']}/items/{redeem_item['id']}/team-members", {
        "splits": [{"team_member_id": team_member_id, "share_percent": "100"}],
    }, format="json")
    redeem = api.post(f"/v1/checkouts/{redeem_checkout['id']}/package-redemptions", {
        "package_item_id": service_component["id"], "checkout_item_id": redeem_item["id"], "quantity": "1",
    }, format="json")
    assert redeem.status_code == 201, redeem.content

    complete = api.post(f"/v1/checkouts/{redeem_checkout['id']}/complete")
    assert complete.status_code == 200, complete.content

    import apps.checkout.models as checkout_models

    commission = checkout_models.TeamMemberCommission.objects.get(
        checkout_item_team_member__checkout_item__uuid=redeem_item["id"]
    )
    return allocated_unit_value, commission.amount


def test_list_price_base_earns_zero_commission_on_a_redemption_line(
    api, business, outlet_id, customer_id, deferred_package_id, service_item_id, team_member_id,
):
    """Default `commission_base=list_price`: the redemption line's own
    `unit_price` (0 — already paid at package purchase) is what commission
    is based on, so the team member earns nothing for redeeming it.
    """
    api.post(f"/v1/team/members/{team_member_id}/commission-rates", {
        "catalog_item_id": service_item_id, "rate_percent": "10.00",
    }, format="json")

    _, commission_amount = _purchase_and_redeem(
        api, outlet_id, customer_id, deferred_package_id, service_item_id, team_member_id,
    )
    assert commission_amount == Decimal("0.00")


def test_allocated_value_base_earns_commission_on_the_packages_allocated_price(
    api, business, outlet_id, customer_id, deferred_package_id, service_item_id, team_member_id,
):
    """`commission_base=allocated_value`: commission is instead based on
    this component's slice of the original package price (PRD 5.4's
    `allocated_unit_value`), so redeeming it is no longer a zero-commission
    event for the team member.
    """
    api.post(f"/v1/team/members/{team_member_id}/commission-rates", {
        "catalog_item_id": service_item_id, "rate_percent": "10.00",
    }, format="json")
    patch = api.patch("/v1/business", {"commission_base": "allocated_value"}, format="json")
    assert patch.status_code == 200, patch.content

    allocated_unit_value, commission_amount = _purchase_and_redeem(
        api, outlet_id, customer_id, deferred_package_id, service_item_id, team_member_id,
    )
    expected = (allocated_unit_value * Decimal("10.00") / Decimal("100")).quantize(Decimal("0.01"))
    assert commission_amount == expected
    assert commission_amount > Decimal("0.00")
