from django.urls import path

from .views import (
    AttendanceAdjustView,
    AttendanceListView,
    AttendanceSummaryView,
    ClockInView,
    ClockOutView,
    NotClockedOutView,
)

urlpatterns = [
    path("attendance", AttendanceListView.as_view()),
    path("attendance/clock-in", ClockInView.as_view()),
    path("attendance/clock-out", ClockOutView.as_view()),
    path("attendance/<uuid:id>", AttendanceAdjustView.as_view()),
    path("attendance/summary", AttendanceSummaryView.as_view()),
    path("attendance/not-clocked-out", NotClockedOutView.as_view()),
]
