import secrets

from django.db import transaction
from rest_framework import status
from rest_framework.generics import ListAPIView, RetrieveUpdateAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import access
from apps.core.apperr import NotFound, PermissionDenied, ValidationFailed
from apps.core.auth_service import revoke_all_for_business_user
from apps.core.models import User

from .models import BusinessUser, BusinessUserOutlet, BusinessUserPermission, Role
from .serializers import BusinessUserSerializer, InviteMemberSerializer, SetPermissionsSerializer


class MemberListCreateView(ListAPIView):
    serializer_class = BusinessUserSerializer

    def get_queryset(self):
        return BusinessUser.objects.select_related("user")

    def get_permissions(self):
        self.permission_code = access.PERM_USER_MANAGE if self.request.method == "POST" else None
        self.write = self.request.method == "POST"
        return super().get_permissions()

    @transaction.atomic
    def post(self, request):
        serializer = InviteMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        business = request.business_user.business

        if BusinessUser.objects.filter(business=business, user__email__iexact=data["email"]).exists():
            raise ValidationFailed("already a member of this business", fields={"email": "taken"})

        user, _ = User.objects.get_or_create(
            email__iexact=data["email"],
            defaults={
                "email": data["email"], "first_name": data["first_name"], "last_name": data["last_name"],
            },
        )
        if not user.has_usable_password():
            user.set_password(secrets.token_urlsafe(24))  # pending: real invite/reset-link flow
            user.save(update_fields=["password"])

        bu = BusinessUser.all_objects.create(business=business, user=user, role=data["role"])

        from apps.audit.helpers import log_write

        log_write(request, bu, "member.invite")
        return Response(BusinessUserSerializer(bu).data, status=status.HTTP_201_CREATED)


class MemberDetailView(RetrieveUpdateAPIView):
    serializer_class = BusinessUserSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"
    permission_code = access.PERM_USER_MANAGE
    write = True

    def get_queryset(self):
        return BusinessUser.objects.select_related("user")

    def perform_update(self, serializer):
        instance = serializer.instance
        if instance.role == Role.OWNER:
            raise PermissionDenied("the owner membership cannot be changed through the API")
        if instance.user_id == self.request.user.id:
            raise PermissionDenied("you cannot change your own membership")

        outlet_ids = serializer.validated_data.pop("outlet_ids", None)
        bu = serializer.save()
        if outlet_ids is not None:
            BusinessUserOutlet.all_objects.filter(business_user=bu).delete()
            BusinessUserOutlet.all_objects.bulk_create(
                [BusinessUserOutlet(business=bu.business, business_user=bu, outlet=o) for o in outlet_ids]
            )
        bu.bump_perm_version()
        if bu.status == BusinessUser.Status.SUSPENDED:
            revoke_all_for_business_user(bu.id)

        from apps.audit.helpers import log_write

        log_write(self.request, bu, "member.update")


class MemberPermissionsView(APIView):
    permission_code = access.PERM_USER_MANAGE
    write = True

    @transaction.atomic
    def put(self, request, id):
        try:
            bu = BusinessUser.objects.select_related("user").get(uuid=id)
        except BusinessUser.DoesNotExist as exc:
            raise NotFound("member not found") from exc
        if bu.role == Role.OWNER:
            raise PermissionDenied("the owner membership cannot be changed through the API")

        serializer = SetPermissionsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        unknown = set(serializer.validated_data["codes"]) - access.ALL_PERMISSIONS
        if unknown:
            raise ValidationFailed("unknown permission code(s)", fields={"codes": sorted(unknown)})

        BusinessUserPermission.all_objects.filter(business_user=bu).delete()
        BusinessUserPermission.all_objects.bulk_create([
            BusinessUserPermission(business=bu.business, business_user=bu, code=c)
            for c in serializer.validated_data["codes"]
        ])
        bu.bump_perm_version()

        from apps.audit.helpers import log_write

        log_write(request, bu, "member.set_permissions", after={"codes": serializer.validated_data["codes"]})
        return Response(BusinessUserSerializer(bu).data)
