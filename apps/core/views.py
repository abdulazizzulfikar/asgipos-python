import ipaddress

from django.conf import settings
from django.db import connection
from django.http import (
    FileResponse,
    HttpResponse,
    HttpResponseForbidden,
    HttpResponseNotFound,
    JsonResponse,
)

from . import storage


def health(request):
    return JsonResponse({"status": "ok"})


def ready(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception as exc:  # noqa: BLE001
        return JsonResponse({"status": "error", "detail": str(exc)}, status=503)
    return JsonResponse({"status": "ready"})


_PRIVATE_NETWORKS = [ipaddress.ip_network(n) for n in (
    "127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
)]


def _is_private_or_loopback(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    return any(ip in net for net in _PRIVATE_NETWORKS)


def metrics(request):
    """Prometheus text exposition (README "Observability"). Protected two
    ways, same as the Go server: a bearer token if `METRICS_TOKEN` is set,
    or — if it isn't — loopback/private-peer-only, and any request
    carrying a proxy header (`X-Forwarded-For`/`X-Real-IP`) is refused
    with 404 rather than trusted, since an unset token means no proxy has
    been configured to strip/own those headers yet.
    """
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

    token = settings.METRICS_TOKEN
    if token:
        if request.headers.get("Authorization") != f"Bearer {token}":
            return HttpResponseForbidden()
    else:
        if request.headers.get("X-Forwarded-For") or request.headers.get("X-Real-IP"):
            return HttpResponseNotFound()
        if not _is_private_or_loopback(request.META.get("REMOTE_ADDR", "")):
            return HttpResponseNotFound()

    return HttpResponse(generate_latest(), content_type=CONTENT_TYPE_LATEST)


def serve_file(request, key):
    """GET /v1/files/{key}?expires=...&sig=... — the local storage driver's
    signed-URL endpoint (README "Private file storage"). No auth check
    beyond the signature itself: the signature IS the access grant, same
    as a real presigned S3 URL.

    Under `STORAGE_DRIVER=s3` this always 404s: attachments live in the
    object store and `storage.sign_url()` already returns a real presigned
    S3 GET, checked by the store itself — there's nothing here to serve.
    """
    if settings.STORAGE_DRIVER != "local":
        return HttpResponseNotFound()
    if not storage.verify(key, request.GET.get("expires"), request.GET.get("sig")):
        return HttpResponseForbidden("invalid or expired link")
    path = storage.path_for(key)
    try:
        return FileResponse(open(path, "rb"))
    except FileNotFoundError:
        return JsonResponse({"error": {"code": "not_found", "message": "file not found"}}, status=404)
