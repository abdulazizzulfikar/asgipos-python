from django.db import migrations

from apps.core.ledger import enforce_immutable
from apps.core.rls import enable_rls


class Migration(migrations.Migration):
    dependencies = [("wallet", "0001_initial"), ("checkout", "0002_rls_and_ledger")]
    operations = (
        enable_rls(
            "customer_wallet", "customer_wallet_entry", "customer_package",
            "customer_package_item", "customer_package_redemption",
        )
        + enforce_immutable("customer_wallet_entry", "customer_package_redemption")
    )
