"""Read-only cross-module reports (PRD section 10, extended by 15.3/15.7/
15.9). Deliberately the one app allowed to read other modules' tables
directly (see README "Module boundaries": report is exempt, and the arch
test there forbids it from writing).
"""

from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.checkout.models import Checkout, CheckoutItemTeamMember, CheckoutStatus, Payment, PaymentKind, TeamMemberCommission
from apps.core import access
from apps.stock.models import MovementType, OutletStock, StockMovement
from apps.wallet.models import CustomerPackageItem, CustomerWallet

TWOPLACES = Decimal("0.01")


class _ReportView(APIView):
    permission_code = access.PERM_REPORT_READ
    write = False

    def _date_range(self, request):
        return request.query_params.get("from"), request.query_params.get("to")


class SalesReportView(_ReportView):
    """Basis: `checkout.completed_at`, status=completed. DP and wallet
    top-up are excluded (PRD 10) — top-up uses line_type=4 which this
    query excludes by filtering `line_type__in=[1,2,3]`.
    """

    def get(self, request):
        date_from, date_to = self._date_range(request)
        qs = Checkout.objects.outlet_scoped().filter(status=CheckoutStatus.COMPLETED)
        if date_from:
            qs = qs.filter(completed_at__gte=date_from)
        if date_to:
            qs = qs.filter(completed_at__lte=date_to)

        group = request.query_params.get("group", "day")
        if group == "category":
            rows = (
                qs.values("items__line_type")
                .exclude(items__line_type=4)
                .annotate(total=Sum("items__line_total"))
                .order_by("items__line_type")
            )
            data = [{"line_type": r["items__line_type"], "total": str(r["total"] or 0)} for r in rows]
        else:
            rows = qs.annotate(day=TruncDate("completed_at")).values("day").annotate(
                total=Sum("total")
            ).order_by("day")
            data = [{"day": str(r["day"]), "total": str(r["total"] or 0)} for r in rows]

        return Response({"data": data, "grand_total": str(qs.aggregate(t=Sum("total"))["t"] or 0)})


class CashReportView(_ReportView):
    """Basis: `payment.paid_at` — includes DP and refunds (negative);
    extended with `expense_cash_out` and `net_cash_after_expenses` (README).
    """

    def get(self, request):
        from apps.expense.models import Expense, ExpenseStatus

        date_from, date_to = self._date_range(request)
        qs = Payment.objects.outlet_scoped()
        if date_from:
            qs = qs.filter(paid_at__gte=date_from)
        if date_to:
            qs = qs.filter(paid_at__lte=date_to)

        by_method = qs.values("payment_method__code").annotate(total=Sum("amount")).order_by("-total")
        gross = qs.aggregate(t=Sum("amount"))["t"] or Decimal("0")

        expenses = Expense.objects.outlet_scoped().filter(
            status=ExpenseStatus.RECORDED, payment_method__kind=1  # cash
        )
        if date_from:
            expenses = expenses.filter(spent_at__gte=date_from)
        if date_to:
            expenses = expenses.filter(spent_at__lte=date_to)
        expense_cash_out = -(expenses.aggregate(t=Sum("amount"))["t"] or Decimal("0"))

        return Response({
            "data": [{"method": r["payment_method__code"], "total": str(r["total"])} for r in by_method],
            "gross_total": str(gross),
            "expense_cash_out": str(expense_cash_out),
            "net_cash_after_expenses": str(gross + expense_cash_out),
        })


class OpenDepositsReportView(_ReportView):
    """Payments on a `draft`/`pending_payment` checkout (PRD 10) — the
    clinic's outstanding liability to customers.
    """

    def get(self, request):
        qs = Payment.objects.outlet_scoped().filter(
            kind=PaymentKind.PAYMENT,
            checkout__status__in=[CheckoutStatus.DRAFT, CheckoutStatus.PENDING_PAYMENT],
        ).select_related("checkout__customer")

        by_customer = {}
        for p in qs:
            customer = p.checkout.customer
            key = str(customer.uuid) if customer else "walk-in"
            row = by_customer.setdefault(key, {"customer_id": key, "customer_total": Decimal("0")})
            row["customer_total"] += p.amount

        total = sum((r["customer_total"] for r in by_customer.values()), Decimal("0"))
        return Response({
            "data": [{**r, "customer_total": str(r["customer_total"])} for r in by_customer.values()],
            "total": str(total),
        })


