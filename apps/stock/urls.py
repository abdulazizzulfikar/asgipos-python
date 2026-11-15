from django.urls import path

from .views import StockAdjustView, StockBalanceListView, StockMovementListView, StockReceiveView

urlpatterns = [
    path("stock", StockBalanceListView.as_view()),
    path("stock/movements", StockMovementListView.as_view()),
    path("stock/receive", StockReceiveView.as_view()),
    path("stock/adjust", StockAdjustView.as_view()),
]
