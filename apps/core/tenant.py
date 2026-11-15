"""Per-request tenant scope.

asgipos-go carries `tenant.Scope{BusinessID, OutletIDs}` through `context.Context`
for the lifetime of one request's DB transaction. Django requests aren't passed
explicitly to the ORM, so a contextvar plays the same role: set once by
TenantMiddleware (and mirrored into Postgres via `SET LOCAL app.business_id`
so RLS sees it too), read by TenantManager and anything doing raw SQL.
"""

from contextvars import ContextVar
from dataclasses import dataclass

from django.db import connection


@dataclass(frozen=True)
class Scope:
    business_id: int
    business_user_id: int | None = None
    outlet_ids: tuple[int, ...] = ()  # empty = every outlet the role allows

    @property
    def outlet_restricted(self) -> bool:
        return len(self.outlet_ids) > 0


_scope: ContextVar[Scope | None] = ContextVar("tenant_scope", default=None)


def set_scope(scope: Scope | None) -> None:
    _scope.set(scope)


def current_scope() -> Scope | None:
    return _scope.get()


def require_scope() -> Scope:
    scope = _scope.get()
    if scope is None:
        raise RuntimeError("no tenant scope in context — request not authenticated via TenantMiddleware")
    return scope


def apply_rls(*, business_id: int | None = None, user_id: int | None = None) -> None:
    """`SET LOCAL app.business_id` / `app.user_id` for the current
    transaction, so Postgres RLS policies see the same scope the ORM is
    using (apps.core.rls). Scoped to ATOMIC_REQUESTS' per-request
    transaction, exactly like asgipos-go's per-transaction SET LOCAL.
    """
    with connection.cursor() as cursor:
        if business_id is not None:
            cursor.execute("SET LOCAL app.business_id = %s", [str(business_id)])
        if user_id is not None:
            cursor.execute("SET LOCAL app.user_id = %s", [str(user_id)])
