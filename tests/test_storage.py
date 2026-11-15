"""The `local` driver is already exercised end-to-end by tests/
test_records.py (upload -> strip EXIF -> download via the signed /v1/files
endpoint). This covers the `s3` driver against a mocked bucket (moto), and
that /v1/files/{key} correctly refuses to serve anything once
STORAGE_DRIVER=s3 (README: "answers 404 in this mode")."""

import io

import boto3
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from moto import mock_aws

from apps.core import storage

pytestmark = pytest.mark.django_db

S3_SETTINGS = dict(
    STORAGE_DRIVER="s3",
    STORAGE_S3_ENDPOINT="",
    STORAGE_S3_REGION="us-east-1",
    STORAGE_S3_BUCKET="test-bucket",
    STORAGE_S3_ACCESS_KEY="fake-key",
    STORAGE_S3_SECRET_KEY="fake-secret",
    STORAGE_S3_PATH_STYLE=False,
)


@pytest.fixture
def s3_bucket():
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="test-bucket")
        yield


def test_save_and_sign_url_round_trip(s3_bucket):
    with override_settings(**S3_SETTINGS):
        key = storage.new_storage_key(1)
        size = storage.save(key, SimpleUploadedFile("note.txt", b"hello s3", content_type="text/plain"))
        assert size == 8

        url = storage.sign_url(key)
        assert url.startswith("https://")
        assert "test-bucket" in url
        assert "Signature" in url  # SigV2 ("Signature=") or SigV4 ("X-Amz-Signature")


def test_delete_removes_the_object(s3_bucket):
    with override_settings(**S3_SETTINGS):
        key = storage.new_storage_key(1)
        storage.save(key, SimpleUploadedFile("note.txt", b"bye", content_type="text/plain"))
        storage.delete(key)

        client = boto3.client("s3", region_name="us-east-1")
        from botocore.exceptions import ClientError

        with pytest.raises(ClientError):
            client.head_object(Bucket="test-bucket", Key=key)


def test_files_endpoint_404s_under_the_s3_driver():
    with override_settings(STORAGE_DRIVER="s3"):
        resp = Client().get("/v1/files/whatever?expires=1&sig=x")
    assert resp.status_code == 404


def test_image_upload_still_strips_exif_before_reaching_s3(s3_bucket):
    import piexif
    from PIL import Image

    img = Image.new("RGB", (5, 5), color="red")
    exif_bytes = piexif.dump({"GPS": {piexif.GPSIFD.GPSLatitude: ((1, 1), (2, 1), (3, 1))}})
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif_bytes)

    with override_settings(**S3_SETTINGS):
        key = storage.new_storage_key(1)
        storage.save(key, SimpleUploadedFile("photo.jpg", buf.getvalue(), content_type="image/jpeg"))

        client = boto3.client("s3", region_name="us-east-1")
        body = client.get_object(Bucket="test-bucket", Key=key)["Body"].read()
        stripped = Image.open(io.BytesIO(body))
        assert not dict(stripped.getexif())
