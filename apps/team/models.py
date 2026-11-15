from django.db import models

from apps.core.models import SoftDeleteTenantModel, TenantModel


class TeamMember(SoftDeleteTenantModel):
    """The person who performs a service — distinct from `business_user`
    (login account); PRD section 5.6. `business_user` is optional so a
    doctor can exist without a login (pilot clinic — PRD 15.10).
    """

    business_user = models.ForeignKey(
        "member.BusinessUser", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="team_member",
    )
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150, blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    is_bookable = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "team_member"
        constraints = [
            models.UniqueConstraint(
                fields=["business_user"],
                condition=models.Q(business_user__isnull=False, deleted_at__isnull=True),
                name="uq_team_member_business_user",
            ),
        ]

    def __str__(self):
        return f"{self.first_name} {self.last_name}".strip()


class TeamMemberOutlet(TenantModel):
    team_member = models.ForeignKey(TeamMember, on_delete=models.CASCADE, related_name="outlets")
    outlet = models.ForeignKey("outlet.Outlet", on_delete=models.CASCADE)

    class Meta:
        db_table = "team_member_outlet"
        constraints = [
            models.UniqueConstraint(fields=["team_member", "outlet"], name="uq_team_member_outlet"),
        ]


class TimeOffKind(models.IntegerChoices):
    LEAVE = 1, "leave"
    SICK = 2, "sick"
    HOLIDAY = 3, "holiday"
    OTHER = 4, "other"


class TeamMemberTimeOff(SoftDeleteTenantModel):
    """PRD 15.1 — so a team member's name doesn't show up when assigning an
    appointment during their time off. `outlet=None` means every outlet.
    """

    team_member = models.ForeignKey(TeamMember, on_delete=models.CASCADE, related_name="time_off")
    outlet = models.ForeignKey("outlet.Outlet", null=True, blank=True, on_delete=models.CASCADE)
    kind = models.SmallIntegerField(choices=TimeOffKind.choices)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    remark = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        "member.BusinessUser", null=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        db_table = "team_member_time_off"
        constraints = [
            models.CheckConstraint(condition=models.Q(end_at__gt=models.F("start_at")), name="ck_time_off_end_after_start"),
        ]
        indexes = [models.Index(fields=["business", "team_member", "start_at", "end_at"])]


class CommissionRate(SoftDeleteTenantModel):
    """Exactly one of catalog_item / line_type must be set (PRD 5.6):
    an item-specific override, or a default per row-type, else 0.
    """

    team_member = models.ForeignKey(TeamMember, on_delete=models.CASCADE, related_name="commission_rates")
    catalog_item = models.ForeignKey(
        "catalog.CatalogItem", null=True, blank=True, on_delete=models.CASCADE
    )
    line_type = models.SmallIntegerField(null=True, blank=True)  # catalog.LineType
    rate_percent = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        db_table = "commission_rate"
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(catalog_item__isnull=False, line_type__isnull=True)
                    | models.Q(catalog_item__isnull=True, line_type__isnull=False)
                ),
                name="ck_commission_rate_exactly_one_target",
            ),
            models.CheckConstraint(
                condition=models.Q(rate_percent__gte=0) & models.Q(rate_percent__lte=100),
                name="ck_commission_rate_percent_0_100",
            ),
            models.UniqueConstraint(
                fields=["team_member", "catalog_item"],
                condition=models.Q(catalog_item__isnull=False, deleted_at__isnull=True),
                name="uq_commission_rate_item",
            ),
            models.UniqueConstraint(
                fields=["team_member", "line_type"],
                condition=models.Q(line_type__isnull=False, deleted_at__isnull=True),
                name="uq_commission_rate_line_type",
            ),
        ]
