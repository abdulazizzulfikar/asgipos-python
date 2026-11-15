from django.db import models

from apps.core.models import SoftDeleteTenantModel


class Outlet(SoftDeleteTenantModel):
    name = models.CharField(max_length=200)
    address_line_1 = models.CharField(max_length=255, blank=True, default="")
    address_line_2 = models.CharField(max_length=255, blank=True, default="")
    address_line_3 = models.CharField(max_length=255, blank=True, default="")
    timezone = models.CharField(max_length=64, default="UTC")

    class Meta:
        db_table = "outlet"

    def __str__(self):
        return self.name
