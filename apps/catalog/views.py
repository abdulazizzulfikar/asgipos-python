from django.utils import timezone
from rest_framework import status
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateDestroyAPIView
from rest_framework.response import Response

from apps.core import access
from apps.core.apperr import NotFound, ValidationFailed

from .models import CatalogItem, ItemType, PackageComponent
from .serializers import CatalogItemSerializer, PackageComponentSerializer


class _CatalogPermissionMixin:
    def get_permissions(self):
        self.permission_code = access.PERM_CATALOG_READ if self.request.method == "GET" else access.PERM_CATALOG_WRITE
        self.write = self.request.method != "GET"
        return super().get_permissions()


class CatalogItemListCreateView(_CatalogPermissionMixin, ListCreateAPIView):
    serializer_class = CatalogItemSerializer

    def get_queryset(self):
        # Fresh `CatalogItem.objects.all()` here, not `super().get_queryset()`:
        # the latter would fall back to a `queryset` class attribute, which
        # (if set) is evaluated once at import time, before any tenant scope
        # exists, permanently baking in an unfiltered queryset.
        qs = CatalogItem.objects.all().order_by("-id")
        item_type = self.request.query_params.get("type")
        if item_type:
            qs = qs.filter(type=_type_filter_value(item_type))
        return qs

    def perform_create(self, serializer):
        serializer.save(business=self.request.business_user.business)

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "catalog_item.create")


def _type_filter_value(name: str) -> int:
    for value, label in ItemType.choices:
        if label == name:
            return value
    raise ValidationFailed("unknown type filter", fields={"type": name})


class CatalogItemDetailView(_CatalogPermissionMixin, RetrieveUpdateDestroyAPIView):
    serializer_class = CatalogItemSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"

    def get_queryset(self):
        return CatalogItem.objects.all()

    def perform_update(self, serializer):
        serializer.save()

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "catalog_item.update")

    def perform_destroy(self, instance):
        instance.deleted_at = timezone.now()
        instance.save(update_fields=["deleted_at"])

        from apps.audit.helpers import log_write

        log_write(self.request, instance, "catalog_item.delete")

    def destroy(self, request, *args, **kwargs):
        super().destroy(request, *args, **kwargs)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PackageComponentListCreateView(_CatalogPermissionMixin, ListCreateAPIView):
    serializer_class = PackageComponentSerializer

    def _package(self):
        try:
            return CatalogItem.objects.get(uuid=self.kwargs["package_id"], type=ItemType.PACKAGE)
        except CatalogItem.DoesNotExist as exc:
            raise NotFound("package not found") from exc

    def get_queryset(self):
        return PackageComponent.objects.filter(package=self._package())

    def perform_create(self, serializer):
        package = self._package()
        serializer.save(business=package.business, package=package)


class PackageComponentDetailView(_CatalogPermissionMixin, RetrieveUpdateDestroyAPIView):
    serializer_class = PackageComponentSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"

    def get_queryset(self):
        return PackageComponent.objects.all()
