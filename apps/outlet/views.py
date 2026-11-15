from django.utils import timezone
from rest_framework import status
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateDestroyAPIView
from rest_framework.response import Response

from apps.core import access
from apps.core.guard import check_limit

from .models import Outlet
from .serializers import OutletSerializer


class OutletListCreateView(ListCreateAPIView):
    serializer_class = OutletSerializer

    def get_queryset(self):
        # NOT a `queryset = Outlet.objects.all()` class attribute: that
        # expression would run once at import time, before any tenant
        # scope exists, permanently baking in an unfiltered queryset
        # (TenantManager only filters by tenant.current_scope() at the
        # moment .all()/.get_queryset() actually runs).
        return Outlet.objects.all()

    def get_permissions(self):
        self.permission_code = None if self.request.method == "GET" else access.PERM_OUTLET_MANAGE
        self.write = self.request.method != "GET"
        return super().get_permissions()

    def perform_create(self, serializer):
        business = self.request.business_user.business
        check_limit(business, resource="outlets", current_count=Outlet.objects.count())
        serializer.save(business=business)

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "outlet.create")


class OutletDetailView(RetrieveUpdateDestroyAPIView):
    serializer_class = OutletSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"

    def get_queryset(self):
        return Outlet.objects.all()

    def get_permissions(self):
        self.permission_code = None if self.request.method == "GET" else access.PERM_OUTLET_MANAGE
        self.write = self.request.method != "GET"
        return super().get_permissions()

    def perform_update(self, serializer):
        serializer.save()

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "outlet.update")

    def perform_destroy(self, instance):
        instance.deleted_at = timezone.now()
        instance.save(update_fields=["deleted_at"])

        from apps.audit.helpers import log_write

        log_write(self.request, instance, "outlet.delete")

    def destroy(self, request, *args, **kwargs):
        super().destroy(request, *args, **kwargs)
        return Response(status=status.HTTP_204_NO_CONTENT)
