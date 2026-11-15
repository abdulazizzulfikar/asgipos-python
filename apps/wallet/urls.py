from django.urls import path

from .views import (
    CustomerPackageListCreateView,
    PackageRedeemView,
    WalletAdjustView,
    WalletDetailView,
    WalletRefundView,
    WalletTopUpView,
)

urlpatterns = [
    path("customers/<uuid:id>/wallet", WalletDetailView.as_view()),
    path("customers/<uuid:id>/wallet/topup", WalletTopUpView.as_view()),
    path("customers/<uuid:id>/wallet/adjust", WalletAdjustView.as_view()),
    path("customers/<uuid:id>/wallet/refund", WalletRefundView.as_view()),
    path("customers/<uuid:id>/packages", CustomerPackageListCreateView.as_view()),
    path("checkouts/<uuid:id>/package-redemptions", PackageRedeemView.as_view()),
]
