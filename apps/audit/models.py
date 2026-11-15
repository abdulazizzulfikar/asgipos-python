from django.db import models

from apps.core.managers import TenantManager


class ActorType(models.IntegerChoices):
    USER = 1, "user"
    SYSTEM = 2, "system"
    CUSTOMER = 3, "customer"


class ActivityLog(models.Model):
    """No FKs by design (PRD 5.9) — entity_id/actor_id are plain ids so a
    deleted row never blocks logging. Deviation from asgipos-go: not
    partitioned by month here (see ARCHITECTURE.md); retention (12 months,
    PRD 5.9) would need a periodic delete-by-date job instead of DROP
    PARTITION.
    """

    id = models.BigAutoField(primary_key=True)
    business = models.ForeignKey("business.Business", on_delete=models.CASCADE)
    outlet = models.ForeignKey("outlet.Outlet", null=True, blank=True, on_delete=models.SET_NULL)
    actor_type = models.SmallIntegerField(choices=ActorType.choices)
    actor_id = models.BigIntegerField(null=True, blank=True)
    action = models.CharField(max_length=100)  # e.g. "checkout.void"
    entity_type = models.CharField(max_length=100)
    entity_id = models.BigIntegerField(null=True, blank=True)
    entity_label = models.CharField(max_length=255, blank=True, default="")
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    request_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()

    class Meta:
        db_table = "activity_log"
        indexes = [
            models.Index(fields=["business", "entity_type", "entity_id", "created_at"]),
            models.Index(fields=["request_id"]),
        ]
