from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication

from . import tenant
from .jwtauth import decode_access_token
from .models import User


class BusinessScopedJWTAuthentication(BaseAuthentication):
    """Verifies the access token, loads the membership, sets the tenant scope.

    Mirrors asgipos-go's middleware chain (request id -> log -> auth) and the
    Action/Query wrapper's step 1 ("Token valid dan `pv` sesuai") and step 6
    (outlet scope) from PRD section 7 — everything else (entitlement, module,
    permission, limit) is apps.core.guard, invoked per-view.
    """

    keyword = "Bearer"

    def authenticate(self, request):
        header = request.headers.get("Authorization", "")
        if not header.startswith(f"{self.keyword} "):
            return None
        token = header[len(self.keyword) + 1:]

        try:
            claims = decode_access_token(token)
        except Exception as exc:  # noqa: BLE001 - jwt raises several exception types
            raise exceptions.AuthenticationFailed("invalid or expired token") from exc

        from apps.member.models import BusinessUser  # local import: avoids app-loading cycles

        # Needed before the business is known: business_user's RLS policy is
        # "tenant_or_self" (app.user_id) so membership can be resolved pre-tenant.
        tenant.apply_rls(user_id=int(claims["sub"]))

        try:
            user = User.objects.get(pk=int(claims["sub"]), is_active=True)
        except User.DoesNotExist as exc:
            raise exceptions.AuthenticationFailed("user not found") from exc

        try:
            bu = BusinessUser.all_objects.select_related("business").get(
                pk=int(claims["bu"]), business_id=int(claims["bid"]), user=user
            )
        except BusinessUser.DoesNotExist as exc:
            raise exceptions.AuthenticationFailed("membership not found") from exc

        if bu.perm_version != claims["pv"]:
            raise exceptions.AuthenticationFailed("token revoked: permissions changed")
        if bu.status != BusinessUser.Status.ACTIVE:
            raise exceptions.AuthenticationFailed("membership suspended")

        outlet_ids = tuple(bu.allowed_outlet_ids())

        scope = tenant.Scope(
            business_id=bu.business_id,
            business_user_id=bu.id,
            outlet_ids=outlet_ids,
        )
        tenant.set_scope(scope)
        tenant.apply_rls(business_id=scope.business_id)

        request.business_user = bu
        request.tenant_scope = scope
        request.jwt_claims = claims
        return (user, token)
