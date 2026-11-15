"""Layered rate limiting — PRD section 9: "Berlapis: IP untuk endpoint
publik (login), lalu per user dan bisnis menurut limit plan. Respons 429
dengan Retry-After." DRF's `Throttled` exception already sets
`Retry-After`; we only need the right keys and rates.
"""

from rest_framework.throttling import AnonRateThrottle, SimpleRateThrottle

from . import access

DEFAULT_REQUESTS_PER_MINUTE = 120


class AuthRateThrottle(AnonRateThrottle):
    """Per-IP, for public endpoints (login/register) — PRD: "IP untuk
    endpoint publik". Rate comes from DEFAULT_THROTTLE_RATES["auth"].
    """

    scope = "auth"


class _PlanRateThrottle(SimpleRateThrottle):
    """Shared base for the business- and user-scoped throttles: both read
    the limit from the business's plan (or `limits_override`), not a
    fixed setting, since it varies per tenant.
    """

    def _requests_per_minute(self, request) -> int:
        bu = getattr(request, "business_user", None)
        if bu is None:
            return DEFAULT_REQUESTS_PER_MINUTE
        entitlement = bu.business.active_entitlement()
        if entitlement is None:
            return DEFAULT_REQUESTS_PER_MINUTE
        override = (entitlement.limits_override or {}).get("requests_per_minute")
        if override is not None:
            return int(override)
        plan = access.PLANS.get(entitlement.plan_code)
        return plan.limits.requests_per_minute if plan else DEFAULT_REQUESTS_PER_MINUTE

    def get_rate(self):
        return None  # rate is set dynamically in allow_request below

    def allow_request(self, request, view):
        bu = getattr(request, "business_user", None)
        if bu is None:
            return True  # not an authenticated tenant request -> AuthRateThrottle covers it
        self.num_requests = self._requests_per_minute(request)
        self.duration = 60
        return super().allow_request(request, view)


class BusinessRateThrottle(_PlanRateThrottle):
    scope = "business"

    def get_cache_key(self, request, view):
        bu = getattr(request, "business_user", None)
        if bu is None:
            return None
        return self.cache_format % {"scope": self.scope, "ident": bu.business_id}


class UserPlanRateThrottle(_PlanRateThrottle):
    scope = "user_plan"

    def get_cache_key(self, request, view):
        bu = getattr(request, "business_user", None)
        if bu is None:
            return None
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}
