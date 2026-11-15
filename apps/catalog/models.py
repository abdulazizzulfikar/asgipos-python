from django.db import models

from apps.core.models import SoftDeleteTenantModel, TenantModel


class ItemType(models.IntegerChoices):
    SERVICE = 1, "service"
    PRODUCT = 2, "product"
    PACKAGE = 3, "package"


class RedemptionMode(models.IntegerChoices):
    IMMEDIATE = 1, "immediate"
    DEFERRED = 2, "deferred"


class LineType(models.IntegerChoices):
    """checkout_item.line_type — also used by commission_rate as the
    "default per row-type" target (PRD 5.6).
    """

    SERVICE = 1, "service"
    PRODUCT = 2, "product"
    PACKAGE = 3, "package"
    TOPUP = 4, "topup"


class CatalogItem(SoftDeleteTenantModel):
    """One table for service/product/package (PRD 5.4) — type-specific
    columns stay null for the types that don't use them.
    """

    type = models.SmallIntegerField(choices=ItemType.choices)
    name = models.CharField(max_length=200)
    price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_active = models.BooleanField(default=True)
    sku = models.CharField(max_length=100, null=True, blank=True)
    track_stock = models.BooleanField(default=False)
    unit = models.CharField(max_length=30, blank=True, default="")
    min_stock = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    duration_minutes = models.IntegerField(null=True, blank=True)
    redemption_mode = models.SmallIntegerField(
        choices=RedemptionMode.choices, null=True, blank=True
    )

    class Meta:
        db_table = "catalog_item"
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gte=0), name="ck_catalog_item_price_nonneg"),
            models.UniqueConstraint(
                fields=["business", "sku"],
                condition=models.Q(sku__isnull=False, deleted_at__isnull=True),
                name="uq_catalog_item_business_sku",
            ),
        ]

    def __str__(self):
        return self.name


class PackageComponent(TenantModel):
    """A package's components (PRD 5.4). `package` must be an active
    `catalog_item` of type=package; `component_item` of type service/product
    — both enforced at the application layer here (Postgres's composite
    type-guard FK from the Go schema has no direct Django equivalent).
    """

    package = models.ForeignKey(CatalogItem, on_delete=models.CASCADE, related_name="components")
    component_item = models.ForeignKey(CatalogItem, on_delete=models.CASCADE, related_name="+")
    type = models.SmallIntegerField(choices=[(ItemType.SERVICE, "service"), (ItemType.PRODUCT, "product")])
    quantity = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        db_table = "package_component"
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="ck_package_component_qty_pos"),
            models.UniqueConstraint(fields=["package", "component_item"], name="uq_package_component"),
        ]