class CommissionReportView(_ReportView):
    """Per team member/period, by `earned_at`; void excluded. A team
    member sees only their own rows, a manager sees everyone (README).
    """

    def get(self, request):
        date_from, date_to = self._date_range(request)
        qs = TeamMemberCommission.objects.outlet_scoped().filter(status=1)  # earned
        if date_from:
            qs = qs.filter(earned_at__gte=date_from)
        if date_to:
            qs = qs.filter(earned_at__lte=date_to)

        from apps.member.models import Role

        if request.business_user.role == Role.TEAM_MEMBER:
            qs = qs.filter(team_member__business_user=request.business_user)

        rows = qs.values("team_member__uuid").annotate(total=Sum("amount"), count=Count("id")).order_by("-total")
        return Response({
            "data": [
                {"team_member_id": str(r["team_member__uuid"]), "total": str(r["total"]), "count": r["count"]}
                for r in rows
            ],
        })


class PerformanceReportView(_ReportView):
    def get(self, request):
        date_from, date_to = self._date_range(request)
        qs = CheckoutItemTeamMember.objects.outlet_scoped().filter(
            checkout_item__checkout__status=CheckoutStatus.COMPLETED
        )
        if date_from:
            qs = qs.filter(checkout_item__checkout__completed_at__gte=date_from)
        if date_to:
            qs = qs.filter(checkout_item__checkout__completed_at__lte=date_to)

        data = {}
        for citm in qs.select_related("checkout_item", "team_member"):
            item = citm.checkout_item
            sales_amount = (item.quantity * item.unit_price - item.discount_amount) * citm.share_percent / Decimal("100")
            key = str(citm.team_member.uuid)
            row = data.setdefault(key, {"team_member_id": key, "sales_amount": Decimal("0"), "service_count": 0})
            row["sales_amount"] += sales_amount
            row["service_count"] += 1

        return Response({
            # Quantize to money's usual 2 decimal places: `share_percent /
            # Decimal("100")` otherwise leaves extra precision (e.g.
            # "200000.000000"), inconsistent with every other report.
            "data": [
                {**r, "sales_amount": str(r["sales_amount"].quantize(TWOPLACES, rounding=ROUND_HALF_UP))}
                for r in data.values()
            ],
        })


class StockReportView(_ReportView):
    def get(self, request):
        balances = OutletStock.objects.outlet_scoped().select_related("catalog_item", "outlet")
        return Response({
            "data": [
                {
                    "outlet_id": str(b.outlet.uuid), "catalog_item_id": str(b.catalog_item.uuid),
                    "name": b.catalog_item.name, "quantity": str(b.quantity),
                    "min_stock": str(b.catalog_item.min_stock) if b.catalog_item.min_stock is not None else None,
                    "low_stock": b.catalog_item.min_stock is not None and b.quantity < b.catalog_item.min_stock,
                }
                for b in balances
            ],
        })


class StockExpiryReportView(_ReportView):
    """From `receive` movements only — approximate, since sales don't
    decrement a specific batch (PRD 15.3).
    """

    def get(self, request):
        rows = StockMovement.objects.outlet_scoped().filter(
            movement_type=MovementType.RECEIVE, expiry_date__isnull=False
        ).select_related("catalog_item").order_by("expiry_date")
        return Response({
            "data": [
                {
                    "catalog_item_id": str(m.catalog_item.uuid), "name": m.catalog_item.name,
                    "batch_no": m.batch_no, "expiry_date": str(m.expiry_date), "quantity": str(m.quantity),
                }
                for m in rows
            ],
        })


class PackagesReportView(_ReportView):
    def get(self, request):
        from apps.wallet.services import remaining_quantity

        items = CustomerPackageItem.objects.filter(
            business=request.business_user.business
        ).select_related("customer_package__customer", "component_item")
        return Response({
            "data": [
                {
                    "customer_id": str(i.customer_package.customer.uuid),
                    "component_item": i.component_item.name,
                    "remaining": str(remaining_quantity(i)),
                }
                for i in items
            ],
        })


class WalletReportView(_ReportView):
    def get(self, request):
        total = CustomerWallet.objects.filter(
            business=request.business_user.business
        ).aggregate(t=Sum("balance"))["t"] or Decimal("0")
        return Response({"total_liability": str(total)})


class VoidsRefundsReportView(_ReportView):
    def get(self, request):
        date_from, date_to = self._date_range(request)
        voids = Checkout.objects.outlet_scoped().filter(status=CheckoutStatus.VOID)
        refunds = Payment.objects.outlet_scoped().filter(kind=PaymentKind.REFUND)
        if date_from:
            voids = voids.filter(voided_at__gte=date_from)
            refunds = refunds.filter(paid_at__gte=date_from)
        if date_to:
            voids = voids.filter(voided_at__lte=date_to)
            refunds = refunds.filter(paid_at__lte=date_to)

        return Response({
            "voids": [
                {"checkout_id": str(c.uuid), "number": c.number, "reason": c.void_reason, "voided_at": str(c.voided_at)}
                for c in voids
            ],
            "refunds": [
                {"payment_id": str(p.uuid), "amount": str(p.amount), "remark": p.remark, "paid_at": str(p.paid_at)}
                for p in refunds
            ],
        })
