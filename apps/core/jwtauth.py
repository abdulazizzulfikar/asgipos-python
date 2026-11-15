"""Access-token issuing/verification — mirrors PRD section 7 "Klaim JWT".

Claims: sub (user id), bid (business id), bu (business_user id), role,
outlets (outlet ids this token is restricted to; empty = all), pv
(perm_version, bumped on membership/permission change so old tokens are
rejected), exp (short, ~15 min).
"""

import time
import uuid

import jwt
from django.conf import settings

ACCESS_TOKEN_TTL_SECONDS = 15 * 60


def encode_access_token(*, user_id: int, business_id: int, business_user_id: int,
                         role: str, perm_version: int) -> str:
    """`outlets` is deliberately not embedded: it's read fresh from
    business_user_outlet on every request (authentication.py), so a member
    whose allowed outlets change or get deleted fails closed immediately
    instead of waiting for the token to expire (see README "Access
    management").
    """
    now = int(time.time())
    payload = {
        "sub": str(user_id),
        "bid": str(business_id),
        "bu": str(business_user_id),
        "role": role,
        "pv": perm_version,
        "iat": now,
        "exp": now + ACCESS_TOKEN_TTL_SECONDS,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.SIMPLE_JWT["SIGNING_KEY"], algorithm="HS256")


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.SIMPLE_JWT["SIGNING_KEY"], algorithms=["HS256"])
