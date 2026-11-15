"""PRD 5.5: schedule conflicts are rejected at the database level (an
EXCLUDE constraint), not just application logic.
"""

import pytest

pytestmark = pytest.mark.django_db


def _create_appointment(api, outlet_id, start_at, end_at):
    resp = api.post("/v1/appointments", {
        "outlet_id": outlet_id, "source": "walk_in", "start_at": start_at, "end_at": end_at,
    }, format="json")
    assert resp.status_code == 201, resp.content
    return resp.json()


def test_double_booking_same_team_member_overlapping_slots_is_409(
    api, business, outlet_id, service_item_id, team_member_id,
):
    appt1 = _create_appointment(api, outlet_id, "2027-01-10T09:00:00Z", "2027-01-10T10:00:00Z")
    added = api.post(f"/v1/appointments/{appt1['id']}/items", {
        "catalog_item_id": service_item_id, "start_at": "2027-01-10T09:00:00Z", "end_at": "2027-01-10T09:30:00Z",
        "team_members": [{"team_member_id": team_member_id}],
    }, format="json")
    assert added.status_code == 201

    appt2 = _create_appointment(api, outlet_id, "2027-01-10T09:15:00Z", "2027-01-10T09:45:00Z")
    conflict = api.post(f"/v1/appointments/{appt2['id']}/items", {
        "catalog_item_id": service_item_id, "start_at": "2027-01-10T09:15:00Z", "end_at": "2027-01-10T09:45:00Z",
        "team_members": [{"team_member_id": team_member_id}],
    }, format="json")
    assert conflict.status_code == 409


def test_non_overlapping_slots_for_same_team_member_both_succeed(
    api, business, outlet_id, service_item_id, team_member_id,
):
    appt1 = _create_appointment(api, outlet_id, "2027-01-11T09:00:00Z", "2027-01-11T10:00:00Z")
    ok1 = api.post(f"/v1/appointments/{appt1['id']}/items", {
        "catalog_item_id": service_item_id, "start_at": "2027-01-11T09:00:00Z", "end_at": "2027-01-11T09:30:00Z",
        "team_members": [{"team_member_id": team_member_id}],
    }, format="json")
    assert ok1.status_code == 201

    appt2 = _create_appointment(api, outlet_id, "2027-01-11T09:30:00Z", "2027-01-11T10:00:00Z")
    ok2 = api.post(f"/v1/appointments/{appt2['id']}/items", {
        "catalog_item_id": service_item_id, "start_at": "2027-01-11T09:30:00Z", "end_at": "2027-01-11T10:00:00Z",
        "team_members": [{"team_member_id": team_member_id}],
    }, format="json")
    assert ok2.status_code == 201


def test_time_off_blocks_availability_but_not_outside_the_window(api, business, team_member_id):
    time_off = api.post("/v1/team/time-off", {
        "team_member_ids": [team_member_id], "kind": "holiday",
        "start_at": "2027-02-01T00:00:00Z", "end_at": "2027-02-02T00:00:00Z",
    }, format="json")
    assert time_off.status_code == 201

    during = api.get("/v1/team/available", {"start_at": "2027-02-01T10:00:00Z", "end_at": "2027-02-01T11:00:00Z"})
    assert team_member_id not in [m["id"] for m in during.json()["results"]]

    after = api.get("/v1/team/available", {"start_at": "2027-02-03T10:00:00Z", "end_at": "2027-02-03T11:00:00Z"})
    assert team_member_id in [m["id"] for m in after.json()["results"]]
