from django.db import models

from apps.core.uuid7 import uuid7


class CheckoutFlow(models.IntegerChoices):
    """PRD section 8: who holds the draft."""

    CASHIER = 1, "cashier"
    PROVIDER_DRAFT = 2, "provider_draft"


class CommissionBase(models.IntegerChoices):
    """Commission base when consuming a deferred package (added in Go
    migration 00027; README "GET/PATCH /v1/business").
    """

    LIST_PRICE = 1, "list_price"
    ALLOCATED_VALUE = 2, "allocated_value"


class Business(models.Model):
    """Tenant root. Deliberately NOT under RLS (looked up before a tenant
    is known) — mirrors asgipos-go's migration 00002 comment.
    """

    id = models.BigAutoField(primary_key=True)
    category = models.ForeignKey("core.BusinessCategory", on_delete=models.PROTECT)
    country = models.ForeignKey("core.Country", on_delete=models.PROTECT)
    uuid = models.UUIDField(default=uuid7, unique=True, editable=False)
    slug = models.SlugField(max_length=100, unique=True)
    name = models.CharField(max_length=200)
    display_name = models.CharField(max_length=200, blank=True, default="")
    description = models.TextField(blank=True, default="")
    email = models.EmailField(blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    address_line_1 = models.CharField(max_length=255, blank=True, default="")
    address_line_2 = models.CharField(max_length=255, blank=True, default="")
    address_line_3 = models.CharField(max_length=255, blank=True, default="")
    checkout_flow = models.SmallIntegerField(
        choices=CheckoutFlow.choices, default=CheckoutFlow.CASHIER
    )
    commission_base = models.SmallIntegerField(
        choices=CommissionBase.choices, default=CommissionBase.LIST_PRICE
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "business"

    def __str__(self):
        return self.name

    def active_entitlement(self):
        from apps.member.models import BusinessEntitlement

        return (
            BusinessEntitlement.all_objects.filter(business=self)
            .order_by("-starts_at")
            .first()
        )
