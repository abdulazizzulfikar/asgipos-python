from rest_framework import serializers

from apps.core.enumfields import EnumField
from apps.core.serializers import PublicUUIDRelatedField, UUIDModelSerializer
from apps.outlet.models import Outlet

from .models import Customer, CustomerSubject, Gender, SubjectType


class CustomerSerializer(UUIDModelSerializer):
    outlet_id = PublicUUIDRelatedField(source="outlet", slug_field="uuid", queryset=Outlet.objects.all())
    gender = EnumField(Gender, required=False, allow_null=True)
    nric = serializers.CharField(write_only=True, required=False, allow_blank=True)
    nric_masked = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = [
            "id", "outlet_id", "email", "first_name", "last_name", "phone_code",
            "phone_number", "gender", "address_line_1", "address_line_2", "address_line_3",
            "external_ref", "is_active", "nric", "nric_masked",
        ]

    def get_nric_masked(self, obj):
        from apps.core.crypt import mask_nric

        return mask_nric(obj.nric_encrypted)

    def create(self, validated_data):
        return self._save_with_nric(Customer(), validated_data)

    def update(self, instance, validated_data):
        return self._save_with_nric(instance, validated_data)

    def _save_with_nric(self, instance, validated_data):
        from apps.core.crypt import encrypt_nric

        nric = validated_data.pop("nric", None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if nric is not None:
            instance.nric_encrypted = encrypt_nric(nric) if nric else None
        instance.save()
        return instance


class CustomerSubjectSerializer(UUIDModelSerializer):
    type = EnumField(SubjectType)

    class Meta:
        model = CustomerSubject
        fields = [
            "id", "type", "subtype", "name", "identifier", "attributes",
            "external_ref", "is_active",
        ]
