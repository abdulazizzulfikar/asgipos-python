"""Activity log writer — PRD 5.9. Call from an Action right after the
write it's recording, in the same transaction, same as asgipos-go.

Only wired into a few representative actions so far (checkout complete/void,
payment refund, customer anonymize) — extending this to every Action in
every module is tracked in ARCHITECTURE.md.
"""

from .models import ActivityLog, ActorType


def log(*, business, action: str, entity_type: str, outlet=None, actor_business_user=None,
        entity_id=None, entity_label="", before=None, after=None, request_id=None,
        actor_type=ActorType.USER):
    return ActivityLog.objects.create(
        business=business, outlet=outlet, actor_type=actor_type,
        actor_id=actor_business_user.id if actor_business_user else None,
        action=action, entity_type=entity_type, entity_id=entity_id, entity_label=entity_label,
        before=before, after=after, request_id=request_id,
    )
