"""Append-only ledger enforcement — PRD: "Ledger bersifat append-only:
koreksi dilakukan dengan baris pembalik (reversal), bukan edit." Applied via
migrations to: payment, customer_wallet_entry, stock_movement,
customer_package_redemption, activity_log (matches asgipos-go's
`ledger_immutable()` trigger, including the extra `payment_immutable`
trigger added in its migration 00024).
"""

from django.db import migrations

_FUNCTION = """
CREATE OR REPLACE FUNCTION ledger_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'ledger rows are append-only: % on % is not allowed', TG_OP, TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;
"""

_DROP_FUNCTION = "DROP FUNCTION IF EXISTS ledger_immutable();"

_TRIGGER = """
CREATE TRIGGER {table}_immutable
  BEFORE UPDATE OR DELETE ON "{table}"
  FOR EACH ROW EXECUTE FUNCTION ledger_immutable();
"""

_DROP_TRIGGER = 'DROP TRIGGER IF EXISTS {table}_immutable ON "{table}";'


def create_ledger_function() -> migrations.RunSQL:
    """Call once, from the first app that needs it; later apps only add
    their own `enforce_immutable(table)` trigger.
    """
    return migrations.RunSQL(sql=_FUNCTION, reverse_sql=_DROP_FUNCTION)


def enforce_immutable(*table_names: str) -> list[migrations.RunSQL]:
    return [
        migrations.RunSQL(
            sql=_TRIGGER.format(table=t),
            reverse_sql=_DROP_TRIGGER.format(table=t),
        )
        for t in table_names
    ]
