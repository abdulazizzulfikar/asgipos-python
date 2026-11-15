from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.checkout.models import CheckoutItem, Payment
from apps.core import access
from apps.core.apperr import NotFound
from apps.customer.models import Customer

from . import services
from .models import CustomerPackage, CustomerPackageItem
from .serializers import (
    AdjustSerializer,
    CustomerPackageSerializer,
    RedeemSerializer,
    RefundWalletSerializer,
    TopUpSerializer,
    WalletEntrySerializer,
    WalletSerializer,
)


def _customer(uuid):
    try:
        return Customer.objects.get(uuid=uuid)
    except Customer.DoesNotExist as exc:
        raise NotFound("customer not found") from exc


class WalletDetailView(APIView):
    permission_code = access.PERM_WALLET_READ
    write = False

    def get(self, request, id):
        customer = _customer(id)
        wallet = services.get_or_create_wallet(customer)
        entries = customer.wallet_entries.order_by("-id")[:50]
        return Response({
            **WalletSerializer(wallet).data,
            "entries": WalletEntrySerializer(entries, many=True).data,
        })


class WalletTopUpView(APIView):
    permission_code = access.PERM_WALLET_TOPUP
    write = True

    def post(self, request, id):
        customer = _customer(id)
        serializer = TopUpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            checkout_item = CheckoutItem.objects.get(uuid=serializer.validated_data["checkout_item_id"])
        except CheckoutItem.DoesNotExist as exc:
            raise NotFound("checkout_item not found") from exc

        entry = services.top_up(
            customer, amount=serializer.validated_data["amount"], checkout_item=checkout_item,
            created_by=request.business_user, idempotency_key=request.headers.get("Idempotency-Key"),
        )
        return Response(WalletEntrySerializer(entry).data, status=status.HTTP_201_CREATED)


class WalletAdjustView(APIView):
    permission_code = access.PERM_WALLET_ADJUST
    write = True

    def post(self, request, id):
        customer = _customer(id)
        serializer = AdjustSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry = services.adjust(
            customer, amount=serializer.validated_data["amount"], remark=serializer.validated_data["remark"],
            created_by=request.business_user,
        )

        from apps.audit.helpers import log_write

        log_write(request, entry, "wallet.adjust", after={"amount": str(entry.amount), "remark": entry.remark})
        return Response(WalletEntrySerializer(entry).data, status=status.HTTP_201_CREATED)


class WalletRefundView(APIView):
    permission_code = access.PERM_WALLET_ADJUST
    write = True

    def post(self, request, id):
        customer = _customer(id)
        serializer = RefundWalletSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry = services.refund(
            customer, amount=serializer.validated_data["amount"], remark=serializer.validated_data["remark"],
            created_by=request.business_user,
        )

        from apps.audit.helpers import log_write

        log_write(request, entry, "wallet.refund", after={"amount": str(entry.amount), "remark": entry.remark})
        return Response(WalletEntrySerializer(entry).data, status=status.HTTP_201_CREATED)


class CustomerPackageListView(APIView):
    permission_code = access.PERM_PACKAGE_READ
    write = False

    def get(self, request, id):
        customer = _customer(id)
        packages = CustomerPackage.objects.filter(customer=customer).prefetch_related("components")
        return Response(CustomerPackageSerializer(packages, many=True).data)


class PackageRedeemView(APIView):
    """POST /v1/checkouts/{id}/package-redemptions"""

    permission_code = access.PERM_PACKAGE_REDEEM
    write = True

    def post(self, request, id):
        from apps.checkout.models import Checkout

        try:
            Checkout.objects.outlet_scoped().get(uuid=id)
        except Checkout.DoesNotExist as exc:
            raise NotFound("checkout not found") from exc

        serializer = RedeemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            package_item = CustomerPackageItem.objects.get(uuid=data["package_item_id"])
            checkout_item = CheckoutItem.objects.get(uuid=data["checkout_item_id"])
        except (CustomerPackageItem.DoesNotExist, CheckoutItem.DoesNotExist) as exc:
            raise NotFound("package item or checkout item not found") from exc

        redemption = services.redeem(
            package_item, checkout_item=checkout_item, quantity=data["quantity"],
            created_by=request.business_user,
        )
        return Response(
            {"id": str(redemption.uuid), "quantity": str(redemption.quantity)},
            status=status.HTTP_201_CREATED,
        )
