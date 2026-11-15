from rest_framework import serializers

from apps.appointment.models import Appointment, AppointmentItem
from apps.core.enumfields import EnumField
from apps.core.serializers import PublicUUIDRelatedField, UUIDModelSerializer
from apps.customer.models import CustomerSubject
from apps.team.models import TeamMember

from .models import AttachmentKind, RecordCategory, ServiceRecord, ServiceRecordAttachment


class ServiceRecordAttachmentSerializer(UUIDModelSerializer):
    kind = EnumField(AttachmentKind, read_only=True)
    url = serializers.SerializerMethodField()

    class Meta:
        model = ServiceRecordAttachment
        fields = ["id", "kind", "tag", "caption", "mime_type", "size_bytes", "taken_at", "url"]

    def get_url(self, obj):
        from apps.core.storage import sign_url

        return sign_url(obj.storage_key)


class ServiceRecordSerializer(UUIDModelSerializer):
    appointment_id = PublicUUIDRelatedField(
        source="appointment", slug_field="uuid", queryset=Appointment.objects.all()
    )
    appointment_item_id = PublicUUIDRelatedField(
        source="appointment_item", slug_field="uuid", queryset=AppointmentItem.objects.all(),
        required=False, allow_null=True,
    )
    subject_id = PublicUUIDRelatedField(
        source="subject", slug_field="uuid", queryset=CustomerSubject.objects.all(),
        required=False, allow_null=True,
    )
    author_team_member_id = PublicUUIDRelatedField(
        source="author_team_member", slug_field="uuid", queryset=TeamMember.objects.all()
    )
    category = EnumField(RecordCategory, required=False)
    attachments = ServiceRecordAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = ServiceRecord
        fields = [
            "id", "appointment_id", "appointment_item_id", "subject_id", "author_team_member_id",
            "category", "title", "body", "attributes", "is_shared_with_customer", "attachments",
        ]
