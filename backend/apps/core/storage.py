"""Object storage per ADR-008: five buckets, env-prefixed names, short-lived signed URLs."""

from datetime import datetime

import boto3
from botocore.config import Config
from django.conf import settings
from django.utils import timezone

BUCKETS = ("public-assets", "private-uploads", "private-results", "ingestion-raw", "exports")
SIGNED_GET_TTL = 5 * 60
SIGNED_PUT_TTL = 10 * 60


def bucket_name(purpose: str) -> str:
    if purpose not in BUCKETS:
        raise ValueError(f"Unknown bucket purpose {purpose!r}")
    return f"{settings.STORAGE_BUCKET_PREFIX}-{purpose}"


def object_key(purpose: str, public_id: str, ext: str, *, at: datetime | None = None) -> str:
    """`{env}/{purpose}/{yyyy}/{mm}/{public_id}.{ext}` — never emails or names in keys."""
    at = at or timezone.now()
    return f"{settings.STORAGE_BUCKET_PREFIX}/{purpose}/{at:%Y}/{at:%m}/{public_id}.{ext.lstrip('.')}"


def client(*, public: bool = False):
    """`public=True` signs URLs for the host browsers reach (e.g. localhost:9000 vs the in-network storage:9000)."""
    return boto3.client(
        "s3",
        endpoint_url=settings.STORAGE_PUBLIC_ENDPOINT_URL if public else settings.STORAGE_ENDPOINT_URL,
        aws_access_key_id=settings.STORAGE_ACCESS_KEY,
        aws_secret_access_key=settings.STORAGE_SECRET_KEY,
        region_name=settings.STORAGE_REGION,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}, connect_timeout=2, read_timeout=5),
    )


def signed_get(purpose: str, key: str) -> str:
    return client(public=True).generate_presigned_url(
        "get_object", Params={"Bucket": bucket_name(purpose), "Key": key}, ExpiresIn=SIGNED_GET_TTL
    )


def signed_put(purpose: str, key: str, *, content_type: str, content_length: int) -> dict:
    """Presigned PUT bound to exact type and size; callers validate the size limit before signing."""
    url = client(public=True).generate_presigned_url(
        "put_object",
        Params={
            "Bucket": bucket_name(purpose),
            "Key": key,
            "ContentType": content_type,
            "ContentLength": content_length,
        },
        ExpiresIn=SIGNED_PUT_TTL,
    )
    return {"url": url, "headers": {"Content-Type": content_type, "Content-Length": str(content_length)}}


def public_url(key: str) -> str:
    """Published objects in `public-assets` are served via the CDN."""
    return f"{settings.CDN_BASE_URL.rstrip('/')}/{bucket_name('public-assets')}/{key}"
