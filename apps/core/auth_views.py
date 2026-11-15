from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import auth_service, tenant
from .apperr import NotFound, PermissionDenied, ValidationFailed
from .auth_serializers import (
    ChangePasswordSerializer,
    LoginSerializer,
    RefreshSerializer,
    RegisterSerializer,
)
from .models import BusinessCategory, Country, User
from .throttling import AuthRateThrottle


class RegisterView(APIView):
    """Self-service signup: creates the business, its first outlet, a
    trial entitlement, and the caller as `owner` — mirrors `cmd/seed`'s
    shape but through the public API, matching the Go `auth` module's
    `register` Action.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @transaction.atomic
    def post(self, request):
        from apps.business.models import Business
        from apps.member.models import BusinessEntitlement, BusinessUser, Role
        from apps.outlet.models import Outlet

        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if User.objects.filter(email__iexact=data["email"]).exists():
            raise ValidationFailed("email already registered", fields={"email": "taken"})

        try:
            category = BusinessCategory.objects.get(name=data["business_category"])
        except BusinessCategory.DoesNotExist as exc:
            raise ValidationFailed(
                "unknown business_category", fields={"business_category": "invalid"}
            ) from exc
        try:
            country = Country.objects.get(code2=data["country_code2"].upper())
        except Country.DoesNotExist as exc:
            raise ValidationFailed(
                "unknown country_code2", fields={"country_code2": "invalid"}
            ) from exc

        user = User.objects.create_user(
            email=data["email"], password=data["password"],
            first_name=data["first_name"], last_name=data.get("last_name", ""),
        )

        business = Business.objects.create(
            category=category, country=country,
            slug=_unique_slug(Business, data["business_name"]),
            name=data["business_name"], display_name=data["business_name"],
            email=data["email"],
        )
        tenant.apply_rls(business_id=business.id, user_id=user.id)
        outlet = Outlet.all_objects.create(business=business, name="Main outlet", timezone=country.timezone)

        from apps.expense.models import DEFAULT_CATEGORIES, ExpenseCategory

        ExpenseCategory.objects.bulk_create(
            [ExpenseCategory(business=business, name=name) for name in DEFAULT_CATEGORIES]
        )

        bu = BusinessUser.all_objects.create(business=business, user=user, role=Role.OWNER)
        BusinessEntitlement.all_objects.create(
            business=business, plan_code="starter",
            status=BusinessEntitlement.Status.TRIAL, starts_at=timezone.now(),
        )

        tokens = auth_service.issue_token_pair(user=user, business_user=bu, request=request)
        return Response(
            {**tokens, "business_id": str(business.uuid), "outlet_id": str(outlet.uuid)},
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        from apps.member.models import BusinessUser

        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            user = User.objects.get(email__iexact=data["email"], is_active=True)
        except User.DoesNotExist:
            raise ValidationFailed("invalid credentials", fields={"email": "invalid"})
        if not user.check_password(data["password"]):
            raise ValidationFailed("invalid credentials", fields={"password": "invalid"})

        tenant.apply_rls(user_id=user.id)
        memberships = BusinessUser.all_objects.filter(
            user=user, status=BusinessUser.Status.ACTIVE
        ).select_related("business")
        if data.get("business_id"):
            bu = memberships.filter(business__uuid=data["business_id"]).first()
        else:
            bu = memberships.first()
        if bu is None:
            raise NotFound("no active membership for this user/business")

        tokens = auth_service.issue_token_pair(user=user, business_user=bu, request=request)
        return Response({**tokens, "business_id": str(bu.business.uuid)})


class RefreshView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RefreshSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            tokens = auth_service.rotate_refresh_token(
                serializer.validated_data["refresh_token"], request=request
            )
        except ValueError as exc:
            if str(exc) == "reused":
                raise PermissionDenied("refresh token already used; session revoked") from exc
            raise ValidationFailed("invalid or expired refresh token") from exc
        return Response(tokens)


class LogoutView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RefreshSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        auth_service.revoke_refresh_token(serializer.validated_data["refresh_token"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class SwitchBusinessView(APIView):
    """POST /v1/auth/switch-business/{business_id} — business_id is a uuid."""

    permission_classes = [IsAuthenticated]

    def post(self, request, business_uuid):
        from apps.member.models import BusinessUser

        bu = BusinessUser.all_objects.filter(
            user=request.user, business__uuid=business_uuid, status=BusinessUser.Status.ACTIVE
        ).select_related("business").first()
        if bu is None:
            raise NotFound("no active membership in that business")

        tokens = auth_service.issue_token_pair(user=request.user, business_user=bu, request=request)
        return Response({**tokens, "business_id": str(bu.business.uuid)})


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if not request.user.check_password(data["old_password"]):
            raise ValidationFailed("old password incorrect", fields={"old_password": "invalid"})
        request.user.set_password(data["new_password"])
        request.user.save(update_fields=["password"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """GET /v1/me — who am I, my role, outlets, effective permissions, and
    all my businesses (README "Access management").
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.member.models import BusinessUser

        bu = request.business_user
        outlet_uuids = list(
            bu.outlet_restrictions.values_list("outlet__uuid", flat=True)
        )
        my_businesses = BusinessUser.all_objects.filter(
            user=request.user, status=BusinessUser.Status.ACTIVE
        ).select_related("business")

        return Response({
            "first_name": request.user.first_name,
            "last_name": request.user.last_name,
            "email": request.user.email,
            "business_id": str(bu.business.uuid),
            "role": bu.get_role_display(),
            "outlets": [str(u) for u in outlet_uuids],
            "outlets_restricted": len(outlet_uuids) > 0,
            "permissions": sorted(bu.effective_permissions()),
            "businesses": [
                {"business_id": str(m.business.uuid), "name": m.business.name, "role": m.get_role_display()}
                for m in my_businesses
            ],
        })


def _unique_slug(model, name: str) -> str:
    from django.utils.text import slugify

    base = slugify(name)[:90] or "business"
    slug = base
    i = 2
    while model.objects.filter(slug=slug).exists():
        slug = f"{base}-{i}"
        i += 1
    return slug
