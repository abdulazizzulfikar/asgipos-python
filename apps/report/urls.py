from django.urls import path

from .views import (
    CashReportView,
    CommissionReportView,
    OpenDepositsReportView,
    PackagesReportView,
    PerformanceReportView,
    SalesReportView,
    StockExpiryReportView,
    StockReportView,
    VoidsRefundsReportView,
    WalletReportView,
)

urlpatterns = [
    path("reports/sales", SalesReportView.as_view()),
    path("reports/cash", CashReportView.as_view()),
    path("reports/open-deposits", OpenDepositsReportView.as_view()),
    path("reports/commissions", CommissionReportView.as_view()),
    path("reports/performance", PerformanceReportView.as_view()),
    path("reports/packages", PackagesReportView.as_view()),
    path("reports/wallet", WalletReportView.as_view()),
    path("reports/voids-refunds", VoidsRefundsReportView.as_view()),
    path("reports/stock-expiry", StockExpiryReportView.as_view()),
]
