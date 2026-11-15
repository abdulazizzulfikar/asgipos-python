from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import CatalogItem
from apps.core import access
from apps.core.apperr import NotFound
from apps.outlet.models import Outlet

from . import services
from .models import OutletStock, StockMovement
from .serializers import (
    AdjustStockSerializer,
    OutletStockSerializer,
    ReceiveSerializer,
    StockMovementSerializer,
)


class StockBalanceListView(ListAPIView):
    serializer_class = OutletStockSerializer
    permission_code = access.PERM_STOCK_READ
    write = False

    def get_queryset(self):
        return OutletStock.objects.select_related("catalog_item", "outlet").outlet_scoped().order_by("-id")


class StockMovementListView(ListAPIView):
    serializer_class = StockMovementSerializer
    permission_code = access.PERM_STOCK_READ
    write = False

    def get_queryset(self):
        return StockMovement.objects.outlet_scoped().order_by("-id")


def _lookup(model, uuid, label):
    try:
        return model.objects.get(uuid=uuid)
    except model.DoesNotExist as exc:
        raise NotFound(f"{label} not found") from exc


class StockReceiveView(APIView):
    permission_code = access.PERM_STOCK_RECEIVE
    write = True

    def post(self, request):
        serializer = ReceiveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        outlet = _lookup(Outlet, data["outlet_id"], "outlet")
        catalog_item = _lookup(CatalogItem, data["catalog_item_id"], "catalog_item")
        movement = services.receive(
            business=request.business_user.business, outlet=outlet, catalog_item=catalog_item,
            quantity=data["quantity"], batch_no=data.get("batch_no") or None,
            expiry_date=data.get("expiry_date"), unit_cost=data.get("unit_cost", 0),
            remark=data.get("remark", ""), created_by=request.business_user,
        )
        return Response(StockMovementSerializer(movement).data, status=201)


class StockAdjustView(APIView):
    permission_code = access.PERM_STOCK_ADJUST
    write = True

    def post(self, request):
        serializer = AdjustStockSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        outlet = _lookup(Outlet, data["outlet_id"], "outlet")
        catalog_item = _lookup(CatalogItem, data["catalog_item_id"], "catalog_item")
        movement = services.adjust(
            business=request.business_user.business, outlet=outlet, catalog_item=catalog_item,
            quantity=data["quantity"], remark=data.get("remark", ""), created_by=request.business_user,
        )
        return Response(StockMovementSerializer(movement).data, status=201)
