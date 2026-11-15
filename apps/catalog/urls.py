from django.urls import path

from .views import (
    CatalogItemDetailView,
    CatalogItemListCreateView,
    PackageComponentDetailView,
    PackageComponentListCreateView,
)

urlpatterns = [
    path("catalog/items", CatalogItemListCreateView.as_view()),
    path("catalog/items/<uuid:id>", CatalogItemDetailView.as_view()),
    path("catalog/items/<uuid:package_id>/components", PackageComponentListCreateView.as_view()),
    path("catalog/components/<uuid:id>", PackageComponentDetailView.as_view()),
]
