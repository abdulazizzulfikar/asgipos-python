"""PRD 15.6: service_record retention — 60 months since the subject's last
visit (latest appointment item or completed checkout of that subject; a
record without a subject or visit counts from its own `created_at`).

Run on a schedule (cron / systemd timer — there's no job queue wired up
yet, see docs/ARCHITECTURE.md). Cross-tenant maintenance like this needs
the owner role (RLS would otherwise hide every row — the app role
deliberately has no BYPASSRLS):

    DB_ROLE=owner python manage.py retention_sweep              # all businesses
    DB_ROLE=owner python manage.py retention_sweep --dry-run    # report only, write nothing

Order matters: attachments are hard-deleted first (file, then row — a
storage failure leaves the record alone so the sweep retries it next run),
only then is the record itself anonymised (never hard-deleted, so
appointments/checkouts that reference it stay consistent).
"""

from dataclasses import dataclass
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.appointment.models import AppointmentItem
from apps.audit.models import ActorType
from apps.audit.services import log
from apps.checkout.models import CheckoutItem, CheckoutStatus
from apps.core import storage
from apps.records.models import ServiceRecord, ServiceRecordAttachment

RETENTION_MONTHS = 60
_APPROX_DAYS_PER_MONTH = 30.44


@dataclass
class SweepResult:
    anonymised: int = 0
    attachments_deleted: int = 0
    errors: int = 0


def _last_visit_date(record: ServiceRecord):
    if record.subject_id is None:
        return record.created_at

    candidates = []
    latest_item = (
        AppointmentItem.objects.filter(subject_id=record.subject_id)
        .order_by("-end_at")
        .values_list("end_at", flat=True)
        .first()
    )
    if latest_item:
        candidates.append(latest_item)

    latest_checkout = (
        CheckoutItem.objects.filter(subject_id=record.subject_id, checkout__status=CheckoutStatus.COMPLETED)
        .order_by("-checkout__completed_at")
        .values_list("checkout__completed_at", flat=True)
        .first()
    )
    if latest_checkout:
        candidates.append(latest_checkout)

    return max(candidates) if candidates else record.created_at


def _is_past_retention(record: ServiceRecord, *, now) -> bool:
    last_visit = _last_visit_date(record)
    cutoff = last_visit + timedelta(days=RETENTION_MONTHS * _APPROX_DAYS_PER_MONTH)
    return now >= cutoff


@transaction.atomic
def _anonymise(record: ServiceRecord, result: SweepResult) -> None:
    for attachment in ServiceRecordAttachment.all_objects.filter(service_record=record, deleted_at__isnull=True):
        try:
            storage.delete(attachment.storage_key)  # driver-agnostic: local file or S3 object
        except Exception:  # noqa: BLE001 - storage backend error; retry next run
            result.errors += 1
            return  # leave the record alone
        attachment.delete()  # ledger-style hard delete of the row itself
        result.attachments_deleted += 1

    record.title = "Redacted"
    record.body = ""
    record.attributes = {}
    record.deleted_at = timezone.now()
    record.save(update_fields=["title", "body", "attributes", "deleted_at", "updated_at"])

    log(
        business=record.business, outlet=record.outlet, action="service_record.retention_anonymise",
        entity_type="service_record", entity_id=record.id, entity_label=str(record.uuid),
        actor_type=ActorType.SYSTEM,
    )
    result.anonymised += 1


class Command(BaseCommand):
    help = "Anonymise service records past their retention period (PRD 15.6)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Report only, write nothing")
        parser.add_argument("--business-id", type=int, help="Limit to one business (internal id)")

    def handle(self, *args, dry_run: bool, business_id: int | None, **kwargs):
        now = timezone.now()
        qs = ServiceRecord.all_objects.filter(deleted_at__isnull=True)
        if business_id:
            qs = qs.filter(business_id=business_id)

        result = SweepResult()
        for record in qs.iterator():
            if not _is_past_retention(record, now=now):
                continue
            if dry_run:
                result.anonymised += 1
                continue
            _anonymise(record, result)

        verb = "would anonymise" if dry_run else "anonymised"
        self.stdout.write(self.style.SUCCESS(
            f"{verb} {result.anonymised} record(s); deleted {result.attachments_deleted} attachment(s)"
            + (f"; {result.errors} skipped due to storage errors" if result.errors else "")
        ))
