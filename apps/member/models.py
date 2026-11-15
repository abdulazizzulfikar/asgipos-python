from django.db import models

from apps.core import access
from apps.core.managers import TenantManager
from apps.core.models import TenantModel


class Role(models.IntegerChoices):
    OWNER = 1, "owner"
    MANAGER = 2, "manager"
    CASHIER = 3, "cashier"
    TEAM_MEMBER = 4, "team_member"


_ROLE_CODE_BY_VALUE = {
    Role.OWNER: access.ROLE_OWNER,
    Role.MANAGER: access.ROLE_MANAGER,
    Role.CASHIER: access.ROLE_CASHIER,
    Role.TEAM_MEMBER: access.ROLE_TEAM_MEMBER,
}


class BusinessUser(TenantModel):
    """Membership of a user in a business (PRD: "business_user"). The
    special "tenant OR self" RLS policy in asgipos-go exists so login can
    resolve membership before a tenant is known — here that's just
    `all_objects`, an unfiltered manager used only during authentication.
    """

    class Status(models.IntegerChoices):
        ACTIVE = 1, "active"
        SUSPENDED = 2, "suspended"

    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="memberships")
    role = models.SmallIntegerField(choices=Role.choices)
    status = models.SmallIntegerField(choices=Status.choices, default=Status.ACTIVE)
    perm_version = models.IntegerField(default=1)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        db_table = "business_user"
        constraints = [
            models.UniqueConstraint(fields=["business", "user"], name="uq_business_user_business_user"),
        ]

    def __str__(self):
        return f"{self.user_id}@{self.business_id} ({self.get_role_display()})"

    def bump_perm_version(self):
        self.perm_version = models.F("perm_version") + 1
        self.save(update_fields=["perm_version"])
        self.refresh_from_db(fields=["perm_version"])

    def allowed_outlet_ids(self) -> list[int]:
        """Empty list = every outlet the role allows (no restriction row)."""
        return list(
            BusinessUserOutlet.all_objects.filter(business_user=self).values_list("outlet_id", flat=True)
        )

    def effective_permissions(self) -> frozenset[str]:
        if self.role == Role.OWNER:
            return access.ALL_PERMISSIONS

        checkout_flow = self.business.get_checkout_flow_display()
        base = access.role_permissions(_ROLE_CODE_BY_VALUE[self.role], checkout_flow=checkout_flow)

        grants = BusinessUserPermission.all_objects.filter(business_user=self).values_list("code", flat=True)
        return frozenset(base | set(grants))


class BusinessUserPermission(TenantModel):
    """Extra grants (or, by code convention, revokes — see `constraint`)
    per member, on top of the role template.
    """

    business_user = models.ForeignKey(BusinessUser, on_delete=models.CASCADE, related_name="extra_permissions")
    code = models.CharField(max_length=100)
    constraint = models.JSONField(null=True, blank=True)

    all_objects = models.Manager()

    class Meta:
        db_table = "business_user_permission"
        constraints = [
            models.UniqueConstraint(fields=["business_user", "code"], name="uq_bup_member_code"),
        ]


class BusinessUserOutlet(TenantModel):
    """No rows for a member = unrestricted (every outlet the role allows)."""

    business_user = models.ForeignKey(BusinessUser, on_delete=models.CASCADE, related_name="outlet_restrictions")
    outlet = models.ForeignKey("outlet.Outlet", on_delete=models.CASCADE)

    all_objects = models.Manager()

    class Meta:
        db_table = "business_user_outlet"
        constraints = [
            models.UniqueConstraint(fields=["business_user", "outlet"], name="uq_bu_outlet"),
        ]


class BusinessEntitlement(TenantModel):
    class Status(models.IntegerChoices):
        TRIAL = 1, "trial"
        ACTIVE = 2, "active"
        READ_ONLY = 3, "read_only"
        CANCELLED = 4, "cancelled"

    plan_code = models.CharField(max_length=50)
    status = models.SmallIntegerField(choices=Status.choices)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    limits_override = models.JSONField(null=True, blank=True)

    all_objects = models.Manager()

    class Meta:
        db_table = "business_entitlement"
        indexes = [models.Index(fields=["business", "-starts_at"])]
