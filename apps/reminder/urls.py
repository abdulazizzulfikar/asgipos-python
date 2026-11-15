from django.urls import path

from .views import ReminderDetailView, ReminderListCreateView, ReminderStatusView

urlpatterns = [
    path("reminders", ReminderListCreateView.as_view()),
    path("reminders/<uuid:id>", ReminderDetailView.as_view()),
    path("reminders/<uuid:id>/status", ReminderStatusView.as_view()),
]
