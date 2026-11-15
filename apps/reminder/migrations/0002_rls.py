from django.db import migrations

from apps.core.rls import enable_rls


class Migration(migrations.Migration):
    dependencies = [("reminder", "0001_initial")]
    operations = enable_rls("subject_reminder")
