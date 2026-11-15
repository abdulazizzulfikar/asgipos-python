from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.generics import ListCreateAPIView, RetrieveAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import access
from apps.core.apperr import Conflict, NotFound, ValidationFailed
from apps.team.models import TeamMemberTimeOff

from .models import Appointment, AppointmentItem, AppointmentItemTeamMember, AppointmentStatus
from .serializers import (
    AppointmentItemSerializer,
    AppointmentItemTeamMemberSerializer,
    AppointmentSerializer,
)


class _AppointmentPermissionMixin:
    def get_permissions(self):
        self.permission_code = access.PERM_APPOINTMENT_READ if self.request.method == "GET" else access.PERM_APPOINTMENT_WRITE
        self.write = self.request.method != "GET"
        return super().get_permissions()


class AppointmentListCreateView(_AppointmentPermissionMixin, ListCreateAPIView):
    serializer_class = AppointmentSerializer

    def get_queryset(self):
        return Appointment.objects.all().outlet_scoped().order_by("-id")

    def perform_create(self, serializer):
        serializer.validated_data.pop("items", None)
        serializer.save(business=self.request.business_user.business, created_by=self.request.business_user)

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "appointment.create")


class AppointmentDetailView(_AppointmentPermissionMixin, RetrieveAPIView):
    serializer_class = AppointmentSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"

    def get_queryset(self):
        return Appointment.objects.all().outlet_scoped()

    def put(self, request, id):
        appointment = self._get(id)
        serializer = AppointmentSerializer(appointment, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.validated_data.pop("items", None)

        expected_version = request.data.get("version")
        if expected_version is not None and int(expected_version) != appointment.version:
            raise Conflict("version mismatch", fields={"version": appointment.version})

        appointment = serializer.save(version=appointment.version + 1)
        return Response(AppointmentSerializer(appointment).data)

    def _get(self, id):
        try:
            return self.get_queryset().get(uuid=id)
        except Appointment.DoesNotExist as exc:
            raise NotFound("appointment not found") from exc


class AppointmentStatusView(APIView):
    permission_code = access.PERM_APPOINTMENT_WRITE
    write = True

    def post(self, request, id):
        try:
            appointment = Appointment.objects.outlet_scoped().get(uuid=id)
        except Appointment.DoesNotExist as exc:
            raise NotFound("appointment not found") from exc

        name = request.data.get("status")
        value = _status_value(name)
        if value == AppointmentStatus.CANCELLED and not request.data.get("cancel_reason"):
            raise ValidationFailed("cancel_reason is required", fields={"cancel_reason": "required"})

        appointment.status = value
        if value == AppointmentStatus.CANCELLED:
            appointment.cancelled_at = timezone.now()
            appointment.cancel_reason = request.data["cancel_reason"]
        appointment.version += 1
        appointment.save()

        from apps.audit.helpers import log_write

        log_write(request, appointment, "appointment.status", after={"status": appointment.get_status_display()})
        return Response(AppointmentSerializer(appointment).data)


def _status_value(name: str) -> int:
    for value, label in AppointmentStatus.choices:
        if label == name:
            return value
    raise ValidationFailed("unknown status", fields={"status": name})


class AppointmentItemListCreateView(_AppointmentPermissionMixin, ListCreateAPIView):
    serializer_class = AppointmentItemSerializer

    def _appointment(self):
        try:
            return Appointment.objects.outlet_scoped().get(uuid=self.kwargs["appointment_id"])
        except Appointment.DoesNotExist as exc:
            raise NotFound("appointment not found") from exc

    def get_queryset(self):
        return AppointmentItem.objects.filter(appointment=self._appointment())

    @transaction.atomic
    def post(self, request, appointment_id):
        appointment = self._appointment()
        serializer = AppointmentItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        team_members = data.pop("team_members", [])

        item = AppointmentItem.objects.create(
            business=appointment.business, outlet=appointment.outlet, appointment=appointment, **data
        )

        for tm_data in team_members:
            team_member = tm_data["team_member"]
            start_at, end_at = data["start_at"], data["end_at"]
            on_leave = TeamMemberTimeOff.objects.filter(
                team_member=team_member, start_at__lt=end_at, end_at__gt=start_at,
            ).filter(Q(outlet_id=appointment.outlet_id) | Q(outlet_id__isnull=True))
            if on_leave.exists():
                raise Conflict(
                    "team member is on time off during this slot",
                    fields={"team_member_id": str(team_member.uuid)},
                )
            try:
                AppointmentItemTeamMember.objects.create(
                    business=appointment.business, outlet=appointment.outlet, appointment_item=item,
                    team_member=team_member, role=tm_data.get("role", 1),
                    start_at=start_at, end_at=end_at, is_blocking=tm_data.get("is_blocking", True),
                )
            except IntegrityError as exc:
                raise Conflict(
                    "team member already booked for an overlapping slot",
                    fields={"team_member_id": str(team_member.uuid)},
                ) from exc

        from apps.audit.helpers import log_write

        log_write(request, item, "appointment_item.create")
        return Response(AppointmentItemSerializer(item).data, status=status.HTTP_201_CREATED)


class AppointmentItemDetailView(_AppointmentPermissionMixin, APIView):
    def delete(self, request, appointment_id, item_id):
        try:
            item = AppointmentItem.objects.get(uuid=item_id, appointment__uuid=appointment_id)
        except AppointmentItem.DoesNotExist as exc:
            raise NotFound("appointment item not found") from exc

        from apps.audit.helpers import log_write

        log_write(request, item, "appointment_item.delete")
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
