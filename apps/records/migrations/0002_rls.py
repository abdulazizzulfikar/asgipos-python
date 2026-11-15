from django.db import migrations

from apps.core.rls import enable_rls


class Migration(migrations.Migration):
    dependencies = [("records", "0001_initial")]
    operations = enable_rls("service_record", "service_record_attachment")
