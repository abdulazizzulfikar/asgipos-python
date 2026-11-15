"""Row-Level Security helpers for migrations — the Django equivalent of
asgipos-go's `tenant_setup(tbl, with_updated_at)` migration helper.

Usage in a migration:

    from django.db import migrations
    from apps.core.rls import enable_rls

    class Migration(migrations.Migration):
        dependencies = [...]
        operations = enable_rls("customer", "customer_subject")
"""

from django.db import migrations

_ENABLE = """
ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON "{table}"
  USING (business_id = NULLIF(current_setting('app.business_id', true), '')::bigint)
  WITH CHECK (business_id = NULLIF(current_setting('app.business_id', true), '')::bigint);
"""

_DISABLE = """
DROP POLICY IF EXISTS tenant_isolation ON "{table}";
ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY;
ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY;
"""


def enable_rls(*table_names: str) -> list[migrations.RunSQL]:
    return [
        migrations.RunSQL(
            sql=_ENABLE.format(table=t),
            reverse_sql=_DISABLE.format(table=t),
        )
        for t in table_names
    ]


# `business_user` additionally needs rows visible by `user_id` before a
# tenant is resolved (login/switch-business) — mirrors the "tenant_or_self"
# policy added in asgipos-go migration 00023.
_ENABLE_TENANT_OR_SELF = """
ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_or_self ON "{table}"
  USING (
    business_id = NULLIF(current_setting('app.business_id', true), '')::bigint
    OR user_id = NULLIF(current_setting('app.user_id', true), '')::bigint
  )
  WITH CHECK (business_id = NULLIF(current_setting('app.business_id', true), '')::bigint);
"""

_DISABLE_TENANT_OR_SELF = """
DROP POLICY IF EXISTS tenant_or_self ON "{table}";
ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY;
ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY;
"""


def enable_rls_tenant_or_self(table_name: str) -> list[migrations.RunSQL]:
    return [
        migrations.RunSQL(
            sql=_ENABLE_TENANT_OR_SELF.format(table=table_name),
            reverse_sql=_DISABLE_TENANT_OR_SELF.format(table=table_name),
        )
    ]
