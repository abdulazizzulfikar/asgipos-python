from rest_framework import serializers

from apps.core.enumfields import EnumField
from apps.core.serializers import PublicUUIDRelatedField
from apps.outlet.models import Outlet

from .models import BusinessUser, Role


class BusinessUserSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="uuid", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    role = EnumField(Role)
    status = EnumField(BusinessUser.Status, required=False)
    outlet_ids = PublicUUIDRelatedField(
        many=True, required=False, write_only=True, slug_field="uuid", queryset=Outlet.objects.all(),
    )
    outlets = serializers.SerializerMethodField()

    class Meta:
        model = BusinessUser
        fields = ["id", "email", "first_name", "last_name", "role", "status", "outlet_ids", "outlets"]

    def get_outlets(self, obj):
        return [str(o) for o in obj.outlet_restrictions.values_list("outlet__uuid", flat=True)]


class InviteMemberSerializer(serializers.Serializer):
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    role = EnumField(Role)


class SetPermissionsSerializer(serializers.Serializer):
    codes = serializers.ListField(child=serializers.CharField())
