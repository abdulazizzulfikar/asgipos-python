"""Clock-in/out rules (PRD 15.10) — the Django equivalent of
asgipos-go's `internal/attendance/action/*.go`.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core.apperr import Conflict, ValidationFailed
from apps.team.models import TeamMember

from .models import AUTO_CLOSE_AFTER_HOURS, MAX_SESSIONS_PER_DAY, TeamMemberAttendance


def auto_close_stale_sessions(business=None) -> int:
    """Run opportunistically at clock-in, clock-out, and whenever the
    summary is opened — not only from a periodic worker — so the numbers
    are correct even if a background job is late or not running at all
    (PRD 15.10). Returns how many sessions were closed.
    """
    cutoff = timezone.now() - timedelta(hours=AUTO_CLOSE_AFTER_HOURS)
    qs = TeamMemberAttendance.all_objects.filter(
        clock_out_at__isnull=True, deleted_at__isnull=True, clock_in_at__lte=cutoff
    )
    if business is not None:
        qs = qs.filter(business=business)

    count = 0
    for session in qs:
        session.clock_out_at = session.clock_in_at + timedelta(hours=AUTO_CLOSE_AFTER_HOURS)
        session.is_auto_closed = True
        session.save(update_fields=["clock_out_at", "is_auto_closed", "updated_at"])
        count += 1
    return count


@transaction.atomic
def clock_in(*, business, team_member: TeamMember, outlet, at=None, recorded_by=None) -> TeamMemberAttendance:
    auto_close_stale_sessions(business)
    TeamMember.objects.select_for_update().get(pk=team_member.pk)  # lock, matches PRD's FOR UPDATE

    at = at or timezone.now()
    if TeamMemberAttendance.objects.filter(team_member=team_member, clock_out_at__isnull=True).exists():
        raise Conflict("an open session already exists for this team member")

    work_date = timezone.localtime(at).date()
    used = set(
        TeamMemberAttendance.objects.filter(team_member=team_member, work_date=work_date)
        .values_list("sequence", flat=True)
    )
    if len(used) >= MAX_SESSIONS_PER_DAY:
        raise Conflict(f"maximum {MAX_SESSIONS_PER_DAY} sessions per day reached")
    sequence = next(s for s in range(1, MAX_SESSIONS_PER_DAY + 1) if s not in used)

    return TeamMemberAttendance.objects.create(
        business=business, outlet=outlet, team_member=team_member, work_date=work_date,
        sequence=sequence, clock_in_at=at, clock_in_by=recorded_by,
    )


@transaction.atomic
def clock_out(*, team_member: TeamMember, at=None, recorded_by=None) -> TeamMemberAttendance:
    auto_close_stale_sessions(team_member.business)
    try:
        session = TeamMemberAttendance.objects.select_for_update().get(
            team_member=team_member, clock_out_at__isnull=True,
        )
    except TeamMemberAttendance.DoesNotExist as exc:
        raise Conflict("no open session for this team member") from exc

    at = at or timezone.now()
    if at <= session.clock_in_at:
        raise ValidationFailed("clock_out must be after clock_in")

    session.clock_out_at = at
    session.clock_out_by = recorded_by
    session.save(update_fields=["clock_out_at", "clock_out_by", "updated_at"])
    return session


def adjust(session: TeamMemberAttendance, *, clock_in_at=None, clock_out_at=None, reason: str,
           recorded_by=None) -> TeamMemberAttendance:
    """Manager correction — `adjusted_reason` required; `is_auto_closed`
    stays true as history even after correction (PRD 15.10).
    """
    if not reason:
        raise ValidationFailed("adjusted_reason is required", fields={"adjusted_reason": "required"})
    if clock_in_at:
        session.clock_in_at = clock_in_at
    if clock_out_at:
        session.clock_out_at = clock_out_at
    session.adjusted_reason = reason
    session.save(update_fields=["clock_in_at", "clock_out_at", "adjusted_reason", "updated_at"])
    return session


def summary(business, *, team_member=None, date_from=None, date_to=None):
    """Per-member recap: days present, session count, total hours (auto-
    closed sessions count 0 until corrected), list of forgotten clock-outs.
    """
    qs = TeamMemberAttendance.objects.filter(business=business)
    if team_member is not None:
        qs = qs.filter(team_member=team_member)
    if date_from:
        qs = qs.filter(work_date__gte=date_from)
    if date_to:
        qs = qs.filter(work_date__lte=date_to)

    rows = {}
    for session in qs.select_related("team_member"):
        key = session.team_member_id
        row = rows.setdefault(key, {
            "team_member_id": str(session.team_member.uuid),
            "days": set(), "sessions": 0, "total_hours": 0.0, "not_clocked_out": [],
        })
        row["days"].add(session.work_date)
        row["sessions"] += 1
        if session.clock_out_at and not (session.is_auto_closed and not session.adjusted_reason):
            row["total_hours"] += (session.clock_out_at - session.clock_in_at).total_seconds() / 3600
        if session.is_auto_closed and not session.adjusted_reason:
            row["not_clocked_out"].append(str(session.uuid))

    return [
        {
            "team_member_id": r["team_member_id"], "days_present": len(r["days"]),
            "session_count": r["sessions"], "total_hours": round(r["total_hours"], 2),
            "not_clocked_out": r["not_clocked_out"],
        }
        for r in rows.values()
    ]
