"""Test setup.

Run with DB_ROLE=owner (same as `manage.py migrate`) so Django can create
and migrate the throwaway test database — the restricted `asgipos_app`
role has no CREATEDB. After migrations, this grants `asgipos_app` the
privileges on the test database it needs for the raw-connection RLS tests
(apps/core/tests/test_tenant_isolation.py), mirroring the dev-setup dance
in README.md.

    DB_ROLE=owner pytest
"""

import pytest
from django.core.cache import cache
from django.db import connection


@pytest.fixture(scope="session")
def django_db_setup(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        with connection.cursor() as cursor:
            # Local Postgres has, more than once, come up with asgipos_app's
            # password not matching settings.py's (e.g. after a cluster
            # reset) — reasserting it here makes that self-healing instead
            # of a recurring manual `ALTER ROLE` fix.
            cursor.execute("ALTER ROLE asgipos_app WITH PASSWORD 'apppass';")
            cursor.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO asgipos_app;")
            cursor.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO asgipos_app;")
    yield


@pytest.fixture(autouse=True)
def _ensure_reference_data(db):
    """Re-seeds Country/BusinessCategory/PaymentMethod if a prior
    `transaction=True` test truncated them.

    Deliberately NOT using pytest-django's `serialized_rollback=True` to
    solve this instead: running more than one `serialized_rollback=True`
    test in the same session is a documented Django footgun (restoring
    serialized data race with ContentType's cache, producing a spurious
    `django_content_type` unique-constraint error) — hit while adding the
    second `transaction=True` test here. Idempotent re-seeding sidesteps it
    entirely.
    """
    from apps.core.seed import seed

    seed()


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    """Rate-limit counters (apps.core.throttling) live in the default
    cache, keyed partly by the test client's fixed IP (127.0.0.1) — without
    this, unrelated tests would trip each other's throttle.
    """
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def test_db_name():
    return connection.settings_dict["NAME"]
