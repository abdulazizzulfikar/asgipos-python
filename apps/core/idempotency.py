"""PRD 15.5: `Idempotency-Key` on write endpoints — additional to the
ledger-level `idempotency_key`. Same key + same body -> replay the stored
response. Same key + different body -> 422. ~72h TTL.
"""

import hashlib
import json
from datetime import timedelta

from django.utils import timezone

from .jwtauth import decode_access_token
from .models import BusinessIdempotencyRecord

TTL_HOURS = 72

_IDEMPOTENT_METHODS = ("POST", "PUT", "PATCH", "DELETE")
_EXEMPT_PREFIXES = ("/v1/auth/", "/v1/files/")


def applies_to(request) -> bool:
    return (
        request.method in _IDEMPOTENT_METHODS
        and request.path.startswith("/v1/")
        and not request.path.startswith(_EXEMPT_PREFIXES)
    )


def business_id_from_request(request) -> int | None:
    """Best-effort decode: this is a caching key, not a security boundary
    — real authorization still happens in BusinessScopedJWTAuthentication
    further down the stack.
    """
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    try:
        claims = decode_access_token(header[7:])
        return int(claims["bid"])
    except Exception:  # noqa: BLE001
        return None


def request_hash(request) -> str:
    return hashlib.sha256(request.body).hexdigest()


def find(business_id: int, key: str) -> BusinessIdempotencyRecord | None:
    return BusinessIdempotencyRecord.objects.filter(business_id=business_id, key=key).first()


def store(business_id: int, key: str, *, request_hash_value: str, status_code: int, response_body) -> None:
    BusinessIdempotencyRecord.objects.get_or_create(
        business_id=business_id, key=key,
        defaults={
            "request_hash": request_hash_value, "status_code": status_code,
            "response_body": response_body, "expires_at": timezone.now() + timedelta(hours=TTL_HOURS),
        },
    )


def parse_body(response) -> object:
    try:
        return json.loads(response.content.decode())
    except (ValueError, UnicodeDecodeError):
        return None
