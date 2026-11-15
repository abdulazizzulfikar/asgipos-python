"""PRD 5.9: `activity_log` retention is 12 months. asgipos-go partitions the
table monthly and drops old partitions (a DDL operation, so the
`ledger_immutable` trigger — which only fires on row-level UPDATE/DELETE —
never gets in its way). This project doesn't partition the table (see
docs/ARCHITECTURE.md), so deleting old rows has to briefly disable that
trigger instead, which needs the owner role (same reason `retention_sweep`
and `auto_close_attendance` do):

    DB_ROLE=owner python manage.py activity_log_retention
    DB_ROLE=owner python manage.py activity_log_retention --dry-run
    DB_ROLE=owner python manage.py activity_log_retention --months 6   # override for testing
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import connection
from django.utils import timezone

DEFAULT_RETENTION_MONTHS = 12
_APPROX_DAYS_PER_MONTH = 30.44


class Command(BaseCommand):
    help = "Delete activity_log rows older than the retention period (PRD 5.9)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Report only, delete nothing")
        parser.add_argument("--months", type=int, default=DEFAULT_RETENTION_MONTHS)

    def handle(self, *args, dry_run: bool, months: int, **kwargs):
        # Computed in Python (apps.records.management.commands.retention_sweep
        # does the same), not via SQL `now()`: inside a long-lived transaction
        # (as in a test, or any multi-statement job) Postgres's `now()` is
        # pinned to transaction start, not wall-clock time, which would make
        # "older than" comparisons silently wrong.
        cutoff = timezone.now() - timedelta(days=months * _APPROX_DAYS_PER_MONTH)

        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM activity_log WHERE created_at < %s", [cutoff])
            (count,) = cursor.fetchone()

            if dry_run or count == 0:
                self.stdout.write(self.style.SUCCESS(
                    f"{'would delete' if dry_run else 'nothing to delete:'} {count} row(s) older than {months} months"
                ))
                return

            # DML on a ledger table needs the immutability trigger out of
            # the way for the duration of this one statement — this is
            # retention, the one deliberate exception to "ledger rows are
            # never deleted" (apps.core.ledger), not a backdoor for edits.
            cursor.execute("ALTER TABLE activity_log DISABLE TRIGGER activity_log_immutable")
            try:
                cursor.execute("DELETE FROM activity_log WHERE created_at < %s", [cutoff])
            finally:
                cursor.execute("ALTER TABLE activity_log ENABLE TRIGGER activity_log_immutable")

        self.stdout.write(self.style.SUCCESS(f"deleted {count} row(s) older than {months} months"))
