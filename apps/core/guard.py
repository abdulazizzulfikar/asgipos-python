"""The Action/Query wrapper from PRD section 7 ("Urutan penjagaan"), as a
DRF permission class instead of a Go struct embed.

A view opts in by setting `permission_code` (one of apps.core.access.PERM_*)
and `write` (True for anything that mutates: read_only entitlement denies it).
Order, matching the PRD exactly:
  1. token valid + pv matches        -> BusinessScopedJWTAuthentication
  2. entitlement status              -> here
  3. module in plan                  -> here
  4. permission (role ∪ per-member)  -> here
  5. limit (create actions)          -> view calls guard.check_limit(...)
  6. outlet scope                    -> TenantQuerySet.outlet_scoped()
A denial outside the caller's business/outlet is 404 (handled by NotFound in
the view/query itself, not here — this class only runs once scope is known).
"""

from rest_framework.permissions import BasePermission

from . import access
from .apperr import EntitlementDenied, LimitExceeded, PermissionDenied


class Guarded(BasePermission):
    def has_permission(self, request, view) -> bool:
        permission_code = getattr(view, "permission_code", None)
        if permission_code is None:
            return True  # view doesn't declare one -> not access-guarded (e.g. /me, /auth/*)

        write = getattr(view, "write", request.method not in ("GET", "HEAD", "OPTIONS"))
        bu = request.business_user

        entitlement = bu.business.active_entitlement()
        if entitlement is None or entitlement.status == entitlement.Status.CANCELLED:
            raise EntitlementDenied("business has no active subscription")
        if entitlement.status == entitlement.Status.READ_ONLY and write:
            raise EntitlementDenied("business is read-only (subscription needs renewal)")

        plan = access.PLANS.get(entitlement.plan_code)
        module = access.PERMISSION_MODULE.get(permission_code)
        if plan is not None and module is not None and module not in plan.modules:
            raise EntitlementDenied(f"module '{module}' not included in plan '{plan.code}'")

        if permission_code not in bu.effective_permissions():
            raise PermissionDenied(f"missing permission '{permission_code}'")

        return True


def check_limit(business, *, resource: str, current_count: int) -> None:
    """Call from a create Action/view before inserting (step 5).

    `resource` is "outlets" or "team_members" (matches access.Limits fields).
    """
    entitlement = business.active_entitlement()
    if entitlement is None:
        raise LimitExceeded("no active plan")
    plan = access.PLANS.get(entitlement.plan_code)
    override = (entitlement.limits_override or {}).get(resource)
    limit = override if override is not None else (
        getattr(plan.limits, f"max_{resource}") if plan else None
    )
    if limit is not None and current_count >= limit:
        raise LimitExceeded(f"plan limit reached for {resource} ({limit})")
