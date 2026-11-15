from django.utils import timezone
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import access
from apps.core.apperr import NotFound, ValidationFailed

from .models import ReminderStatus, SubjectReminder
from .serializers import SubjectReminderSerializer


class ReminderListCreateView(ListCreateAPIView):
    serializer_class = SubjectReminderSerializer

    def get_permissions(self):
        self.permission_code = access.PERM_RECORDS_READ if self.request.method == "GET" else access.PERM_RECORDS_WRITE
        self.write = self.request.method != "GET"
        return super().get_permissions()

    def get_queryset(self):
        qs = SubjectReminder.objects.all().order_by("due_date")
        status_name = self.request.query_params.get("status", "pending")
        if status_name:
            value = next((v for v, label in ReminderStatus.choices if label == status_name), None)
            if value is None:
                raise ValidationFailed("unknown status filter", fields={"status": status_name})
            qs = qs.filter(status=value)
        due_before = self.request.query_params.get("due_before")
        if due_before:
            qs = qs.filter(due_date__lte=due_before)
        return qs

    def perform_create(self, serializer):
        serializer.save(business=self.request.business_user.business, created_by=self.request.business_user)


class ReminderDetailView(RetrieveUpdateAPIView):
    serializer_class = SubjectReminderSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"
    permission_code = access.PERM_RECORDS_WRITE
    write = True

    def get_queryset(self):
        return SubjectReminder.objects.all()


class ReminderStatusView(APIView):
    permission_code = access.PERM_RECORDS_WRITE
    write = True

    def put(self, request, id):
        try:
            reminder = SubjectReminder.objects.get(uuid=id)
        except SubjectReminder.DoesNotExist as exc:
            raise NotFound("reminder not found") from exc

        name = request.data.get("status")
        value = next((v for v, label in ReminderStatus.choices if label == name), None)
        if value is None:
            raise ValidationFailed("unknown status", fields={"status": name})

        reminder.status = value
        if value == ReminderStatus.DONE:
            reminder.done_at = timezone.now()
        reminder.save(update_fields=["status", "done_at", "updated_at"])
        return Response(SubjectReminderSerializer(reminder).data)
