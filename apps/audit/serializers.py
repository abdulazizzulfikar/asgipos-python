from rest_framework import serializers

from apps.core.enumfields import EnumField

from .models import ActivityLog, ActorType


class ActivityLogSerializer(serializers.ModelSerializer):
    actor_type = EnumField(ActorType, read_only=True)
    actor = serializers.SerializerMethodField()

    class Meta:
        model = ActivityLog
        fields = [
            "id", "actor_type", "actor", "action", "entity_type", "entity_label",
            "before", "after", "created_at",
        ]

    def get_actor(self, obj):
        if obj.actor_type != ActorType.USER or not obj.actor_id:
            return "system"
        from apps.member.models import BusinessUser

        bu = BusinessUser.all_objects.filter(pk=obj.actor_id).select_related("user").first()
        return f"{bu.user.first_name} {bu.user.last_name}".strip() if bu else "unknown"
