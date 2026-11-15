from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import access
from apps.core.apperr import NotFound
from apps.outlet.models import Outlet
from apps.team.models import TeamMember

from . import services
from .models import TeamMemberAttendance
from .serializers import (
    AdjustAttendanceSerializer,
    AttendanceSerializer,
    ClockInSerializer,
    ClockOutSerializer,
)


class AttendanceListView(ListAPIView):
    serializer_class = AttendanceSerializer
    permission_code = access.PERM_ATTENDANCE_READ
    write = False

    def get_queryset(self):
        services.auto_close_stale_sessions(self.request.business_user.business)
        qs = TeamMemberAttendance.objects.all().outlet_scoped().order_by("-work_date", "-sequence")
        team_member_id = self.request.query_params.get("team_member_id")
        if team_member_id:
            qs = qs.filter(team_member__uuid=team_member_id)
        return qs


class ClockInView(APIView):
    permission_code = access.PERM_ATTENDANCE_CLOCK
    write = True

    def post(self, request):
        serializer = ClockInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            team_member = TeamMember.objects.get(uuid=data["team_member_id"])
            outlet = Outlet.objects.get(uuid=data["outlet_id"])
        except (TeamMember.DoesNotExist, Outlet.DoesNotExist) as exc:
            raise NotFound("team_member or outlet not found") from exc

        session = services.clock_in(
            business=request.business_user.business, team_member=team_member, outlet=outlet,
            at=data.get("at"), recorded_by=request.business_user,
        )
        return Response(AttendanceSerializer(session).data, status=201)


class ClockOutView(APIView):
    permission_code = access.PERM_ATTENDANCE_CLOCK
    write = True

    def post(self, request):
        serializer = ClockOutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            team_member = TeamMember.objects.get(uuid=data["team_member_id"])
        except TeamMember.DoesNotExist as exc:
            raise NotFound("team_member not found") from exc

        session = services.clock_out(
            team_member=team_member, at=data.get("at"), recorded_by=request.business_user
        )
        return Response(AttendanceSerializer(session).data)


class AttendanceAdjustView(APIView):
    permission_code = access.PERM_ATTENDANCE_MANAGE
    write = True

    def put(self, request, id):
        try:
            session = TeamMemberAttendance.objects.get(uuid=id)
        except TeamMemberAttendance.DoesNotExist as exc:
            raise NotFound("attendance session not found") from exc
        serializer = AdjustAttendanceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        session = services.adjust(
            session, clock_in_at=data.get("clock_in_at"), clock_out_at=data.get("clock_out_at"),
            reason=data["adjusted_reason"], recorded_by=request.business_user,
        )

        from apps.audit.helpers import log_write

        log_write(request, session, "attendance.adjust", after={"adjusted_reason": session.adjusted_reason})
        return Response(AttendanceSerializer(session).data)


class AttendanceSummaryView(APIView):
    permission_code = access.PERM_ATTENDANCE_READ
    write = False

    def get(self, request):
        services.auto_close_stale_sessions(request.business_user.business)
        team_member = None
        tm_id = request.query_params.get("team_member_id")
        if tm_id:
            try:
                team_member = TeamMember.objects.get(uuid=tm_id)
            except TeamMember.DoesNotExist as exc:
                raise NotFound("team_member not found") from exc

        rows = services.summary(
            request.business_user.business, team_member=team_member,
            date_from=request.query_params.get("from"), date_to=request.query_params.get("to"),
        )
        return Response({"data": rows})


class NotClockedOutView(APIView):
    permission_code = access.PERM_ATTENDANCE_MANAGE
    write = False

    def get(self, request):
        services.auto_close_stale_sessions(request.business_user.business)
        rows = TeamMemberAttendance.objects.filter(
            is_auto_closed=True, adjusted_reason=""
        ).order_by("-clock_in_at")
        return Response(AttendanceSerializer(rows, many=True).data)
