from django.db import models

from apps.core.models import SoftDeleteTenantModel


class Gender(models.IntegerChoices):
    MALE = 1, "male"
    FEMALE = 2, "female"
    NOT_SPECIFIED = 3, "not-specified"


class Customer(SoftDeleteTenantModel):
    outlet = models.ForeignKey("outlet.Outlet", on_delete=models.PROTECT)
    email = models.EmailField(null=True, blank=True)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150, blank=True, default="")
    # Encrypted at the application layer (AES-256-GCM) when DATA_ENCRYPTION_KEY
    # is set; never returned by the API, never written to activity_log —
    # see apps.core.crypt and README "Field encryption (nric)".
    nric_encrypted = models.CharField(max_length=255, null=True, blank=True)
    phone_code = models.CharField(max_length=5, blank=True, default="")
    phone_number = models.CharField(max_length=20, blank=True, default="")
    gender = models.SmallIntegerField(choices=Gender.choices, null=True, blank=True)
    address_line_1 = models.CharField(max_length=255, blank=True, default="")
    address_line_2 = models.CharField(max_length=255, blank=True, default="")
    address_line_3 = models.CharField(max_length=255, blank=True, default="")
    external_ref = models.CharField(max_length=100, null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "customer"
        constraints = [
            models.UniqueConstraint(
                fields=["business", "external_ref"],
                condition=models.Q(external_ref__isnull=False, deleted_at__isnull=True),
                name="uq_customer_business_external_ref",
            ),
        ]
        indexes = [models.Index(fields=["business", "phone_number"])]

    def __str__(self):
        return f"{self.first_name} {self.last_name}".strip()


class SubjectType(models.IntegerChoices):
    PERSON = 1, "person"
    PET = 2, "pet"
    VEHICLE = 3, "vehicle"
    ELECTRONIC = 4, "electronic"


class CustomerSubject(SoftDeleteTenantModel):
    """Pet, vehicle, or the customer themself (PRD 2 "Subject pelanggan").

    `attributes` holds type-specific data (see apps.customer.attributes for
    the PetAttributes/VehicleAttributes shape asgipos-go decodes with
    DisallowUnknownFields).
    """

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="subjects")
    type = models.SmallIntegerField(choices=SubjectType.choices)
    subtype = models.CharField(max_length=50, blank=True, default="")
    name = models.CharField(max_length=150, blank=True, default="")
    identifier = models.CharField(max_length=100, blank=True, default="")
    attributes = models.JSONField(default=dict, blank=True)
    external_ref = models.CharField(max_length=100, null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "customer_subject"
        constraints = [
            models.UniqueConstraint(
                fields=["business", "external_ref"],
                condition=models.Q(external_ref__isnull=False, deleted_at__isnull=True),
                name="uq_subject_business_external_ref",
            ),
        ]
        indexes = [models.Index(fields=["business", "customer"])]

    def __str__(self):
        return self.name or self.identifier
