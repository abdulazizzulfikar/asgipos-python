from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.contrib.postgres.fields.ranges import RangeBoundary
from django.db import models
from django.db.models import F, Func, Q

from apps.core.models import OutletScopedModel


class TsTzRange(Func):
    """SQL `tstzrange(start_at, end_at)` — used only inside the no-overlap
    ExclusionConstraint below, matching the Go schema's gist exclusion
    exactly (PRD section 5.5).
    """

    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


class AppointmentStatus(models.IntegerChoices):
    BOOKED = 1, "booked"
    CONFIRMED = 2, "confirmed"
    IN_PROGRESS = 3, "in_progress"
    COMPLETED = 4, "completed"
    CANCELLED = 5, "cancelled"
    NO_SHOW = 6, "no_show"


class AppointmentSource(models.IntegerChoices):
    TEAM_MEMBER = 1, "team_member"
    ONLINE = 2, "online"
    WALK_IN = 3, "walk_in"


class Appointment(OutletScopedModel):
    customer = models.ForeignKey("customer.Customer", null=True, blank=True, on_delete=models.PROTECT)
    status = models.SmallIntegerField(choices=AppointmentStatus.choices, default=AppointmentStatus.BOOKED)
    source = models.SmallIntegerField(choices=AppointmentSource.choices)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    remark = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.TextField(blank=True, default="")
    version = models.IntegerField(default=1)

    class Meta:
        db_table = "appointment"
        constraints = [
            models.CheckConstraint(condition=Q(end_at__gte=F("start_at")), name="ck_appointment_end_after_start"),
        ]
        indexes = [models.Index(fields=["business", "outlet", "start_at"])]


class AppointmentItem(OutletScopedModel):
    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name="items")
    catalog_item = models.ForeignKey("catalog.CatalogItem", on_delete=models.PROTECT)
    subject = models.ForeignKey(
        "customer.CustomerSubject", null=True, blank=True, on_delete=models.PROTECT
    )
    remark = models.TextField(blank=True, default="")
    price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    is_blocking = models.BooleanField(default=True)

    class Meta:
        db_table = "appointment_item"
        constraints = [
            models.CheckConstraint(condition=Q(end_at__gte=F("start_at")), name="ck_appointment_item_end_after_start"),
        ]


class TeamRole(models.IntegerChoices):
    MAIN = 1, "main"
    ASSISTANT = 2, "assistant"


class AppointmentItemTeamMember(OutletScopedModel):
    """Start/end are copied from the parent item so the EXCLUDE constraint
    can work without a join (PRD 5.5: "Waktu disalin ke tabel ini agar
    constraint bisa bekerja").
    """

    appointment_item = models.ForeignKey(
        AppointmentItem, on_delete=models.CASCADE, related_name="team_members"
    )
    team_member = models.ForeignKey("team.TeamMember", on_delete=models.CASCADE)
    role = models.SmallIntegerField(choices=TeamRole.choices, default=TeamRole.MAIN)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    is_blocking = models.BooleanField(default=True)

    class Meta:
        db_table = "appointment_item_team_member"
        constraints = [
            models.CheckConstraint(condition=Q(end_at__gt=F("start_at")), name="ck_aitm_end_after_start"),
            models.UniqueConstraint(
                fields=["appointment_item", "team_member"], name="uq_aitm_item_team_member"
            ),
            ExclusionConstraint(
                name="excl_aitm_no_overlap",
                expressions=[
                    ("team_member", RangeOperators.EQUAL),
                    (TsTzRange("start_at", "end_at", RangeBoundary()), RangeOperators.OVERLAPS),
                ],
                condition=Q(is_blocking=True),
            ),
        ]
