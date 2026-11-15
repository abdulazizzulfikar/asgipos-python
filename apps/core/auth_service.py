"""Token issuing, rotation and reuse detection — PRD section 4 "refresh
token yang bisa dicabut" and section 9 "rotasi dengan deteksi pemakaian
ulang". Only the hash is ever stored (README / PRD section 6).
"""

import hashlib
import secrets
import uuid
from datetime import timedelta

import psycopg
from django.conf import settings
from django.utils import timezone

from .jwtauth import encode_access_token
from .models import RefreshToken, User

REFRESH_TOKEN_TTL = timedelta(days=30)


def _hash(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode()).hexdigest()


def issue_token_pair(*, user: User, business_user, request=None,
                      family_id: uuid.UUID | None = None) -> dict:
    """Mint a fresh access + refresh token for this (user, business_user).

    `family_id` carries forward across rotations so reuse of an old token
    can revoke the whole lineage; omit it to start a brand new family
    (register/login).
    """
    access = encode_access_token(
        user_id=user.id,
        business_id=business_user.business_id,
        business_user_id=business_user.id,
        role=business_user.get_role_display(),
        perm_version=business_user.perm_version,
    )

    raw_refresh = secrets.token_urlsafe(48)
    RefreshToken.objects.create(
        user=user,
        business_user=business_user,
        token_hash=_hash(raw_refresh),
        family_id=family_id or uuid.uuid4(),
        expires_at=timezone.now() + REFRESH_TOKEN_TTL,
        user_agent=(request.headers.get("User-Agent", "") if request else "")[:255],
        ip_address=_client_ip(request) if request else None,
    )
    return {"access_token": access, "refresh_token": raw_refresh, "token_type": "Bearer"}


def rotate_refresh_token(raw_token: str, *, request=None) -> dict:
    """Returns a new token pair. Raises ValueError("reused") if the token
    was already rotated (and revokes the whole family as a side effect) or
    ValueError("invalid") if it's unknown/expired/revoked.
    """
    token_hash = _hash(raw_token)
    try:
        record = RefreshToken.objects.select_related("user", "business_user__business").get(
            token_hash=token_hash
        )
    except RefreshToken.DoesNotExist as exc:
        raise ValueError("invalid") from exc

    if record.revoked_at is not None or record.replaced_by_id is not None:
        # Reuse of an already-rotated/revoked token: burn the whole family.
        # Done on its own connection, committed immediately: the view is
        # about to raise (this request's ATOMIC_REQUESTS transaction will
        # roll back), and this revoke must survive that — it's the whole
        # point of reuse detection.
        _revoke_family_immediately(record.family_id)
        raise ValueError("reused")

    if record.expires_at < timezone.now():
        raise ValueError("invalid")

    new_pair = issue_token_pair(
        user=record.user, business_user=record.business_user, request=request,
        family_id=record.family_id,
    )
    newest = RefreshToken.objects.filter(token_hash=_hash(new_pair["refresh_token"])).first()
    record.revoked_at = timezone.now()
    record.replaced_by = newest
    record.save(update_fields=["revoked_at", "replaced_by"])
    return new_pair


def _revoke_family_immediately(family_id: uuid.UUID) -> None:
    """A standalone, auto-committing connection — not the ORM, not the
    request's ambient transaction. `refresh_token` has no `business_id`
    (it's per-user, not tenant-scoped) and no RLS policy, so no
    `app.business_id` dance is needed here, unlike apps.core.tenant.
    """
    db = settings.DATABASES["default"]
    conn = psycopg.connect(
        host=db["HOST"], port=db["PORT"], dbname=db["NAME"],
        user=db["USER"], password=db["PASSWORD"], autocommit=True,
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE refresh_token SET revoked_at = now() WHERE family_id = %s AND revoked_at IS NULL",
                [str(family_id)],
            )
    finally:
        conn.close()


def revoke_refresh_token(raw_token: str) -> None:
    RefreshToken.objects.filter(token_hash=_hash(raw_token), revoked_at__isnull=True).update(
        revoked_at=timezone.now()
    )


def revoke_all_for_business_user(business_user_id: int) -> None:
    """Called when a membership is suspended (README "Access management")."""
    RefreshToken.objects.filter(
        business_user_id=business_user_id, revoked_at__isnull=True
    ).update(revoked_at=timezone.now())


def _client_ip(request) -> str | None:
    return request.META.get("REMOTE_ADDR") if request else None
