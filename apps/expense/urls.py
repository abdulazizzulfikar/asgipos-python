from django.urls import path

from .views import (
    ExpenseCategoryDetailView,
    ExpenseCategoryListCreateView,
    ExpenseDetailView,
    ExpenseListCreateView,
    ExpenseReceiptView,
    ExpenseSummaryView,
    VoidExpenseView,
)

urlpatterns = [
    path("expense-categories", ExpenseCategoryListCreateView.as_view()),
    path("expense-categories/<uuid:id>", ExpenseCategoryDetailView.as_view()),
    path("expenses", ExpenseListCreateView.as_view()),
    path("expenses/<uuid:id>", ExpenseDetailView.as_view()),
    path("expenses/<uuid:id>/void", VoidExpenseView.as_view()),
    path("expenses/<uuid:id>/receipt", ExpenseReceiptView.as_view()),
    path("expenses/summary", ExpenseSummaryView.as_view()),
]
