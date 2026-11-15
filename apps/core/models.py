from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models

from .managers import SoftDeleteTenantManager, TenantManager
from .uuid7 import uuid7


class PlatformRole(models.IntegerChoices):
    """Mirrors access.PlatformRole in asgipos-go (nullable: no "0/none" value)."""

    PLATFORM_ADMIN = 1, "platform_admin"


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("User must have an email")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("platform_role", PlatformRole.PLATFORM_ADMIN)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """`user` table — platform-wide identity. No business_id, no RLS.

    Membership in a business (role, status, permissions) lives in
    apps.member.BusinessUser, not here — one user can belong to many
    businesses (PRD section 2).
    """

    id = models.BigAutoField(primary_key=True)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150, blank=True, default="")
    email = models.EmailField(unique=True)
    platform_role = models.SmallIntegerField(
        choices=PlatformRole.choices, null=True, blank=True
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name"]

    objects = UserManager()

    class Meta:
        db_table = "user"

    def __str__(self):
        return self.email


class RefreshToken(models.Model):
    """Refresh token family with reuse detection (PRD section 4/9).

    Only the hash is stored. Reusing an already-rotated token revokes the
    whole `family_id`. No business_id: a refresh token is per-user, the
    business is chosen again at switch-business / login time.
    """

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="refresh_tokens")
    business_user = models.ForeignKey(
        "member.BusinessUser", null=True, blank=True, on_delete=models.CASCADE
    )
    token_hash = models.CharField(max_length=128, unique=True)
    family_id = models.UUIDField()
    replaced_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="replaces"
    )
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True, default="")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "refresh_token"
        indexes = [models.Index(fields=["family_id"])]


# --- Global, non-tenant reference data (PRD section 6: "Bisnis dan langganan") ---


class Country(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=100)
    currency = models.CharField(max_length=3)
    code2 = models.CharField(max_length=2, unique=True)
    code3 = models.CharField(max_length=3, unique=True)
    phone_code = models.CharField(max_length=5)
    timezone = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "country"
        verbose_name_plural = "countries"

    def __str__(self):
        return self.name


class BusinessCategory(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        db_table = "business_category"
        verbose_name_plural = "business categories"

    def __str__(self):
        return self.name


class PaymentMethodKind(models.IntegerChoices):
    CASH = 1, "cash"
    MANUAL = 2, "manual"
    GATEWAY = 3, "gateway"
    STORED_VALUE = 4, "stored_value"
    OTHER = 5, "other"


class PaymentMethod(models.Model):
    """Global catalog; businesses opt in via business.BusinessPaymentMethod."""

    id = models.BigAutoField(primary_key=True)
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    kind = models.SmallIntegerField(choices=PaymentMethodKind.choices)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payment_method"

    def __str__(self):
        return self.code


class IdempotencyRecord(models.Model):
    """Pre-tenant idempotency (register/login/refresh/logout) — PRD 15.5.

    Tenant-scoped write endpoints use apps.core.models.BusinessIdempotencyRecord
    instead (defined alongside the tenant base so it can carry business_id).
    """

    id = models.BigAutoField(primary_key=True)
    scope_hash = models.CharField(max_length=128, unique=True)
    request_hash = models.CharField(max_length=128)
    status_code = models.IntegerField()
    response_body = models.TextField()  # encrypted ciphertext; may hold tokens
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        db_table = "public_idempotency_record"
        indexes = [models.Index(fields=["expires_at"])]


class BusinessIdempotencyRecord(models.Model):
    """Tenant-scoped write-endpoint idempotency (PRD 15.5) — additional to
    the ledger-level `idempotency_key` on wallet entries etc. `Idempotency-
    Key` + identical body replays the stored response; same key with a
    different body is a 422 (apps.core.middleware.IdempotencyMiddleware).
    """

    id = models.BigAutoField(primary_key=True)
    business = models.ForeignKey("business.Business", on_delete=models.CASCADE)
    key = models.CharField(max_length=200)
    request_hash = models.CharField(max_length=128)
    status_code = models.IntegerField(
        null=True, blank=True,
        help_text="NULL means the original request is still being processed",
    )
    response_body = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        db_table = "idempotency_record"
        constraints = [
            models.UniqueConstraint(fields=["business", "key"], name="uq_idempotency_business_key"),
        ]
        indexes = [models.Index(fields=["expires_at"])]


class TenantModel(models.Model):
    """Abstract base for every business-scoped table.

    Mirrors asgipos-go's convention: BIGINT id (internal only, never leaves
    the API — see apps.core.serializers.UUIDModelSerializer), a business_id
    FK, and a client-facing `uuid`. Row-Level Security policies (set up in
    each app's migration via RunSQL, matching tenant_setup() in the Go
    migrations) are the last line of defense; TenantManager is the
    application-level filter that normally does the work.
    """

    id = models.BigAutoField(primary_key=True)
    business = models.ForeignKey("business.Business", on_delete=models.CASCADE)
    uuid = models.UUIDField(default=uuid7, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()

    class Meta:
        abstract = True


class OutletScopedModel(TenantModel):
    """Adds outlet_id for entities that occur at a specific outlet.

    Only checkout, payment, appointment, stock and service_record use this
    in asgipos-go (PRD section 11, step 5) — customer/catalog/team_member are
    business-wide.
    """

    outlet = models.ForeignKey("outlet.Outlet", on_delete=models.CASCADE)

    class Meta:
        abstract = True


class SoftDeleteModel(models.Model):
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True


class SoftDeleteOutletScopedModel(OutletScopedModel, SoftDeleteModel):
    """Master data that also occurs at an outlet (e.g. service_record)."""

    objects = SoftDeleteTenantManager()
    all_objects = TenantManager()

    class Meta:
        abstract = True


class SoftDeleteTenantModel(TenantModel, SoftDeleteModel):
    """Master-data base: customer, catalog_item, team_member, outlet, ...

    `objects` hides deleted_at rows (mirrors every Go Query filtering
    `deleted_at IS NULL`); `all_objects` is the escape hatch for admin/audit.
    """

    objects = SoftDeleteTenantManager()
    all_objects = TenantManager()

    class Meta:
        abstract = True
