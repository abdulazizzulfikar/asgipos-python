from django.utils import timezone
from rest_framework import status
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateDestroyAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import access
from apps.core.apperr import NotFound, ValidationFailed
from apps.core.storage import new_storage_key, save

from .models import AttachmentKind, ServiceRecord, ServiceRecordAttachment
from .serializers import ServiceRecordAttachmentSerializer, ServiceRecordSerializer


class _RecordsPermissionMixin:
    def get_permissions(self):
        self.permission_code = access.PERM_RECORDS_READ if self.request.method == "GET" else access.PERM_RECORDS_WRITE
        self.write = self.request.method != "GET"
        return super().get_permissions()


class ServiceRecordListCreateView(_RecordsPermissionMixin, ListCreateAPIView):
    serializer_class = ServiceRecordSerializer

    def get_queryset(self):
        qs = ServiceRecord.objects.all().outlet_scoped().order_by("-id")
        appointment_id = self.request.query_params.get("appointment_id")
        if appointment_id:
            qs = qs.filter(appointment__uuid=appointment_id)
        return qs

    def perform_create(self, serializer):
        appointment = serializer.validated_data["appointment"]
        serializer.save(business=appointment.business, outlet=appointment.outlet)


class ServiceRecordDetailView(_RecordsPermissionMixin, RetrieveUpdateDestroyAPIView):
    serializer_class = ServiceRecordSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"

    def get_queryset(self):
        return ServiceRecord.objects.all().outlet_scoped()

    def perform_destroy(self, instance):
        instance.deleted_at = timezone.now()
        instance.save(update_fields=["deleted_at"])

    def destroy(self, request, *args, **kwargs):
        super().destroy(request, *args, **kwargs)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ShareRecordView(APIView):
    """POST /v1/records/{id}/share — separate permission from read/write
    (PRD 5.8: `records.share`).
    """

    permission_code = access.PERM_RECORDS_SHARE
    write = True

    def post(self, request, id):
        try:
            record = ServiceRecord.objects.outlet_scoped().get(uuid=id)
        except ServiceRecord.DoesNotExist as exc:
            raise NotFound("record not found") from exc
        record.is_shared_with_customer = bool(request.data.get("is_shared_with_customer", True))
        record.save(update_fields=["is_shared_with_customer", "updated_at"])
        return Response(ServiceRecordSerializer(record).data)


class AttachmentUploadView(APIView):
    """POST /v1/records/{id}/attachments — direct multipart upload.

    Simplified from the Go design's two-step signed-URL flow (create
    metadata, then PUT to a presigned URL) since there's no S3-compatible
    store wired up yet; stores the file immediately and marks it
    `uploaded`. EXIF stripping (PRD 9) is not yet implemented — tracked in
    ARCHITECTURE.md.
    """

    permission_code = access.PERM_RECORDS_WRITE
    write = True

    def post(self, request, id):
        try:
            record = ServiceRecord.objects.outlet_scoped().get(uuid=id)
        except ServiceRecord.DoesNotExist as exc:
            raise NotFound("record not found") from exc

        file = request.FILES.get("file")
        if file is None:
            raise ValidationFailed("file is required", fields={"file": "required"})

        kind_name = request.data.get("kind", "image")
        kind = next((v for v, label in AttachmentKind.choices if label == kind_name), None)
        if kind is None:
            raise ValidationFailed("unknown kind", fields={"kind": kind_name})

        key = new_storage_key(record.business_id)
        size = save(key, file)

        attachment = ServiceRecordAttachment.objects.create(
            business=record.business, service_record=record, uploaded_by=request.business_user,
            kind=kind, tag=request.data.get("tag", ""), caption=request.data.get("caption", ""),
            storage_key=key, mime_type=getattr(file, "content_type", "") or "", size_bytes=size,
        )
        return Response(ServiceRecordAttachmentSerializer(attachment).data, status=status.HTTP_201_CREATED)
