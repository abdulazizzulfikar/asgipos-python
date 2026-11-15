from django.db import connection
from django.http import FileResponse, HttpResponseForbidden, JsonResponse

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


def serve_file(request, key):
    """GET /v1/files/{key}?expires=...&sig=... — the local storage driver's
    signed-URL endpoint (README "Private file storage"). No auth check
    beyond the signature itself: the signature IS the access grant, same
    as a real presigned S3 URL.
    """
    if not storage.verify(key, request.GET.get("expires"), request.GET.get("sig")):
        return HttpResponseForbidden("invalid or expired link")
    path = storage.path_for(key)
    try:
        return FileResponse(open(path, "rb"))
    except FileNotFoundError:
        return JsonResponse({"error": {"code": "not_found", "message": "file not found"}}, status=404)
