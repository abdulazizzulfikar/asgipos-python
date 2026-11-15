from django.urls import path

from .views import (
    AppointmentDetailView,
    AppointmentItemDetailView,
    AppointmentItemListCreateView,
    AppointmentListCreateView,
    AppointmentStatusView,
)

urlpatterns = [
    path("appointments", AppointmentListCreateView.as_view()),
    path("appointments/<uuid:id>", AppointmentDetailView.as_view()),
    path("appointments/<uuid:id>/status", AppointmentStatusView.as_view()),
    path("appointments/<uuid:appointment_id>/items", AppointmentItemListCreateView.as_view()),
    path(
        "appointments/<uuid:appointment_id>/items/<uuid:item_id>",
        AppointmentItemDetailView.as_view(),
    ),
]
