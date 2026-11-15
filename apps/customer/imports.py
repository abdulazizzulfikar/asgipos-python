"""CSV import of customers and subjects — PRD 15.4. Two files, done in
order: customers.csv first, then subjects.csv (referencing the customer by
`external_ref` from the legacy system). Mirrors asgipos-go's
`internal/customer/importspec.go` + import actions.
"""

import csv
import io

from django.db import transaction
from django.utils.dateparse import parse_date

from apps.core.apperr import ValidationFailed

from .models import Customer, CustomerSubject, Gender, SubjectType

MAX_ROWS = 5000

CUSTOMER_COLUMNS = [
    "external_ref", "first_name", "last_name", "email", "phone_code",
    "phone_number", "gender", "address_line_1", "address_line_2", "address_line_3",
]
SUBJECT_COLUMNS = [
    "customer_external_ref", "external_ref", "type", "subtype", "name", "identifier",
    "breed", "sex", "birth_date", "color", "neutered",
]

_GENDER_BY_NAME = {name: value for value, name in Gender.choices}
_GENDER_BY_NAME["not-specified"] = Gender.NOT_SPECIFIED

CUSTOMERS_TEMPLATE = (
    ",".join(CUSTOMER_COLUMNS) + "\r\n"
    "C-0001,Budi,Santoso,budi@example.com,62,81234567890,male,Jl. Melati No. 5,Kelurahan Contoh,Kota Contoh\r\n"
    "C-0002,Siti,Rahma,,62,81298765432,female,Jl. Kenanga No. 12,,\r\n"
)
SUBJECTS_TEMPLATE = (
    ",".join(SUBJECT_COLUMNS) + "\r\n"
    "C-0001,P-0001,pet,cat,Mimi,,Domestic Shorthair,female,2022-03-15,tabby,true\r\n"
    "C-0001,P-0002,pet,dog,Bruno,900123456789012,Golden Retriever,male,2020-11-02,golden,false\r\n"
)


def _read_rows(file, expected_columns):
    text = file.read().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames != expected_columns:
        raise ValidationFailed(
            "header row does not match the template exactly",
            fields={"header": f"expected {expected_columns}, got {reader.fieldnames}"},
        )
    rows = list(reader)
    if len(rows) > MAX_ROWS:
        raise ValidationFailed(f"batch exceeds the {MAX_ROWS}-row limit", fields={"rows": str(len(rows))})
    return rows


def _validate_customer_row(row: dict, index: int, seen_refs: set) -> list[str]:
    errors = []
    external_ref = (row.get("external_ref") or "").strip()
    if not external_ref:
        errors.append("external_ref is required")
    elif external_ref in seen_refs:
        errors.append(f"duplicate external_ref within this file: {external_ref}")
    if not (row.get("first_name") or "").strip():
        errors.append("first_name is required")
    if not (row.get("phone_number") or "").strip():
        errors.append("phone_number is required")
    gender = (row.get("gender") or "").strip()
    if gender and gender not in _GENDER_BY_NAME:
        errors.append(f"unknown gender: {gender!r} (expected male, female, or not-specified)")
    return errors


@transaction.atomic
def import_customers(business, outlet, file, *, dry_run: bool) -> dict:
    rows = _read_rows(file, CUSTOMER_COLUMNS)
    errors_by_row: dict[int, list[str]] = {}
    seen_refs: set[str] = set()

    for i, row in enumerate(rows, start=2):  # header is row 1
        row_errors = _validate_customer_row(row, i, seen_refs)
        if row_errors:
            errors_by_row[i] = row_errors
        else:
            seen_refs.add(row["external_ref"].strip())

    if errors_by_row or dry_run:
        return {"valid": not errors_by_row, "dry_run": dry_run, "row_count": len(rows), "errors": errors_by_row}

    existing_refs = set(
        Customer.all_objects.filter(business=business, external_ref__in=seen_refs)
        .values_list("external_ref", flat=True)
    )
    created, skipped = 0, []
    for row in rows:
        ref = row["external_ref"].strip()
        if ref in existing_refs:
            skipped.append(ref)
            continue
        gender_name = (row.get("gender") or "").strip()
        Customer.objects.create(
            business=business, outlet=outlet, external_ref=ref,
            first_name=row["first_name"].strip(), last_name=(row.get("last_name") or "").strip(),
            email=(row.get("email") or "").strip() or None,
            phone_code=(row.get("phone_code") or "").strip(),
            phone_number=(row.get("phone_number") or "").strip(),
            gender=_GENDER_BY_NAME.get(gender_name),
            address_line_1=(row.get("address_line_1") or "").strip(),
            address_line_2=(row.get("address_line_2") or "").strip(),
            address_line_3=(row.get("address_line_3") or "").strip(),
        )
        created += 1

    from apps.audit.services import log

    log(
        business=business, outlet=outlet, action="customer.import",
        entity_type="customer", entity_label="customers.csv",
        after={"created": created, "skipped": len(skipped), "row_count": len(rows)},
    )
    return {"valid": True, "dry_run": False, "row_count": len(rows), "created": created, "skipped": skipped}


