from rest_framework import serializers

from apps.core.enumfields import EnumField
from apps.core.serializers import PublicUUIDRelatedField, UUIDModelSerializer
from apps.customer.models import CustomerSubject

from .models import ReminderKind, ReminderStatus, SubjectReminder


class SubjectReminderSerializer(UUIDModelSerializer):
    subject_id = PublicUUIDRelatedField(
        source="subject", slug_field="uuid", queryset=CustomerSubject.objects.all()
    )
    kind = EnumField(ReminderKind)
    status = EnumField(ReminderStatus, required=False)
    customer_name = serializers.SerializerMethodField()
    customer_phone = serializers.SerializerMethodField()

    class Meta:
        model = SubjectReminder
        fields = [
            "id", "subject_id", "kind", "title", "due_date", "status", "done_at",
            "remark", "customer_name", "customer_phone",
        ]

    def get_customer_name(self, obj):
        return f"{obj.subject.customer.first_name} {obj.subject.customer.last_name}".strip()

    def get_customer_phone(self, obj):
        return f"{obj.subject.customer.phone_code}{obj.subject.customer.phone_number}"
