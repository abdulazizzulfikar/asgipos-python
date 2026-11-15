"""PRD 5.6/7: team members + outlet assignment, and business membership
(invite, update, permissions, owner protections)."""

import pytest

pytestmark = pytest.mark.django_db


def test_team_member_outlet_assignment(api, business, outlet_id):
    tm = api.post("/v1/team/members", {"first_name": "Dr. X", "is_bookable": True}, format="json").json()
    assert tm["outlets"] == []

    updated = api.put(f"/v1/team/members/{tm['id']}", {
        "first_name": "Dr. X", "outlet_ids": [outlet_id],
    }, format="json")
    assert updated.status_code == 200
    assert updated.json()["outlets"] == [outlet_id]


def test_team_member_soft_delete(api, business):
    tm = api.post("/v1/team/members", {"first_name": "Temp"}, format="json").json()
    assert api.delete(f"/v1/team/members/{tm['id']}").status_code == 204
    assert tm["id"] not in [m["id"] for m in api.get("/v1/team/members").json()["results"]]


def test_invite_member_and_set_role(api, business):
    invite = api.post("/v1/members", {
        "email": "cashier@example.test", "first_name": "Cash", "role": "cashier",
    }, format="json")
    assert invite.status_code == 201
    assert invite.json()["role"] == "cashier"

    members = api.get("/v1/members").json()["results"]
    assert any(m["email"] == "cashier@example.test" for m in members)


def test_cannot_invite_same_email_twice(api, business):
    payload = {"email": "dup-member@example.test", "first_name": "A", "role": "cashier"}
    assert api.post("/v1/members", payload, format="json").status_code == 201
    assert api.post("/v1/members", payload, format="json").status_code == 422


def test_owner_membership_cannot_be_changed(api, business):
    owner = next(m for m in api.get("/v1/members").json()["results"] if m["role"] == "owner")
    resp = api.patch(f"/v1/members/{owner['id']}", {"role": "manager"}, format="json")
    assert resp.status_code == 403


def test_member_permissions_grant(api, business):
    member = api.post("/v1/members", {
        "email": "granted@example.test", "first_name": "G", "role": "cashier",
    }, format="json").json()

    resp = api.put(f"/v1/members/{member['id']}/permissions", {
        "codes": ["payment.refund"],
    }, format="json")
    assert resp.status_code == 200


def test_member_permissions_rejects_unknown_code(api, business):
    member = api.post("/v1/members", {
        "email": "bad-perm@example.test", "first_name": "B", "role": "cashier",
    }, format="json").json()

    resp = api.put(f"/v1/members/{member['id']}/permissions", {
        "codes": ["not.a.real.permission"],
    }, format="json")
    assert resp.status_code == 422
