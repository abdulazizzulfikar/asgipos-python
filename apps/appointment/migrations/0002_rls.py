from django.db import migrations

from apps.core.rls import enable_rls


class Migration(migrations.Migration):
    dependencies = [("appointment", "0001_initial")]
    operations = enable_rls("appointment", "appointment_item", "appointment_item_team_member")
