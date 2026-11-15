from rest_framework import serializers

from apps.catalog.models import CatalogItem, LineType
from apps.core.enumfields import EnumField
from apps.core.serializers import PublicUUIDRelatedField, UUIDModelSerializer
from apps.outlet.models import Outlet

from .models import CommissionRate, TeamMember, TeamMemberTimeOff, TimeOffKind


class TeamMemberSerializer(UUIDModelSerializer):
    outlet_ids = PublicUUIDRelatedField(
        many=True, required=False, write_only=True, slug_field="uuid", queryset=Outlet.objects.all(),
    )
    outlets = serializers.SerializerMethodField()

    class Meta:
        model = TeamMember
        fields = [
            "id", "first_name", "last_name", "phone", "email",
            "is_bookable", "is_active", "outlet_ids", "outlets",
        ]

    def get_outlets(self, obj):
        return [str(u) for u in obj.outlets.values_list("outlet__uuid", flat=True)]

    def create(self, validated_data):
        outlets = validated_data.pop("outlet_ids", None)
        instance = super().create(validated_data)
        self._sync_outlets(instance, outlets)
        return instance

    def update(self, instance, validated_data):
        outlets = validated_data.pop("outlet_ids", None)
        instance = super().update(instance, validated_data)
        self._sync_outlets(instance, outlets)
        return instance

    @staticmethod
    def _sync_outlets(instance, outlets):
        if outlets is None:
            return
        from .models import TeamMemberOutlet

        TeamMemberOutlet.objects.filter(team_member=instance).delete()
        TeamMemberOutlet.objects.bulk_create([
            TeamMemberOutlet(business=instance.business, team_member=instance, outlet=o) for o in outlets
        ])


class TimeOffSerializer(UUIDModelSerializer):
    kind = EnumField(TimeOffKind)
    team_member_ids = serializers.ListField(
        child=serializers.UUIDField(), write_only=True, required=True
    )
    outlet_id = PublicUUIDRelatedField(
        source="outlet", slug_field="uuid", queryset=Outlet.objects.all(), required=False, allow_null=True,
    )

    class Meta:
        model = TeamMemberTimeOff
        fields = ["id", "team_member_ids", "outlet_id", "kind", "start_at", "end_at", "remark"]


class CommissionRateSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="uuid", read_only=True)
    catalog_item_id = PublicUUIDRelatedField(
        source="catalog_item", slug_field="uuid", queryset=CatalogItem.objects.all(),
        required=False, allow_null=True,
    )
    line_type = EnumField(LineType, required=False, allow_null=True)

    class Meta:
        model = CommissionRate
        fields = ["id", "catalog_item_id", "line_type", "rate_percent"]

    def validate(self, attrs):
        catalog_item = attrs.get("catalog_item", getattr(self.instance, "catalog_item", None))
        line_type = attrs.get("line_type", getattr(self.instance, "line_type", None))
        if bool(catalog_item) == bool(line_type is not None):
            raise serializers.ValidationError("set exactly one of catalog_item_id or line_type")
        return attrs
