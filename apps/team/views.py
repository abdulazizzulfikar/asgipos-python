from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.generics import ListAPIView, ListCreateAPIView, RetrieveUpdateDestroyAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import access
from apps.core.apperr import Conflict, NotFound, ValidationFailed
from apps.core.guard import check_limit

from .models import CommissionRate, TeamMember, TeamMemberTimeOff
from .serializers import CommissionRateSerializer, TeamMemberSerializer, TimeOffSerializer


class _TeamPermissionMixin:
    def get_permissions(self):
        self.permission_code = access.PERM_TEAM_READ if self.request.method == "GET" else access.PERM_TEAM_WRITE
        self.write = self.request.method != "GET"
        return super().get_permissions()


class TeamMemberListCreateView(_TeamPermissionMixin, ListCreateAPIView):
    serializer_class = TeamMemberSerializer

    def get_queryset(self):
        return TeamMember.objects.all().order_by("-id")

    def perform_create(self, serializer):
        business = self.request.business_user.business
        check_limit(business, resource="team_members", current_count=TeamMember.objects.count())
        serializer.save(business=business)

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "team_member.create")


class TeamMemberDetailView(_TeamPermissionMixin, RetrieveUpdateDestroyAPIView):
    serializer_class = TeamMemberSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"

    def get_queryset(self):
        return TeamMember.objects.all()

    def perform_update(self, serializer):
        serializer.save()

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "team_member.update")

    def perform_destroy(self, instance):
        instance.deleted_at = timezone.now()
        instance.save(update_fields=["deleted_at"])

        from apps.audit.helpers import log_write

        log_write(self.request, instance, "team_member.delete")

    def destroy(self, request, *args, **kwargs):
        super().destroy(request, *args, **kwargs)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AvailableTeamMembersView(_TeamPermissionMixin, ListAPIView):
    """GET /v1/team/available?start_at=...&end_at=...&outlet_id=...

    Excludes anyone with an overlapping TeamMemberTimeOff (PRD 15.1), so
    they don't show up when staff assign an appointment.
    """

    serializer_class = TeamMemberSerializer

    def get_queryset(self):
        start_at = self.request.query_params.get("start_at")
        end_at = self.request.query_params.get("end_at")
        if not start_at or not end_at:
            raise ValidationFailed(
                "start_at and end_at are required", fields={"start_at": "required", "end_at": "required"}
            )
        on_leave = TeamMemberTimeOff.objects.filter(
            start_at__lt=end_at, end_at__gt=start_at
        ).values_list("team_member_id", flat=True)
        return TeamMember.objects.filter(is_bookable=True, is_active=True).exclude(id__in=on_leave)


class TimeOffListCreateView(ListAPIView):
    serializer_class = TimeOffSerializer

    def get_queryset(self):
        return TeamMemberTimeOff.objects.all().order_by("-id")

    def get_permissions(self):
        self.permission_code = access.PERM_TEAM_READ if self.request.method == "GET" else access.PERM_TEAM_WRITE
        self.write = self.request.method != "GET"
        return super().get_permissions()

    @transaction.atomic
    def post(self, request):
        serializer = TimeOffSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        business = request.business_user.business

        team_members = list(TeamMember.objects.filter(uuid__in=data["team_member_ids"]))
        if len(team_members) != len(set(data["team_member_ids"])):
            raise NotFound("one or more team_member_ids not found")

        from apps.appointment.models import AppointmentItemTeamMember, AppointmentStatus

        affected_appointments: list[str] = []
        created = []
        for tm in team_members:
            row = TeamMemberTimeOff.objects.create(
                business=business, team_member=tm, outlet=data.get("outlet"),
                kind=data["kind"], start_at=data["start_at"], end_at=data["end_at"],
                remark=data.get("remark", ""), created_by=request.business_user,
            )
            created.append(row)
            # Overlapping appointments are a warning, not blocked (PRD 15.1).
            overlapping = (
                AppointmentItemTeamMember.objects.filter(
                    team_member=tm,
                    appointment_item__appointment__start_at__lt=data["end_at"],
                    appointment_item__appointment__end_at__gt=data["start_at"],
                )
                .exclude(appointment_item__appointment__status=AppointmentStatus.CANCELLED)
                .values_list("appointment_item__appointment__uuid", flat=True)
                .distinct()
            )
            affected_appointments.extend(str(uuid) for uuid in overlapping)

        from apps.audit.helpers import log_write

        for row in created:
            log_write(request, row, "team_member_time_off.create")

        return Response(
            {
                "created": TimeOffSerializer(created, many=True).data,
                "affected_appointments": affected_appointments,
            },
            status=status.HTTP_201_CREATED,
        )


class TimeOffDetailView(APIView):
    permission_code = access.PERM_TEAM_WRITE
    write = True

    def delete(self, request, id):
        try:
            row = TeamMemberTimeOff.objects.get(uuid=id)
        except TeamMemberTimeOff.DoesNotExist as exc:
            raise NotFound("time off not found") from exc
        row.deleted_at = timezone.now()
        row.save(update_fields=["deleted_at"])

        from apps.audit.helpers import log_write

        log_write(request, row, "team_member_time_off.delete")
        return Response(status=status.HTTP_204_NO_CONTENT)


class CommissionRateListCreateView(_TeamPermissionMixin, ListCreateAPIView):
    serializer_class = CommissionRateSerializer

    def _team_member(self):
        try:
            return TeamMember.objects.get(uuid=self.kwargs["team_member_id"])
        except TeamMember.DoesNotExist as exc:
            raise NotFound("team member not found") from exc

    def get_queryset(self):
        return CommissionRate.objects.filter(team_member=self._team_member())

    def perform_create(self, serializer):
        tm = self._team_member()
        try:
            serializer.save(business=tm.business, team_member=tm)
        except Exception as exc:  # unique_violation from the partial indexes
            if "uq_commission_rate" in str(exc):
                raise Conflict("a commission rate for this target already exists") from exc
            raise

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "commission_rate.create")


class CommissionRateDetailView(_TeamPermissionMixin, RetrieveUpdateDestroyAPIView):
    serializer_class = CommissionRateSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"

    def get_queryset(self):
        return CommissionRate.objects.all()

    def perform_destroy(self, instance):
        instance.deleted_at = timezone.now()
        instance.save(update_fields=["deleted_at"])

        from apps.audit.helpers import log_write

        log_write(self.request, instance, "commission_rate.delete")

    def destroy(self, request, *args, **kwargs):
        super().destroy(request, *args, **kwargs)
        return Response(status=status.HTTP_204_NO_CONTENT)
