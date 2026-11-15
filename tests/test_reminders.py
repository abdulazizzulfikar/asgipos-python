"""PRD 15.2: due-date reminders, fields only."""

import pytest

pytestmark = pytest.mark.django_db


@pytest.fixture
def subject_id(api, business, customer_id):
    resp = api.post(f"/v1/customers/{customer_id}/subjects", {
        "type": "pet", "subtype": "cat", "name": "Mimi",
    }, format="json")
    assert resp.status_code == 201
    return resp.json()["id"]


def test_create_and_list_due_reminders(api, business, subject_id):
    resp = api.post("/v1/reminders", {
        "subject_id": subject_id, "kind": "vaccine_booster", "title": "Booster",
        "due_date": "2027-01-01",
    }, format="json")
    assert resp.status_code == 201

    pending = api.get("/v1/reminders", {"status": "pending"}).json()["results"]
    assert len(pending) == 1
    assert pending[0]["customer_name"]


def test_mark_reminder_done(api, business, subject_id):
    reminder = api.post("/v1/reminders", {
        "subject_id": subject_id, "kind": "follow_up", "title": "Follow up",
        "due_date": "2027-01-01",
    }, format="json").json()

    done = api.put(f"/v1/reminders/{reminder['id']}/status", {"status": "done"}, format="json")
    assert done.status_code == 200
    assert done.json()["status"] == "done"
    assert done.json()["done_at"]

    pending = api.get("/v1/reminders", {"status": "pending"}).json()["results"]
    assert reminder["id"] not in [r["id"] for r in pending]
