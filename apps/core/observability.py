"""Metrics and structured logging — the Django equivalent of asgipos-go's
`internal/platform/observability` (README "Observability": `/health`,
`/ready`, `/metrics`, request logs carrying `request_id` and
`business_id`, never raw paths or ids in a metric label).
"""

import json
import logging
import time
import uuid

from prometheus_client import Counter, Gauge, Histogram

from . import tenant

request_logger = logging.getLogger("apps.core.request")

REQUESTS_TOTAL = Counter(
    "http_requests_total", "Total HTTP requests", ["method", "route", "status_class"]
)
REQUEST_DURATION = Histogram(
    "http_request_duration_seconds", "HTTP request duration", ["method", "route"]
)
REQUESTS_IN_FLIGHT = Gauge("http_requests_in_flight", "HTTP requests currently being served")


def _route_template(request) -> str:
    """The URL *pattern*, not the real path — asgipos-go's README is
    explicit that raw paths/ids never become a metric label (an
    unbounded id in a label is a classic way to blow up Prometheus's
    cardinality, and it'd leak which specific resources exist).
    """
    match = getattr(request, "resolver_match", None)
    return match.route if match else "unmatched"


class RequestIDMiddleware:
    """Assigns `request.request_id` (from `X-Request-ID` if the caller
    sent one, else a fresh uuid4), echoes it back as a response header,
    and logs one structured line per request carrying it plus
    `business_id` when the request resolved to a tenant. PRD section 9:
    "request_id untuk penelusuran" / "Log aplikasi ... selalu membawa
    request_id dan business_id".
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        start = time.monotonic()
        REQUESTS_IN_FLIGHT.inc()
        try:
            response = self.get_response(request)
        finally:
            REQUESTS_IN_FLIGHT.dec()
        duration = time.monotonic() - start

        response["X-Request-ID"] = request.request_id

        route = _route_template(request)
        status_class = f"{response.status_code // 100}xx"
        REQUESTS_TOTAL.labels(method=request.method, route=route, status_class=status_class).inc()
        REQUEST_DURATION.labels(method=request.method, route=route).observe(duration)

        # Not `request.business_user`: DRF's APIView wraps the Django
        # HttpRequest in its own rest_framework.Request and sets
        # business_user on *that* wrapper, which this outer Django
        # middleware never sees. The tenant contextvar is what's actually
        # shared — TenantMiddleware (which wraps this one) hasn't cleared
        # it yet at this point in the response phase.
        scope = tenant.current_scope()
        request_logger.info(
            "request",
            extra={
                "request_id": request.request_id,
                "business_id": str(scope.business_id) if scope else None,
                "method": request.method,
                "route": route,
                "status": response.status_code,
                "duration_ms": round(duration * 1000, 2),
            },
        )
        return response


class RequestIDLogFilter(logging.Filter):
    """Default `request_id`/`business_id` to None for any log record that
    doesn't carry them (most don't — only RequestIDMiddleware's own "request"
    line does), so the formatter string below never raises a KeyError.
    """

    def filter(self, record):
        if not hasattr(record, "request_id"):
            record.request_id = None
        if not hasattr(record, "business_id"):
            record.business_id = None
        return True


class JSONFormatter(logging.Formatter):
    """A real `json.dumps`, not `%`-string interpolation into a
    JSON-shaped template: the message or any `extra` value may itself
    contain quotes/newlines (a stack trace, a user-entered string), which
    would silently produce invalid JSON under naive string formatting.
    """

    def format(self, record):
        payload = {
            "time": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", None),
            "business_id": getattr(record, "business_id", None),
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload)
