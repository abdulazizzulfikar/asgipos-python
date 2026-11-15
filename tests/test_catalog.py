"""PRD 5.4: catalog items and package components."""

import pytest

pytestmark = pytest.mark.django_db


def test_package_component_must_be_service_or_product_not_another_package(api, business):
    package = api.post("/v1/catalog/items", {
        "type": "package", "name": "Grooming bundle", "price": "100000", "redemption_mode": "immediate",
    }, format="json").json()
    other_package = api.post("/v1/catalog/items", {
        "type": "package", "name": "Other bundle", "price": "50000", "redemption_mode": "immediate",
    }, format="json").json()

    bad = api.post(f"/v1/catalog/items/{package['id']}/components", {
        "component_item_id": other_package["id"], "type": "package", "quantity": "1",
    }, format="json")
    assert bad.status_code in (400, 422)


def test_add_components_to_a_package(api, business, service_item_id, product_item_id):
    package = api.post("/v1/catalog/items", {
        "type": "package", "name": "Grooming bundle", "price": "100000", "redemption_mode": "immediate",
    }, format="json").json()

    svc = api.post(f"/v1/catalog/items/{package['id']}/components", {
        "component_item_id": service_item_id, "type": "service", "quantity": "1",
    }, format="json")
    assert svc.status_code == 201

    prod = api.post(f"/v1/catalog/items/{package['id']}/components", {
        "component_item_id": product_item_id, "type": "product", "quantity": "2",
    }, format="json")
    assert prod.status_code == 201

    components = api.get(f"/v1/catalog/items/{package['id']}/components").json()["results"]
    assert len(components) == 2


def test_package_requires_redemption_mode(api, business):
    resp = api.post("/v1/catalog/items", {"type": "package", "name": "No mode", "price": "1"}, format="json")
    # 400, not 422: this serializer's validate() raises DRF's own
    # serializers.ValidationError rather than apps.core.apperr.
    # ValidationFailed (the 422 convention used for domain checks
    # elsewhere) — a pre-existing minor inconsistency, not something this
    # test should paper over.
    assert resp.status_code == 400


def test_soft_deleted_item_disappears_from_list_but_sku_is_reusable(api, business):
    item = api.post("/v1/catalog/items", {
        "type": "product", "name": "Shampoo", "price": "10000", "sku": "UNIQUE-SKU",
    }, format="json").json()
    api.delete(f"/v1/catalog/items/{item['id']}")

    names = [i["name"] for i in api.get("/v1/catalog/items").json()["results"]]
    assert "Shampoo" not in names

    recreated = api.post("/v1/catalog/items", {
        "type": "product", "name": "Shampoo v2", "price": "12000", "sku": "UNIQUE-SKU",
    }, format="json")
    assert recreated.status_code == 201
