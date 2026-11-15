from django.db import models

from . import tenant


class TenantQuerySet(models.QuerySet):
    def outlet_scoped(self):
        """Apply the token's outlet restriction, if any (PRD section 11 step 5).

        Only call this from querysets of OutletScopedModel subclasses.
        """
        scope = tenant.require_scope()
        if scope.outlet_restricted:
            return self.filter(outlet_id__in=scope.outlet_ids)
        return self

    def not_deleted(self):
        return self.filter(deleted_at__isnull=True)


class TenantManager(models.Manager.from_queryset(TenantQuerySet)):
    """Default manager for every TenantModel.

    Always filters by the current request's business_id — the application-
    level counterpart to the database's RLS policy. Raw SQL written for
    balance locks, numbering, allocation, etc. must still filter by
    business_id explicitly; this manager does not help there.
    """

    def get_queryset(self):
        qs = super().get_queryset()
        scope = tenant.current_scope()
        if scope is not None:
            qs = qs.filter(business_id=scope.business_id)
        return qs


class SoftDeleteTenantManager(TenantManager):
    """For master-data tables: hides soft-deleted rows by default."""

    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)

    def including_deleted(self):
        return super().get_queryset()