def _validate_subject_row(row: dict, seen_refs: set) -> list[str]:
    errors = []
    external_ref = (row.get("external_ref") or "").strip()
    if not external_ref:
        errors.append("external_ref is required")
    elif external_ref in seen_refs:
        errors.append(f"duplicate external_ref within this file: {external_ref}")
    if not (row.get("customer_external_ref") or "").strip():
        errors.append("customer_external_ref is required")
    sex = (row.get("sex") or "").strip()
    if sex and sex not in ("male", "female", "unknown"):
        errors.append(f"unknown sex: {sex!r}")
    birth_date = (row.get("birth_date") or "").strip()
    if birth_date and parse_date(birth_date) is None:
        errors.append(f"invalid birth_date (expected YYYY-MM-DD): {birth_date!r}")
    return errors


@transaction.atomic
def import_subjects(business, file, *, dry_run: bool) -> dict:
    rows = _read_rows(file, SUBJECT_COLUMNS)
    errors_by_row: dict[int, list[str]] = {}
    seen_refs: set[str] = set()

    customer_refs = {(row.get("customer_external_ref") or "").strip() for row in rows}
    known_customers = {
        c.external_ref: c
        for c in Customer.all_objects.filter(business=business, external_ref__in=customer_refs)
    }

    for i, row in enumerate(rows, start=2):
        row_errors = _validate_subject_row(row, seen_refs)
        customer_ref = (row.get("customer_external_ref") or "").strip()
        if customer_ref and customer_ref not in known_customers:
            row_errors.append(f"customer_external_ref not found: {customer_ref}")
        if not row_errors:
            seen_refs.add(row["external_ref"].strip())
        else:
            errors_by_row[i] = row_errors

    if errors_by_row or dry_run:
        return {"valid": not errors_by_row, "dry_run": dry_run, "row_count": len(rows), "errors": errors_by_row}

    existing_refs = set(
        CustomerSubject.all_objects.filter(business=business, external_ref__in=seen_refs)
        .values_list("external_ref", flat=True)
    )
    created, skipped = 0, []
    for row in rows:
        ref = row["external_ref"].strip()
        if ref in existing_refs:
            skipped.append(ref)
            continue
        customer = known_customers[row["customer_external_ref"].strip()]
        attributes = {
            "breed": (row.get("breed") or "").strip(),
            "sex": (row.get("sex") or "").strip() or "unknown",
            "birth_date": (row.get("birth_date") or "").strip() or None,
            "color": (row.get("color") or "").strip(),
            "neutered": (row.get("neutered") or "").strip().lower() == "true"
            if (row.get("neutered") or "").strip() else None,
        }
        CustomerSubject.objects.create(
            business=business, customer=customer, external_ref=ref,
            type=SubjectType.PET, subtype=(row.get("subtype") or "").strip(),
            name=(row.get("name") or "").strip(), identifier=(row.get("identifier") or "").strip(),
            attributes=attributes,
        )
        created += 1

    from apps.audit.services import log

    log(
        business=business, action="customer.import_subjects", entity_type="customer_subject",
        entity_label="subjects.csv", after={"created": created, "skipped": len(skipped), "row_count": len(rows)},
    )
    return {"valid": True, "dry_run": False, "row_count": len(rows), "created": created, "skipped": skipped}
