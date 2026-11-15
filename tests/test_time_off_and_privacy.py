"""PRD 15.1's `affected_appointments` warning (filing time off flags any
appointment the team member is already booked on, without blocking the
time off itself) and PRD 9/15.6's customer anonymize/export endpoints —
all implemented but, until now, untested.
"""

import pytest

pytestmark = pytest.mark.django_db


def test_filing_time_off_reports_affected_appointments_without_blocking_it(
    api, business, outlet_id, service_item_id, team_member_id,
):
    appt = api.post("/v1/appointments", {
        "outlet_id": outlet_id, "source": "walk_in",
        "start_at": "2027-03-10T09:00:00Z", "end_at": "2027-03-10T10:00:00Z",
    }, format="json").json()
    api.post(f"/v1/appointments/{appt['id']}/items", {
        "catalog_item_id": service_item_id, "start_at": "2027-03-10T09:00:00Z", "end_at": "2027-03-10T09:30:00Z",
        "team_members": [{"team_member_id": team_member_id}],
    }, format="json")

    # Overlaps the appointment above.
    time_off = api.post("/v1/team/time-off", {
        "team_member_ids": [team_member_id], "kind": "sick",
        "start_at": "2027-03-10T00:00:00Z", "end_at": "2027-03-11T00:00:00Z",
    }, format="json")
    assert time_off.status_code == 201, time_off.content
    assert time_off.json()["affected_appointments"] == [appt["id"]]

    # Not blocked — the time off itself is still created.
    assert len(time_off.json()["created"]) == 1

    # A non-overlapping time off reports nothing.
    clear = api.post("/v1/team/time-off", {
        "team_member_ids": [team_member_id], "kind": "sick",
        "start_at": "2027-04-01T00:00:00Z", "end_at": "2027-04-02T00:00:00Z",
    }, format="json")
    assert clear.json()["affected_appointments"] == []


def test_filing_time_off_ignores_cancelled_appointments(
    api, business, outlet_id, service_item_id, team_member_id,
):
    appt = api.post("/v1/appointments", {
        "outlet_id": outlet_id, "source": "walk_in",
        "start_at": "2027-03-15T09:00:00Z", "end_at": "2027-03-15T10:00:00Z",
    }, format="json").json()
    api.post(f"/v1/appointments/{appt['id']}/items", {
        "catalog_item_id": service_item_id, "start_at": "2027-03-15T09:00:00Z", "end_at": "2027-03-15T09:30:00Z",
        "team_members": [{"team_member_id": team_member_id}],
    }, format="json")
    cancel = api.post(f"/v1/appointments/{appt['id']}/status", {
        "status": "cancelled", "cancel_reason": "customer no-show",
    }, format="json")
    assert cancel.status_code == 200, cancel.content

    time_off = api.post("/v1/team/time-off", {
        "team_member_ids": [team_member_id], "kind": "sick",
        "start_at": "2027-03-15T00:00:00Z", "end_at": "2027-03-16T00:00:00Z",
    }, format="json")
    assert time_off.json()["affected_appointments"] == []


def test_anonymize_redacts_pii_and_deactivates_the_customer(api, business, outlet_id, customer_id):
    resp = api.post(f"/v1/customers/{customer_id}/anonymize")
    assert resp.status_code == 200, resp.content
    assert resp.json()["anonymized"] is True

    customer = api.get(f"/v1/customers/{customer_id}").json()
    assert customer["first_name"] == "Redacted"
    assert customer["is_active"] is False


def test_export_returns_the_customers_own_data(api, business, outlet_id, customer_id):
    resp = api.get(f"/v1/customers/{customer_id}/export")
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert data["customer"]["id"] == customer_id
    assert data["subjects"] == []
