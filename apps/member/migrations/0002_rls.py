from django.db import migrations

from apps.core.rls import enable_rls, enable_rls_tenant_or_self


class Migration(migrations.Migration):
    dependencies = [("member", "0001_initial")]
    operations = (
        enable_rls_tenant_or_self("business_user")
        + enable_rls("business_user_permission", "business_user_outlet", "business_entitlement")
    )
