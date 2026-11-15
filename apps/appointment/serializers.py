from rest_framework import serializers

from apps.catalog.models import CatalogItem
from apps.core.enumfields import EnumField
from apps.core.serializers import PublicUUIDRelatedField, UUIDModelSerializer
from apps.customer.models import Customer, CustomerSubject
from apps.outlet.models import Outlet
from apps.team.models import TeamMember

from .models import (
    Appointment,
    AppointmentItem,
    AppointmentItemTeamMember,
    AppointmentSource,
    AppointmentStatus,
    TeamRole,
)


class AppointmentItemTeamMemberSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="uuid", read_only=True)
    team_member_id = PublicUUIDRelatedField(
        source="team_member", slug_field="uuid", queryset=TeamMember.objects.all()
    )
    role = EnumField(TeamRole, required=False)

    class Meta:
        model = AppointmentItemTeamMember
        fields = ["id", "team_member_id", "role", "is_blocking"]


class AppointmentItemSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="uuid", read_only=True)
    catalog_item_id = PublicUUIDRelatedField(
        source="catalog_item", slug_field="uuid", queryset=CatalogItem.objects.all()
    )
    subject_id = PublicUUIDRelatedField(
        source="subject", slug_field="uuid", queryset=CustomerSubject.objects.all(),
        required=False, allow_null=True,
    )
    team_members = AppointmentItemTeamMemberSerializer(many=True, required=False)

    class Meta:
        model = AppointmentItem
        fields = [
            "id", "catalog_item_id", "subject_id", "remark", "price",
            "start_at", "end_at", "is_blocking", "team_members",
        ]


class AppointmentSerializer(UUIDModelSerializer):
    outlet_id = PublicUUIDRelatedField(source="outlet", slug_field="uuid", queryset=Outlet.objects.all())
    customer_id = PublicUUIDRelatedField(
        source="customer", slug_field="uuid", queryset=Customer.objects.all(),
        required=False, allow_null=True,
    )
    status = EnumField(AppointmentStatus, required=False)
    source = EnumField(AppointmentSource)
    items = AppointmentItemSerializer(many=True, required=False)

    class Meta:
        model = Appointment
        fields = [
            "id", "outlet_id", "customer_id", "status", "source", "start_at", "end_at",
            "remark", "cancelled_at", "cancel_reason", "version", "items",
        ]
        read_only_fields = ["version", "cancelled_at", "cancel_reason"]
