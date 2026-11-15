"""One-line helper to call from a view's perform_create/update/destroy (or
inline after any write) — the Django equivalent of the Action wrapper in
asgipos-go writing `activity_log` in the same transaction as the write it's
recording (PRD 5.9 / section 11 "Action menulis activity_log").
"""

from .services import log


def log_write(request, instance, action: str, *, before=None, after=None, entity_type: str | None = None):
    business = getattr(instance, "business", None) or request.business_user.business
    outlet = getattr(instance, "outlet", None)
    entity_type = entity_type or instance.__class__._meta.model_name
    entity_label = str(getattr(instance, "uuid", "") or getattr(instance, "pk", ""))
    return log(
        business=business, outlet=outlet, action=action, entity_type=entity_type,
        entity_id=getattr(instance, "id", None), entity_label=entity_label,
        actor_business_user=getattr(request, "business_user", None), before=before, after=after,
    )
