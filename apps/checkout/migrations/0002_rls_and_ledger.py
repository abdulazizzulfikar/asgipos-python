from django.db import migrations

from apps.core.ledger import create_ledger_function, enforce_immutable
from apps.core.rls import enable_rls


class Migration(migrations.Migration):
    dependencies = [("checkout", "0001_initial")]
    operations = (
        [create_ledger_function()]
        + enable_rls(
            "business_payment_method", "checkout_counter", "checkout", "checkout_item",
            "checkout_item_team_member", "payment", "team_member_commission",
        )
        + enforce_immutable("payment")
    )
