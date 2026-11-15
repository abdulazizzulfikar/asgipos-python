"""PRD 15.4: CSV import of customers.csv / subjects.csv."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

pytestmark = pytest.mark.django_db

CUSTOMERS_CSV = (
    "external_ref,first_name,last_name,email,phone_code,phone_number,gender,"
    "address_line_1,address_line_2,address_line_3\r\n"
    "C-0001,Budi,Santoso,budi@example.com,62,81234567890,male,Jl. Melati 5,,\r\n"
    "C-0002,Siti,Rahma,,62,81298765432,female,Jl. Kenanga 12,,\r\n"
)
SUBJECTS_CSV = (
    "customer_external_ref,external_ref,type,subtype,name,identifier,breed,sex,birth_date,color,neutered\r\n"
    "C-0001,P-0001,pet,cat,Mimi,,Domestic Shorthair,female,2022-03-15,tabby,true\r\n"
    "C-0001,P-0002,pet,dog,Bruno,900123456789012,Golden Retriever,male,2020-11-02,golden,false\r\n"
)
BAD_CUSTOMERS_CSV = (
    "external_ref,first_name,last_name,email,phone_code,phone_number,gender,"
    "address_line_1,address_line_2,address_line_3\r\n"
    ",Missing,Ref,,62,81200000000,male,,,\r\n"
)


def _upload(name, content):
    return SimpleUploadedFile(name, content.encode(), content_type="text/csv")


def test_templates_downloadable(api, business):
    assert api.get("/v1/imports/customers/template").status_code == 200
    assert api.get("/v1/imports/subjects/template").status_code == 200


def test_dry_run_reports_errors_and_writes_nothing(api, business, outlet_id):
    resp = api.post(
        f"/v1/imports/customers?outlet_id={outlet_id}&dry_run=true",
        {"file": _upload("c.csv", BAD_CUSTOMERS_CSV)},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is False
    assert body["errors"]
    assert api.get("/v1/customers").json()["results"] == []


def test_full_import_flow_customers_then_subjects(api, business, outlet_id):
    imp = api.post(
        f"/v1/imports/customers?outlet_id={outlet_id}",
        {"file": _upload("c.csv", CUSTOMERS_CSV)},
    )
    assert imp.status_code == 200
    assert imp.json() == {"valid": True, "dry_run": False, "row_count": 2, "created": 2, "skipped": []}

    # Safe to re-run: already-imported external_refs are skipped, not duplicated.
    again = api.post(
        f"/v1/imports/customers?outlet_id={outlet_id}",
        {"file": _upload("c.csv", CUSTOMERS_CSV)},
    ).json()
    assert again["created"] == 0
    assert set(again["skipped"]) == {"C-0001", "C-0002"}
    assert len(api.get("/v1/customers").json()["results"]) == 2

    subj = api.post("/v1/imports/subjects", {"file": _upload("s.csv", SUBJECTS_CSV)})
    assert subj.status_code == 200
    assert subj.json()["created"] == 2

    customers = {c["external_ref"]: c["id"] for c in api.get("/v1/customers").json()["results"]}
    subjects = api.get(f"/v1/customers/{customers['C-0001']}/subjects").json()["results"]
    assert {s["name"] for s in subjects} == {"Mimi", "Bruno"}
    mimi = next(s for s in subjects if s["name"] == "Mimi")
    assert mimi["attributes"]["breed"] == "Domestic Shorthair"
    assert mimi["attributes"]["neutered"] is True


def test_subjects_import_rejects_unknown_customer_ref(api, business):
    resp = api.post("/v1/imports/subjects", {"file": _upload("s.csv", SUBJECTS_CSV)})
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is False
    assert all("customer_external_ref not found" in str(errs) for errs in body["errors"].values())
