"""Private file storage with short-lived signed URLs (PRD 9, README
"Private file storage"). `local` driver only — an `s3` driver can be added
behind the same two functions without touching callers.
"""

import hashlib
import hmac
import os
import time
import uuid

from django.conf import settings

DEFAULT_TTL_SECONDS = 300  # 5 minutes, matches records.URLTTL in asgipos-go


def new_storage_key(business_id: int) -> str:
    return f"b{business_id}.{uuid.uuid4()}"


def _sig(key: str, expires: int) -> str:
    message = f"{key}:{expires}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def sign_url(key: str, *, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> str:
    expires = int(time.time()) + ttl_seconds
    return f"/v1/files/{key}?expires={expires}&sig={_sig(key, expires)}"


def verify(key: str, expires: str, sig: str) -> bool:
    try:
        expires_int = int(expires)
    except (TypeError, ValueError):
        return False
    if expires_int < time.time():
        return False
    return hmac.compare_digest(_sig(key, expires_int), sig or "")


def path_for(key: str) -> str:
    return os.path.join(settings.STORAGE_DIR, key)


_IMAGE_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp", "image/tiff"}


def save(key: str, file) -> int:
    """Strips EXIF (including GPS) from images on upload (PRD 9: "EXIF
    (termasuk lokasi GPS) dibuang saat unggah"). Falls back to a verbatim
    byte copy for anything Pillow can't decode (non-images, or a corrupt
    image) rather than rejecting the upload.
    """
    path = path_for(key)
    os.makedirs(os.path.dirname(path), exist_ok=True)

    content_type = getattr(file, "content_type", "") or ""
    if content_type in _IMAGE_CONTENT_TYPES:
        stripped = _strip_exif(file)
        if stripped is not None:
            with open(path, "wb") as fh:
                fh.write(stripped)
            return len(stripped)

    size = 0
    with open(path, "wb") as fh:
        for chunk in file.chunks():
            size += len(chunk)
            fh.write(chunk)
    return size


def _strip_exif(file) -> bytes | None:
    try:
        from io import BytesIO

        from PIL import Image

        file.seek(0)
        image = Image.open(file)
        image.load()
        clean = Image.new(image.mode, image.size)
        clean.putdata(list(image.getdata()))
        buffer = BytesIO()
        clean.save(buffer, format=image.format)
        return buffer.getvalue()
    except Exception:  # noqa: BLE001 - never fail an upload over a stripping bug
        return None
