from rest_framework import serializers

from apps.core.serializers import PublicUUIDRelatedField, UUIDModelSerializer
from apps.team.models import TeamMember

from .models import TeamMemberAttendance


class AttendanceSerializer(UUIDModelSerializer):
    team_member_id = PublicUUIDRelatedField(
        source="team_member", slug_field="uuid", queryset=TeamMember.objects.all()
    )

    class Meta:
        model = TeamMemberAttendance
        fields = [
            "id", "team_member_id", "work_date", "sequence", "clock_in_at", "clock_out_at",
            "adjusted_reason", "remark", "is_auto_closed",
        ]
        read_only_fields = ["work_date", "sequence", "is_auto_closed"]


class ClockInSerializer(serializers.Serializer):
    team_member_id = serializers.UUIDField()
    outlet_id = serializers.UUIDField()
    at = serializers.DateTimeField(required=False)


class ClockOutSerializer(serializers.Serializer):
    team_member_id = serializers.UUIDField()
    at = serializers.DateTimeField(required=False)


class AdjustAttendanceSerializer(serializers.Serializer):
    clock_in_at = serializers.DateTimeField(required=False)
    clock_out_at = serializers.DateTimeField(required=False)
    adjusted_reason = serializers.CharField()
