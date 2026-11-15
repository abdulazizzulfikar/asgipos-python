"""Fixes a real bug found while adding IdempotencyMiddleware: once any
transaction on a connection does `SET LOCAL app.business_id = 'X'` and ends,
Postgres reverts the custom GUC to `''` (empty string) for the rest of the
session — not back to "unset" — so a later transaction that reads it via
`current_setting(..., true)::bigint` before setting its own fresh value
(as apps.core.authentication does for `business_user`'s "tenant_or_self"
policy, which checks business_id before resolving user_id-only requests)
gets a cast error instead of a harmless NULL.

Fix: every policy now does `NULLIF(current_setting(...), '')::bigint`
instead of a bare cast, so `''` is treated the same as "unset". Rewrites
every policy created so far with `ALTER POLICY`.
"""

from django.db import migrations

_TENANT_ISOLATION_TABLES = [
    "outlet", "business_user_permission", "business_user_outlet", "business_entitlement",
    "customer", "customer_subject", "catalog_item", "package_component",
    "team_member", "team_member_outlet", "team_member_time_off", "commission_rate",
    "appointment", "appointment_item", "appointment_item_team_member",
    "business_payment_method", "checkout_counter", "checkout", "checkout_item",
    "checkout_item_team_member", "payment", "team_member_commission",
    "customer_wallet", "customer_wallet_entry", "customer_package", "customer_package_item",
    "customer_package_redemption", "outlet_stock", "stock_movement",
    "service_record", "service_record_attachment", "subject_reminder",
    "expense_category", "expense", "team_member_attendance", "activity_log",
    "idempotency_record",
]


def fix(apps, schema_editor):
    for table in _TENANT_ISOLATION_TABLES:
        schema_editor.execute(
            f'ALTER POLICY tenant_isolation ON "{table}" '
            f"USING (business_id = NULLIF(current_setting('app.business_id', true), '')::bigint) "
            f"WITH CHECK (business_id = NULLIF(current_setting('app.business_id', true), '')::bigint);"
        )
    schema_editor.execute(
        'ALTER POLICY tenant_or_self ON "business_user" '
        "USING (business_id = NULLIF(current_setting('app.business_id', true), '')::bigint "
        "OR user_id = NULLIF(current_setting('app.user_id', true), '')::bigint) "
        "WITH CHECK (business_id = NULLIF(current_setting('app.business_id', true), '')::bigint);"
    )


def unfix(apps, schema_editor):
    pass  # the old form was a latent bug; no reason to restore it


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0005_idempotency_rls"),
        ("business", "0002_initial"),
        ("outlet", "0002_rls"),
        ("member", "0002_rls"),
        ("customer", "0002_rls"),
        ("catalog", "0002_rls"),
        ("team", "0002_rls"),
        ("appointment", "0002_rls"),
        ("checkout", "0002_rls_and_ledger"),
        ("wallet", "0002_rls_and_ledger"),
        ("stock", "0002_rls_and_ledger"),
        ("records", "0002_rls"),
        ("reminder", "0002_rls"),
        ("expense", "0002_rls"),
        ("attendance", "0002_rls"),
        ("audit", "0002_rls"),
    ]
    operations = [migrations.RunPython(fix, unfix)]
