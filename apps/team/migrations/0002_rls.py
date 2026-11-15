from django.db import migrations

from apps.core.rls import enable_rls


class Migration(migrations.Migration):
    dependencies = [("team", "0001_initial")]
    operations = enable_rls(
        "team_member", "team_member_outlet", "team_member_time_off", "commission_rate"
    )
