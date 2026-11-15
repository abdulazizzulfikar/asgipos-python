from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import access
from apps.core.apperr import Conflict, NotFound, ValidationFailed

from .models import Expense, ExpenseCategory, ExpenseStatus
from .serializers import ExpenseCategorySerializer, ExpenseSerializer, VoidExpenseSerializer


class _ExpensePermissionMixin:
    def get_permissions(self):
        self.permission_code = access.PERM_EXPENSE_READ if self.request.method == "GET" else access.PERM_EXPENSE_WRITE
        self.write = self.request.method != "GET"
        return super().get_permissions()


class ExpenseCategoryListCreateView(_ExpensePermissionMixin, ListCreateAPIView):
    serializer_class = ExpenseCategorySerializer

    def get_queryset(self):
        return ExpenseCategory.objects.all().order_by("name")

    def perform_create(self, serializer):
        serializer.save(business=self.request.business_user.business)


class ExpenseCategoryDetailView(_ExpensePermissionMixin, RetrieveUpdateAPIView):
    serializer_class = ExpenseCategorySerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"

    def get_queryset(self):
        return ExpenseCategory.objects.all()


class ExpenseListCreateView(_ExpensePermissionMixin, ListCreateAPIView):
    serializer_class = ExpenseSerializer

    def get_queryset(self):
        return Expense.objects.all().outlet_scoped().order_by("-spent_at")

    def perform_create(self, serializer):
        serializer.save(business=self.request.business_user.business, created_by=self.request.business_user)

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "expense.create")


class ExpenseDetailView(_ExpensePermissionMixin, RetrieveUpdateAPIView):
    serializer_class = ExpenseSerializer

    def get_queryset(self):
        return Expense.objects.all().outlet_scoped()

    lookup_field = "uuid"
    lookup_url_kwarg = "id"

    def perform_update(self, serializer):
        if serializer.instance.status == ExpenseStatus.VOID:
            raise Conflict("a void expense cannot be edited")
        serializer.save()

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "expense.update")


class VoidExpenseView(APIView):
    permission_code = access.PERM_EXPENSE_VOID
    write = True

    def post(self, request, id):
        try:
            expense = Expense.objects.outlet_scoped().get(uuid=id)
        except Expense.DoesNotExist as exc:
            raise NotFound("expense not found") from exc
        if expense.status == ExpenseStatus.VOID:
            raise Conflict("expense is already void")

        serializer = VoidExpenseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        expense.status = ExpenseStatus.VOID
        expense.void_reason = serializer.validated_data["void_reason"]
        expense.voided_by = request.business_user
        expense.voided_at = timezone.now()
        expense.save(update_fields=["status", "void_reason", "voided_by", "voided_at", "updated_at"])

        from apps.audit.helpers import log_write

        log_write(request, expense, "expense.void", after={"void_reason": expense.void_reason})
        return Response(ExpenseSerializer(expense).data)


class ExpenseReceiptView(APIView):
    permission_code = access.PERM_EXPENSE_WRITE
    write = True

    def post(self, request, id):
        from apps.core.storage import new_storage_key, save

        try:
            expense = Expense.objects.outlet_scoped().get(uuid=id)
        except Expense.DoesNotExist as exc:
            raise NotFound("expense not found") from exc

        file = request.FILES.get("file")
        if file is None:
            raise ValidationFailed("file is required", fields={"file": "required"})

        key = new_storage_key(expense.business_id)
        save(key, file)
        expense.receipt_storage_key = key
        expense.save(update_fields=["receipt_storage_key", "updated_at"])

        from apps.core.storage import sign_url

        return Response({"receipt_url": sign_url(key)})


class ExpenseSummaryView(APIView):
    permission_code = access.PERM_EXPENSE_READ
    write = False

    def get(self, request):
        from apps.stock.models import MovementType, StockMovement

        qs = Expense.objects.all().outlet_scoped().filter(status=ExpenseStatus.RECORDED)
        date_from = request.query_params.get("from")
        date_to = request.query_params.get("to")
        if date_from:
            qs = qs.filter(spent_at__gte=date_from)
        if date_to:
            qs = qs.filter(spent_at__lte=date_to)

        by_category = (
            qs.values("expense_category__uuid", "expense_category__name")
            .annotate(total=Sum("amount"))
            .order_by("-total")
        )

        receipts = StockMovement.objects.outlet_scoped().filter(movement_type=MovementType.RECEIVE)
        if date_from:
            receipts = receipts.filter(created_at__gte=date_from)
        if date_to:
            receipts = receipts.filter(created_at__lte=date_to)
        stock_total = sum(
            (m.quantity * m.unit_cost for m in receipts), Decimal("0")
        )

        return Response({
            "data": [
                {"category": row["expense_category__name"], "total": str(row["total"])}
                for row in by_category
            ],
            # Not auto-merged with `data` above (PRD 15.9): routine stock
            # purchases are a separate money source from `expense`.
            "stock_receipts": {"total": str(stock_total), "count": receipts.count()},
        })
