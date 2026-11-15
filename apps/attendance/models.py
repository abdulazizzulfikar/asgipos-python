from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.contrib.postgres.fields.ranges import RangeBoundary
from django.db import models

from apps.appointment.models import TsTzRange
from apps.core.models import SoftDeleteTenantModel

MAX_SESSIONS_PER_DAY = 3
AUTO_CLOSE_AFTER_HOURS = 16
MAX_EVENT_AGE_HOURS = 12  # offline backdating limit (PRD 15.5/15.10)


class TeamMemberAttendance(SoftDeleteTenantModel):
    """One to three clock-in/out sessions per day, no fixed pattern (PRD
    15.10). `outlet` is where the member clocked in.
    """

    outlet = models.ForeignKey("outlet.Outlet", on_delete=models.PROTECT)
    team_member = models.ForeignKey(
        "team.TeamMember", on_delete=models.CASCADE, related_name="attendance"
    )
    work_date = models.DateField()
    sequence = models.SmallIntegerField()
    clock_in_at = models.DateTimeField()
    clock_out_at = models.DateTimeField(null=True, blank=True)
    clock_in_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    clock_out_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="clockout_sessions"
    )
    adjusted_reason = models.TextField(blank=True, default="")
    remark = models.TextField(blank=True, default="")
    is_auto_closed = models.BooleanField(default=False)

    class Meta:
        db_table = "team_member_attendance"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(sequence__gte=1) & models.Q(sequence__lte=MAX_SESSIONS_PER_DAY),
                name="ck_attendance_sequence_1_3",
            ),
            models.CheckConstraint(
                condition=models.Q(clock_out_at__isnull=True) | models.Q(clock_out_at__gt=models.F("clock_in_at")),
                name="ck_attendance_out_after_in",
            ),
            models.UniqueConstraint(
                fields=["business", "team_member", "work_date", "sequence"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_attendance_sequence",
            ),
            models.UniqueConstraint(
                fields=["business", "team_member"],
                condition=models.Q(clock_out_at__isnull=True, deleted_at__isnull=True),
                name="uq_attendance_one_open_session",
            ),
            ExclusionConstraint(
                name="excl_attendance_no_overlap",
                expressions=[
                    ("team_member", RangeOperators.EQUAL),
                    (
                        TsTzRange("clock_in_at", "clock_out_at", RangeBoundary()),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=models.Q(deleted_at__isnull=True),
            ),
        ]
