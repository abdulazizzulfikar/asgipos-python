from django.db import migrations

from apps.core.ledger import enforce_immutable
from apps.core.rls import enable_rls


class Migration(migrations.Migration):
    dependencies = [("stock", "0001_initial"), ("checkout", "0002_rls_and_ledger")]
    operations = enable_rls("outlet_stock", "stock_movement") + enforce_immutable("stock_movement")
