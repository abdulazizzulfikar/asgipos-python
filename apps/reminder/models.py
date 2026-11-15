from django.db import models

from apps.core.models import SoftDeleteTenantModel


class ReminderKind(models.IntegerChoices):
    VACCINE_BOOSTER = 1, "vaccine_booster"
    FOLLOW_UP = 2, "follow_up"
    OTHER = 3, "other"


class ReminderStatus(models.IntegerChoices):
    PENDING = 1, "pending"
    DONE = 2, "done"
    CANCELLED = 3, "cancelled"


class SubjectReminder(SoftDeleteTenantModel):
    """Fields only — no sending in MVP (PRD 15.2). Staff see a "due
    reminders" list and mark it done manually; once notifications exist
    they read this same table unchanged.
    """

    subject = models.ForeignKey(
        "customer.CustomerSubject", on_delete=models.CASCADE, related_name="reminders"
    )
    outlet = models.ForeignKey("outlet.Outlet", null=True, blank=True, on_delete=models.SET_NULL)
    kind = models.SmallIntegerField(choices=ReminderKind.choices)
    title = models.CharField(max_length=200)
    due_date = models.DateField()
    status = models.SmallIntegerField(choices=ReminderStatus.choices, default=ReminderStatus.PENDING)
    done_at = models.DateTimeField(null=True, blank=True)
    source_service_record = models.ForeignKey(
        "records.ServiceRecord", null=True, blank=True, on_delete=models.SET_NULL
    )
    source_checkout_item = models.ForeignKey(
        "checkout.CheckoutItem", null=True, blank=True, on_delete=models.SET_NULL
    )
    remark = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        db_table = "subject_reminder"
        indexes = [models.Index(fields=["business", "due_date"])]
