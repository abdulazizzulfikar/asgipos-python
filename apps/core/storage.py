"""Private file storage behind a small driver interface — PRD 9 ("Object
storage privat, akses lewat signed URL berumur pendek") and README
"Private file storage". Two drivers, picked by `STORAGE_DRIVER`:

- `local` (default): files under `STORAGE_DIR`, URLs signed with
  `SECRET_KEY` and served by `GET /v1/files/{key}`.
- `s3`: any S3-compatible store (`STORAGE_S3_*` settings). URLs are
  presigned GETs checked by the object store itself, so `/v1/files/{key}`
  answers 404 in this mode — there's nothing for it to serve.

Callers use the module-level functions (`save`, `sign_url`, `delete`,
`new_storage_key`), not the driver classes directly, so switching drivers
is a settings change, not a code change.
"""

import hashlib
import hmac
import os
import time
import uuid
from io import BytesIO

from django.conf import settings

DEFAULT_TTL_SECONDS = 300  # 5 minutes, matches records.URLTTL in asgipos-go

_IMAGE_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp", "image/tiff"}


def new_storage_key(business_id: int) -> str:
    return f"b{business_id}.{uuid.uuid4()}"


def _strip_exif(file) -> bytes | None:
    """Re-encodes an image without its metadata (PRD 9: "EXIF termasuk
    lokasi GPS dibuang saat unggah"). Returns None (caller falls back to a
    verbatim copy) for anything Pillow can't decode, rather than failing
    the upload outright.
    """
    try:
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


def _prepare_bytes(file) -> bytes:
    content_type = getattr(file, "content_type", "") or ""
    if content_type in _IMAGE_CONTENT_TYPES:
        stripped = _strip_exif(file)
        if stripped is not None:
            return stripped
    file.seek(0)
    return file.read()


class LocalStorage:
    """Files on disk under `STORAGE_DIR`; URLs are this project's own
    HMAC-signed `/v1/files/{key}` links (apps.core.views.serve_file).
    """

    def path_for(self, key: str) -> str:
        return os.path.join(settings.STORAGE_DIR, key)

    def save(self, key: str, file) -> int:
        data = _prepare_bytes(file)
        path = self.path_for(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
        return len(data)

    def delete(self, key: str) -> None:
        try:
            os.remove(self.path_for(key))
        except FileNotFoundError:
            pass

    def _sig(self, key: str, expires: int) -> str:
        message = f"{key}:{expires}".encode()
        return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()

    def sign_url(self, key: str, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> str:
        expires = int(time.time()) + ttl_seconds
        return f"/v1/files/{key}?expires={expires}&sig={self._sig(key, expires)}"

    def verify(self, key: str, expires, sig) -> bool:
        try:
            expires_int = int(expires)
        except (TypeError, ValueError):
            return False
        if expires_int < time.time():
            return False
        return hmac.compare_digest(self._sig(key, expires_int), sig or "")


class S3Storage:
    """Any S3-compatible object store. `STORAGE_S3_PATH_STYLE=true` for
    MinIO/R2-style endpoints; `STORAGE_S3_ENDPOINT` blank means real AWS.
    """

    def __init__(self):
        import boto3
        from botocore.config import Config

        self._bucket = settings.STORAGE_S3_BUCKET
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.STORAGE_S3_ENDPOINT or None,
            region_name=settings.STORAGE_S3_REGION or None,
            aws_access_key_id=settings.STORAGE_S3_ACCESS_KEY or None,
            aws_secret_access_key=settings.STORAGE_S3_SECRET_KEY or None,
            config=Config(
                s3={"addressing_style": "path" if settings.STORAGE_S3_PATH_STYLE else "auto"}
            ),
        )

    def save(self, key: str, file) -> int:
        data = _prepare_bytes(file)
        self._client.put_object(Bucket=self._bucket, Key=key, Body=data)
        return len(data)

    def delete(self, key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=key)

    def sign_url(self, key: str, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> str:
        return self._client.generate_presigned_url(
            "get_object", Params={"Bucket": self._bucket, "Key": key}, ExpiresIn=ttl_seconds,
        )


def _driver():
    if settings.STORAGE_DRIVER == "s3":
        return S3Storage()
    return LocalStorage()


def save(key: str, file) -> int:
    return _driver().save(key, file)


def sign_url(key: str, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> str:
    return _driver().sign_url(key, ttl_seconds)


def delete(key: str) -> None:
    return _driver().delete(key)


def verify(key: str, expires, sig) -> bool:
    """Local-driver-only (the signature IS the access check for that
    driver); an S3 presigned URL is verified by the object store itself,
    so this is never called when `STORAGE_DRIVER=s3` — `serve_file`
    doesn't route there in the first place (see apps.core.views).
    """
    driver = _driver()
    if not isinstance(driver, LocalStorage):
        return False
    return driver.verify(key, expires, sig)


def path_for(key: str) -> str:
    """Local-driver-only; raises if called under the s3 driver (a caller
    doing direct filesystem access on S3-backed storage is a bug, not a
    recoverable case)."""
    driver = _driver()
    if not isinstance(driver, LocalStorage):
        raise RuntimeError("path_for() is only valid with STORAGE_DRIVER=local")
    return driver.path_for(key)
