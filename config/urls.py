"""Root URL configuration — mirrors asgipos-go's api/openapi.yaml routes
(see docs/ARCHITECTURE.md). Each app's `urls.py` is mounted under /v1/...
as that module is built out.
"""

from django.contrib import admin
from django.urls import include, path

from apps.core.auth_views import MeView
from apps.core.views import health, metrics, ready, serve_file

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health", health),
    path("ready", ready),
    path("metrics", metrics),
    path("v1/files/<str:key>", serve_file),
    path("v1/auth/", include("apps.core.auth_urls")),
    path("v1/me", MeView.as_view()),
    path("v1/", include("apps.business.urls")),
    path("v1/", include("apps.outlet.urls")),
    path("v1/", include("apps.member.urls")),
    path("v1/", include("apps.customer.urls")),
    path("v1/", include("apps.catalog.urls")),
    path("v1/", include("apps.team.urls")),
    path("v1/", include("apps.appointment.urls")),
    path("v1/", include("apps.checkout.urls")),
    path("v1/", include("apps.wallet.urls")),
    path("v1/", include("apps.stock.urls")),
    path("v1/", include("apps.records.urls")),
    path("v1/", include("apps.reminder.urls")),
    path("v1/", include("apps.expense.urls")),
    path("v1/", include("apps.attendance.urls")),
    path("v1/", include("apps.audit.urls")),
    path("v1/", include("apps.report.urls")),
]
