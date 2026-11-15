from django.db import migrations

from apps.core.rls import enable_rls


class Migration(migrations.Migration):
    dependencies = [("core", "0004_businessidempotencyrecord")]
    operations = enable_rls("idempotency_record")
