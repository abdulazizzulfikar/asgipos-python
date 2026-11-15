from django.urls import path

from .views import (
    BusinessPaymentMethodListView,
    CheckoutDetailView,
    CheckoutItemDetailView,
    CheckoutItemListCreateView,
    CheckoutItemTeamMembersView,
    CheckoutListCreateView,
    CompleteView,
    MarkPendingView,
    PaymentCreateView,
    PaymentRefundView,
    ReopenView,
    VoidView,
)

urlpatterns = [
    path("checkouts", CheckoutListCreateView.as_view()),
    path("checkouts/<uuid:id>", CheckoutDetailView.as_view()),
    path("checkouts/<uuid:id>/items", CheckoutItemListCreateView.as_view()),
    path("checkouts/<uuid:id>/items/<uuid:item_id>", CheckoutItemDetailView.as_view()),
    path(
        "checkouts/<uuid:id>/items/<uuid:item_id>/team-members",
        CheckoutItemTeamMembersView.as_view(),
    ),
    path("checkouts/<uuid:id>/pending", MarkPendingView.as_view()),
    path("checkouts/<uuid:id>/reopen", ReopenView.as_view()),
    path("checkouts/<uuid:id>/complete", CompleteView.as_view()),
    path("checkouts/<uuid:id>/void", VoidView.as_view()),
    path("checkouts/<uuid:id>/payments", PaymentCreateView.as_view()),
    path("payments/<uuid:id>/refund", PaymentRefundView.as_view()),
    path("payment-methods", BusinessPaymentMethodListView.as_view()),
]
