from django.db import transaction
from django.http import JsonResponse

from . import idempotency, tenant


class TenantMiddleware:
    """Clears the tenant scope around each request.

    The scope itself is set by BusinessScopedJWTAuthentication (it needs the
    decoded token, which Django middleware runs before DRF parses). This
    middleware only guarantees no scope leaks from one request into the next
    on a thread a WSGI server reuses.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        tenant.set_scope(None)
        try:
            return self.get_response(request)
        finally:
            tenant.set_scope(None)


class IdempotencyMiddleware:
    """PRD 15.5 `Idempotency-Key` header on tenant write endpoints.

    Runs as a plain Django middleware (not a DRF concern) because it needs
    to short-circuit *before* the view re-executes any side effect — a
    request hash mismatch or a stored replay both return immediately
    without ever reaching the view. Business id is decoded from the JWT
    independently of BusinessScopedJWTAuthentication (see
    `idempotency.business_id_from_request`): this is a cache key, not an
    authorization decision, so a decode failure just skips the optimization
    and lets normal auth further down reject the request as usual.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not idempotency.applies_to(request):
            return self.get_response(request)

        key = request.headers.get("Idempotency-Key")
        if not key:
            return self.get_response(request)

        business_id = idempotency.business_id_from_request(request)
        if business_id is None:
            return self.get_response(request)

        request_hash = idempotency.request_hash(request)

        # RLS on idempotency_record needs `app.business_id` set for the
        # duration of these statements. `SET LOCAL` only lives for the
        # current transaction, and outside an explicit atomic() block each
        # statement is its own implicit transaction — so this must be
        # wrapped, unlike the view itself (ATOMIC_REQUESTS covers that).
        #
        # `claim()` atomically inserts a status_code=NULL placeholder row —
        # "I'm handling this key now". If that fails (row already exists),
        # the existing row tells us which of the three PRD 15.5 outcomes
        # applies: still processing (409), a body mismatch (422), or a
        # replay of the stored response.
        with transaction.atomic():
            tenant.apply_rls(business_id=business_id)
            record = idempotency.claim(business_id, key, request_hash_value=request_hash)

        if record is None:
            with transaction.atomic():
                tenant.apply_rls(business_id=business_id)
                existing = idempotency.find(business_id, key)
            if existing is None:
                return self.get_response(request)  # lost a race with a concurrent abandon(); just proceed
            if existing.status_code is None:
                return JsonResponse(
                    {"error": {"code": "conflict",
                               "message": "a request with this Idempotency-Key is still being processed",
                               "fields": {}}},
                    status=409,
                )
            if existing.request_hash != request_hash:
                return JsonResponse(
                    {"error": {"code": "validation_failed",
                               "message": "Idempotency-Key reused with a different request body",
                               "fields": {"Idempotency-Key": "conflict"}}},
                    status=422,
                )
            return JsonResponse(existing.response_body, status=existing.status_code, safe=False)

        try:
            response = self.get_response(request)
        except Exception:
            with transaction.atomic():
                tenant.apply_rls(business_id=business_id)
                idempotency.abandon(record)
            raise

        with transaction.atomic():
            tenant.apply_rls(business_id=business_id)
            if 200 <= response.status_code < 300 and getattr(response, "content", None):
                idempotency.finish(
                    record, status_code=response.status_code, response_body=idempotency.parse_body(response)
                )
            else:
                # Not a success: release the claim so a retry with the same
                # key isn't permanently stuck behind the 409 above.
                idempotency.abandon(record)
        return response
