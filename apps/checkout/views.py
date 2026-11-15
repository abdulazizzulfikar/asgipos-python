from django.utils import timezone
from rest_framework import status
from rest_framework.generics import ListCreateAPIView, RetrieveAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import access
from apps.core.apperr import NotFound, ValidationFailed

from . import services
from .models import BusinessPaymentMethod, Checkout, CheckoutItem, CheckoutStatus, Payment
from .serializers import (
    BusinessPaymentMethodSerializer,
    CheckoutItemSerializer,
    CheckoutSerializer,
    PaymentSerializer,
    RefundSerializer,
)


class _CheckoutReadWriteMixin:
    read_perm = access.PERM_CHECKOUT_READ
    write_perm = access.PERM_CHECKOUT_DRAFT

    def get_permissions(self):
        self.permission_code = self.read_perm if self.request.method == "GET" else self.write_perm
        self.write = self.request.method != "GET"
        return super().get_permissions()


class CheckoutListCreateView(_CheckoutReadWriteMixin, ListCreateAPIView):
    serializer_class = CheckoutSerializer

    def get_queryset(self):
        return Checkout.objects.all().outlet_scoped().order_by("-id")

    def perform_create(self, serializer):
        serializer.save(business=self.request.business_user.business, created_by=self.request.business_user)


class CheckoutDetailView(_CheckoutReadWriteMixin, RetrieveAPIView):
    serializer_class = CheckoutSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"

    def get_queryset(self):
        return Checkout.objects.all().outlet_scoped()


def _get_checkout(request, id):
    try:
        return Checkout.objects.outlet_scoped().get(uuid=id)
    except Checkout.DoesNotExist as exc:
        raise NotFound("checkout not found") from exc


class CheckoutItemListCreateView(APIView):
    permission_code = access.PERM_CHECKOUT_DRAFT
    write = True

    def post(self, request, id):
        checkout = _get_checkout(request, id)
        serializer = CheckoutItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        item = services.add_item(
            checkout,
            catalog_item=data.get("catalog_item"),
            description=data.get("description") or (
                data["catalog_item"].name if data.get("catalog_item") else ""
            ),
            line_type=data["line_type"], quantity=data["quantity"], unit_price=data["unit_price"],
            discount_amount=data.get("discount_amount") or 0, tax_amount=data.get("tax_amount") or 0,
            subject=data.get("subject"), created_by=request.business_user,
        )
        return Response(CheckoutItemSerializer(item).data, status=status.HTTP_201_CREATED)


class CheckoutItemDetailView(APIView):
    permission_code = access.PERM_CHECKOUT_DRAFT
    write = True

    def delete(self, request, id, item_id):
        checkout = _get_checkout(request, id)
        try:
            item = CheckoutItem.objects.get(uuid=item_id, checkout=checkout)
        except CheckoutItem.DoesNotExist as exc:
            raise NotFound("checkout item not found") from exc
        services.remove_item(checkout, item)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CheckoutItemTeamMembersView(APIView):
    permission_code = access.PERM_CHECKOUT_DRAFT
    write = True

    def put(self, request, id, item_id):
        from apps.team.models import TeamMember

        checkout = _get_checkout(request, id)
        try:
            item = CheckoutItem.objects.get(uuid=item_id, checkout=checkout)
        except CheckoutItem.DoesNotExist as exc:
            raise NotFound("checkout item not found") from exc

        splits = []
        for row in request.data.get("splits", []):
            try:
                tm = TeamMember.objects.get(uuid=row["team_member_id"])
            except TeamMember.DoesNotExist as exc:
                raise NotFound("team member not found") from exc
            splits.append({"team_member": tm, "share_percent": row["share_percent"], "remark": row.get("remark", "")})

        services.set_item_team_members(item, splits)
        item.refresh_from_db()
        return Response(CheckoutItemSerializer(item).data)


class CheckoutTransitionView(APIView):
    write = True

    def _checkout(self, request, id):
        return _get_checkout(request, id)


class MarkPendingView(CheckoutTransitionView):
    permission_code = access.PERM_CHECKOUT_DRAFT

    def post(self, request, id):
        checkout = self._checkout(request, id)
        services.mark_pending_payment(checkout)
        return Response(CheckoutSerializer(checkout).data)


class ReopenView(CheckoutTransitionView):
    permission_code = access.PERM_CHECKOUT_DRAFT

    def post(self, request, id):
        checkout = self._checkout(request, id)
        services.reopen_to_draft(checkout)
        return Response(CheckoutSerializer(checkout).data)


class CompleteView(CheckoutTransitionView):
    permission_code = access.PERM_CHECKOUT_COMPLETE

    def post(self, request, id):
        checkout = self._checkout(request, id)
        checkout = services.complete_checkout(checkout, completed_by=request.business_user)
        return Response(CheckoutSerializer(checkout).data)


class VoidView(CheckoutTransitionView):
    permission_code = access.PERM_CHECKOUT_VOID

    def post(self, request, id):
        checkout = self._checkout(request, id)
        reason = request.data.get("void_reason", "")
        checkout = services.void_checkout(checkout, reason=reason, voided_by=request.business_user)
        return Response(CheckoutSerializer(checkout).data)


class PaymentCreateView(APIView):
    permission_code = access.PERM_PAYMENT_CREATE
    write = True

    def post(self, request, id):
        checkout = _get_checkout(request, id)
        serializer = PaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        payment = services.add_payment(
            checkout, payment_method=data["payment_method"], amount=data["amount"],
            reference=data.get("reference", ""), remark=data.get("remark", ""),
            paid_at=data.get("paid_at"), created_by=request.business_user,
        )
        return Response(PaymentSerializer(payment).data, status=status.HTTP_201_CREATED)


class PaymentRefundView(APIView):
    permission_code = access.PERM_PAYMENT_REFUND
    write = True

    def post(self, request, id):
        try:
            original = Payment.objects.outlet_scoped().get(uuid=id)
        except Payment.DoesNotExist as exc:
            raise NotFound("payment not found") from exc
        serializer = RefundSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        refund = services.refund_payment(
            original, amount=serializer.validated_data["amount"],
            remark=serializer.validated_data["remark"], created_by=request.business_user,
        )
        return Response(PaymentSerializer(refund).data, status=status.HTTP_201_CREATED)


class BusinessPaymentMethodListView(APIView):
    def get_permissions(self):
        self.permission_code = None if self.request.method == "GET" else access.PERM_BUSINESS_MANAGE
        self.write = self.request.method != "GET"
        return super().get_permissions()

    def get(self, request):
        rows = BusinessPaymentMethod.objects.select_related("payment_method").order_by("sort_order")
        return Response(BusinessPaymentMethodSerializer(rows, many=True).data)

    def put(self, request):
        """Body: {"code": "cash", "is_active": true, "sort_order": 0} —
        upserts the business's opt-in for a global payment_method.
        """
        from apps.core.models import PaymentMethod

        code = request.data.get("code")
        try:
            method = PaymentMethod.objects.get(code=code)
        except PaymentMethod.DoesNotExist as exc:
            raise ValidationFailed("unknown payment method code", fields={"code": code}) from exc

        bpm, _ = BusinessPaymentMethod.objects.update_or_create(
            business=request.business_user.business, payment_method=method,
            defaults={
                "is_active": request.data.get("is_active", True),
                "sort_order": request.data.get("sort_order", 0),
            },
        )
        return Response(BusinessPaymentMethodSerializer(bpm).data)
