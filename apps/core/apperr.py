"""Domain errors mapped to HTTP by apps.core.exceptions.

Mirrors asgipos-go's internal/platform/apperr: domain code never leans on
DRF/Django's built-in exceptions directly, so the error envelope stays
`{"error": {"code", "message", "fields"}}` everywhere.
"""

from rest_framework.exceptions import APIException


class AppError(APIException):
    code = "error"
    status_code = 400

    def __init__(self, message: str | None = None, fields: dict | None = None):
        self.fields = fields or {}
        super().__init__(detail=message or self.default_detail)


class NotFound(AppError):
    """Also used for cross-tenant/cross-outlet access: PRD section 7 —
    "Resource di luar bisnis atau outlet yang diizinkan mengembalikan 404,
    bukan 403, agar keberadaannya tidak bocor."
    """

    code = "not_found"
    status_code = 404
    default_detail = "resource not found"


class ValidationFailed(AppError):
    code = "validation_failed"
    status_code = 422
    default_detail = "validation failed"


class Conflict(AppError):
    code = "conflict"
    status_code = 409
    default_detail = "conflict"


class PermissionDenied(AppError):
    code = "permission_denied"
    status_code = 403
    default_detail = "permission denied"


class EntitlementDenied(AppError):
    code = "entitlement_denied"
    status_code = 403
    default_detail = "module not available on current plan"


class LimitExceeded(AppError):
    code = "limit_exceeded"
    status_code = 403
    default_detail = "plan limit exceeded"


class RateLimited(AppError):
    code = "rate_limited"
    status_code = 429
    default_detail = "too many requests"
