from django.urls import path

from .import_views import (
    CustomersImportTemplateView,
    ImportCustomersView,
    ImportSubjectsView,
    SubjectsImportTemplateView,
)
from .views import (
    AnonymizeCustomerView,
    CustomerDetailView,
    CustomerListCreateView,
    ExportCustomerView,
    SubjectDetailView,
    SubjectListCreateView,
)

urlpatterns = [
    path("imports/customers", ImportCustomersView.as_view()),
    path("imports/customers/template", CustomersImportTemplateView.as_view()),
    path("imports/subjects", ImportSubjectsView.as_view()),
    path("imports/subjects/template", SubjectsImportTemplateView.as_view()),
    path("customers", CustomerListCreateView.as_view()),
    path("customers/<uuid:id>", CustomerDetailView.as_view()),
    path("customers/<uuid:id>/anonymize", AnonymizeCustomerView.as_view()),
    path("customers/<uuid:id>/export", ExportCustomerView.as_view()),
    path("customers/<uuid:customer_id>/subjects", SubjectListCreateView.as_view()),
    path("subjects/<uuid:id>", SubjectDetailView.as_view()),
]
