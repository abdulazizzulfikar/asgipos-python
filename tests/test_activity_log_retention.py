"""PRD 5.9: activity_log retention (12 months)."""

from io import StringIO

import pytest
from django.core.management import call_command

from apps.audit.models import ActivityLog

pytestmark = pytest.mark.django_db


def test_dry_run_deletes_nothing(business):
    from apps.business.models import Business

    biz = Business.objects.get(uuid=business["business_id"])
    ActivityLog.objects.create(business=biz, actor_type=1, action="test.old", entity_type="x")

    out = StringIO()
    call_command("activity_log_retention", "--months", "0", "--dry-run", stdout=out)
    assert "would delete 1" in out.getvalue()
    assert ActivityLog.objects.filter(business=biz).count() == 1


@pytest.mark.django_db(transaction=True)
def test_deletes_rows_older_than_the_window_and_leaves_the_trigger_working(business):
    """`transaction=True`: `ALTER TABLE ... DISABLE TRIGGER` fails with
    "pending trigger events" inside the default rollback-per-test
    transaction, because Django's FK constraints are DEFERRABLE INITIALLY
    DEFERRED — their checks stay queued (pending) until a real commit,
    which never happens under the default `django_db` fixture.
    """
    from apps.business.models import Business

    biz = Business.objects.get(uuid=business["business_id"])
    row = ActivityLog.objects.create(business=biz, actor_type=1, action="test.old", entity_type="x")

    out = StringIO()
    call_command("activity_log_retention", "--months", "0", stdout=out)
    assert "deleted 1" in out.getvalue()
    assert not ActivityLog.objects.filter(pk=row.pk).exists()

    # The immutability trigger must be back on afterwards.
    fresh = ActivityLog.objects.create(business=biz, actor_type=1, action="test.new", entity_type="x")
    fresh.action = "changed"
    with pytest.raises(Exception, match="append-only"):
        fresh.save(update_fields=["action"])
