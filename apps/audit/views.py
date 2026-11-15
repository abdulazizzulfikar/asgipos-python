from rest_framework.generics import ListAPIView

from apps.core import access

from .models import ActivityLog
from .serializers import ActivityLogSerializer


class ActivityLogListView(ListAPIView):
    serializer_class = ActivityLogSerializer
    permission_code = access.PERM_AUDIT_READ
    write = False

    def get_queryset(self):
        qs = ActivityLog.objects.all().order_by("-id")
        entity_type = self.request.query_params.get("entity_type")
        if entity_type:
            qs = qs.filter(entity_type=entity_type)
        action = self.request.query_params.get("action")
        if action:
            qs = qs.filter(action=action)
        return qs
