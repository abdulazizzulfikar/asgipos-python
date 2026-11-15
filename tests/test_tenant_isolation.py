"""PRD section 7/9: "RLS di database... test isolasi wajib untuk setiap
modul, termasuk lewat SQL mentah." The app-level check (TenantManager via
the API) is the common case; the raw-connection test below bypasses the
Django ORM entirely to prove the database itself — not just application
code — refuses to leak rows across businesses.
"""

import psycopg
import pytest
from django.conf import settings

pytestmark = pytest.mark.django_db


def test_outlet_list_is_scoped_to_the_caller_business(api):
    reg_a = api.post("/v1/auth/register", {
        "first_name": "A", "email": "iso-a@test.example", "password": "supersecret123",
        "business_name": "Iso A", "business_category": "vet", "country_code2": "ID",
    }, format="json").json()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {reg_a['access_token']}")
    outlets_a = api.get("/v1/outlets").json()["results"]
    assert len(outlets_a) == 1

    reg_b = api.post("/v1/auth/register", {
        "first_name": "B", "email": "iso-b@test.example", "password": "supersecret123",
        "business_name": "Iso B", "business_category": "vet", "country_code2": "ID",
    }, format="json").json()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {reg_b['access_token']}")
    outlets_b = api.get("/v1/outlets").json()["results"]

    assert outlets_a[0]["id"] != outlets_b[0]["id"]


@pytest.mark.django_db(transaction=True)
def test_raw_sql_as_the_restricted_role_cannot_see_another_businesss_rows(test_db_name):
    """Connects directly as `asgipos_app` (no Django ORM involved) to the
    live test database, proving RLS itself — not TenantManager — is what's
    stopping cross-tenant reads. Needs `transaction=True`: a second,
    independent connection can't see rows sitting inside another
    connection's uncommitted transaction (the default rollback-per-test
    `django_db` fixture would leave nothing for it to find).
    """
    import apps.core.tenant as tenant_module
    from apps.business.models import Business
    from apps.core.models import BusinessCategory, Country
    from apps.outlet.models import Outlet

    # Create two tenants directly (bypassing the API, since we just need rows).
    country = Country.objects.first()
    category = BusinessCategory.objects.first()

    biz_a = Business.objects.create(category=category, country=country, slug="rls-a", name="RLS A")
    biz_b = Business.objects.create(category=category, country=country, slug="rls-b", name="RLS B")
    tenant_module.apply_rls(business_id=biz_a.id)
    outlet_a = Outlet.all_objects.create(business=biz_a, name="Outlet A")
    tenant_module.apply_rls(business_id=biz_b.id)
    outlet_b = Outlet.all_objects.create(business=biz_b, name="Outlet B")

    db_settings = settings.DATABASES["default"]
    try:
        conn = psycopg.connect(
            host=db_settings["HOST"], port=db_settings["PORT"], dbname=test_db_name,
            user="asgipos_app", password="apppass",
        )
    except psycopg.OperationalError:
        # Local Postgres has, more than once, reset asgipos_app's password
        # mid-session (an environment quirk, not an app bug) — reassert it
        # via the owner connection and retry once before giving up.
        from django.db import connection as owner_connection

        with owner_connection.cursor() as cur:
            cur.execute("ALTER ROLE asgipos_app WITH PASSWORD 'apppass';")
        conn = psycopg.connect(
            host=db_settings["HOST"], port=db_settings["PORT"], dbname=test_db_name,
            user="asgipos_app", password="apppass",
        )
    try:
        with conn.cursor() as cur:
            cur.execute("BEGIN")
            # SET doesn't accept bind parameters; biz_a.id is our own int, not user input.
            cur.execute(f"SET LOCAL app.business_id = {int(biz_a.id)}")
            cur.execute("SELECT name FROM outlet ORDER BY name")
            rows = [r[0] for r in cur.fetchall()]
            cur.execute("ROLLBACK")
    finally:
        conn.close()

    assert rows == ["Outlet A"], f"expected only business A's outlet, got {rows}"
