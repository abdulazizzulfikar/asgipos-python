"""PRD 15.10: a session open for 16 hours is auto-closed, flagged
`is_auto_closed`, logged with actor `system`. `apps.attendance.services.
auto_close_stale_sessions` already runs inline at clock-in, clock-out, and
whenever the summary is opened — this command is the "every 5 minutes"
periodic worker the PRD also asks for, so the numbers are right even on a
day nobody hits those endpoints. Needs the owner role, same as
retention_sweep (RLS would otherwise hide every business's rows):

    DB_ROLE=owner python manage.py auto_close_attendance
"""

from django.core.management.base import BaseCommand

from apps.attendance.services import auto_close_stale_sessions


class Command(BaseCommand):
    help = "Auto-close attendance sessions open for 16+ hours (PRD 15.10)."

    def handle(self, *args, **kwargs):
        closed = auto_close_stale_sessions()
        self.stdout.write(self.style.SUCCESS(f"auto-closed {closed} session(s)"))
