from django.db import models

from apps.core.models import SoftDeleteOutletScopedModel, SoftDeleteTenantModel

RECORD_RETENTION_MONTHS = 60  # PRD 15.6 — hardcoded, not a per-business column


class RecordCategory(models.IntegerChoices):
    GENERAL = 1, "general"
    BEFORE = 2, "before"
    AFTER = 3, "after"
    ISSUE = 4, "issue"
    DIAGNOSIS = 5, "diagnosis"


class ServiceRecord(SoftDeleteOutletScopedModel):
    """Generic across business types — diagnosis for a vet, before/after
    photos for a workshop, etc (PRD 5.8).
    """

    appointment = models.ForeignKey("appointment.Appointment", on_delete=models.CASCADE, related_name="records")
    appointment_item = models.ForeignKey(
        "appointment.AppointmentItem", null=True, blank=True, on_delete=models.SET_NULL
    )
    author_team_member = models.ForeignKey("team.TeamMember", on_delete=models.PROTECT)
    subject = models.ForeignKey(
        "customer.CustomerSubject", null=True, blank=True, on_delete=models.SET_NULL
    )
    category = models.SmallIntegerField(choices=RecordCategory.choices, default=RecordCategory.GENERAL)
    title = models.CharField(max_length=200, blank=True, default="")
    body = models.TextField(blank=True, default="")
    attributes = models.JSONField(default=dict, blank=True)
    is_shared_with_customer = models.BooleanField(default=False)

    class Meta:
        db_table = "service_record"
        indexes = [models.Index(fields=["business", "appointment"])]


class AttachmentKind(models.IntegerChoices):
    IMAGE = 1, "image"
    DOCUMENT = 2, "document"


class AttachmentStatus(models.IntegerChoices):
    PENDING = 1, "pending"  # metadata created, file not uploaded yet
    UPLOADED = 2, "uploaded"


class ServiceRecordAttachment(SoftDeleteTenantModel):
    """Private object storage; only ever accessed via a short-lived signed
    URL (PRD 5.8/9). `is_shared_with_customer` on the parent record decides
    whether this may be shown to the customer — not stored per-attachment.
    """

    service_record = models.ForeignKey(
        ServiceRecord, on_delete=models.CASCADE, related_name="attachments"
    )
    uploaded_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    kind = models.SmallIntegerField(choices=AttachmentKind.choices)
    tag = models.CharField(max_length=50, blank=True, default="")
    caption = models.CharField(max_length=255, blank=True, default="")
    storage_key = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100, blank=True, default="")
    size_bytes = models.BigIntegerField(null=True, blank=True)
    taken_at = models.DateTimeField(null=True, blank=True)
    status = models.SmallIntegerField(choices=AttachmentStatus.choices, default=AttachmentStatus.PENDING)

    class Meta:
        db_table = "service_record_attachment"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(size_bytes__isnull=True) | models.Q(size_bytes__gt=0),
                name="ck_attachment_size_positive",
            ),
        ]
