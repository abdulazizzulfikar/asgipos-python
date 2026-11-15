"""PRD 5.8/9: service records, attachments, sharing, EXIF stripping."""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

pytestmark = pytest.mark.django_db


def _appointment(api, outlet_id):
    resp = api.post("/v1/appointments", {
        "outlet_id": outlet_id, "source": "walk_in",
        "start_at": "2027-03-01T09:00:00Z", "end_at": "2027-03-01T10:00:00Z",
    }, format="json")
    assert resp.status_code == 201
    return resp.json()


def _jpeg_with_gps_exif() -> bytes:
    import piexif

    img = Image.new("RGB", (10, 10), color="blue")
    exif_bytes = piexif.dump({"GPS": {piexif.GPSIFD.GPSLatitude: ((1, 1), (2, 1), (3, 1))}})
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", exif=exif_bytes)
    return buffer.getvalue()


def test_create_record_and_share_toggle(api, business, outlet_id, team_member_id):
    appt = _appointment(api, outlet_id)
    record = api.post("/v1/records", {
        "appointment_id": appt["id"], "author_team_member_id": team_member_id,
        "category": "diagnosis", "title": "Checkup", "body": "Healthy",
    }, format="json")
    assert record.status_code == 201
    assert record.json()["is_shared_with_customer"] is False

    shared = api.post(f"/v1/records/{record.json()['id']}/share", {"is_shared_with_customer": True}, format="json")
    assert shared.status_code == 200
    assert shared.json()["is_shared_with_customer"] is True


def test_upload_attachment_strips_exif_and_serves_via_signed_url(api, business, outlet_id, team_member_id):
    appt = _appointment(api, outlet_id)
    record = api.post("/v1/records", {
        "appointment_id": appt["id"], "author_team_member_id": team_member_id, "category": "diagnosis",
    }, format="json").json()

    upload = SimpleUploadedFile("photo.jpg", _jpeg_with_gps_exif(), content_type="image/jpeg")
    resp = api.post(f"/v1/records/{record['id']}/attachments", {"file": upload, "kind": "image"})
    assert resp.status_code == 201, resp.content
    url = resp.json()["url"]

    download = api.get(url)
    assert download.status_code == 200
    stripped = Image.open(io.BytesIO(b"".join(download.streaming_content)))
    assert not dict(stripped.getexif())


def test_attachment_url_rejects_a_tampered_signature(api, business, outlet_id, team_member_id):
    appt = _appointment(api, outlet_id)
    record = api.post("/v1/records", {
        "appointment_id": appt["id"], "author_team_member_id": team_member_id, "category": "diagnosis",
    }, format="json").json()
    upload = SimpleUploadedFile("photo.jpg", _jpeg_with_gps_exif(), content_type="image/jpeg")
    url = api.post(f"/v1/records/{record['id']}/attachments", {"file": upload, "kind": "image"}).json()["url"]

    resp = api.get(url + "x")
    assert resp.status_code == 403
