"""PRD 15.10: max 3 sessions/day, no overlapping sessions, open-session
rejection."""

import pytest

pytestmark = pytest.mark.django_db


def test_cannot_clock_in_twice_without_clocking_out(api, business, outlet_id, team_member_id):
    first = api.post("/v1/attendance/clock-in", {"team_member_id": team_member_id, "outlet_id": outlet_id}, format="json")
    assert first.status_code == 201

    second = api.post("/v1/attendance/clock-in", {"team_member_id": team_member_id, "outlet_id": outlet_id}, format="json")
    assert second.status_code == 409


def test_clock_out_then_clock_in_again_creates_a_second_session(api, business, outlet_id, team_member_id):
    api.post("/v1/attendance/clock-in", {"team_member_id": team_member_id, "outlet_id": outlet_id}, format="json")
    out = api.post("/v1/attendance/clock-out", {"team_member_id": team_member_id}, format="json")
    assert out.status_code == 200

    again = api.post("/v1/attendance/clock-in", {"team_member_id": team_member_id, "outlet_id": outlet_id}, format="json")
    assert again.status_code == 201
    assert again.json()["id"] != out.json()["id"]


def test_fourth_session_in_one_day_is_rejected(api, business, outlet_id, team_member_id):
    for _ in range(3):
        api.post("/v1/attendance/clock-in", {"team_member_id": team_member_id, "outlet_id": outlet_id}, format="json")
        api.post("/v1/attendance/clock-out", {"team_member_id": team_member_id}, format="json")

    fourth = api.post("/v1/attendance/clock-in", {"team_member_id": team_member_id, "outlet_id": outlet_id}, format="json")
    assert fourth.status_code == 409
