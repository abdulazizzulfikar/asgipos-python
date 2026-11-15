from django.urls import path

from .views import OutletDetailView, OutletListCreateView

urlpatterns = [
    path("outlets", OutletListCreateView.as_view()),
    path("outlets/<uuid:id>", OutletDetailView.as_view()),
]
