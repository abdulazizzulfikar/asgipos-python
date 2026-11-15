from django.urls import path

from .views import (
    AttachmentUploadView,
    ServiceRecordDetailView,
    ServiceRecordListCreateView,
    ShareRecordView,
)

urlpatterns = [
    path("records", ServiceRecordListCreateView.as_view()),
    path("records/<uuid:id>", ServiceRecordDetailView.as_view()),
    path("records/<uuid:id>/share", ShareRecordView.as_view()),
    path("records/<uuid:id>/attachments", AttachmentUploadView.as_view()),
]
