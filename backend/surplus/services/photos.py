"""Vessel and delivery photos: a private S3 bucket on AWS, a local folder on a laptop."""
from __future__ import annotations

import base64
import os
import uuid
from pathlib import Path

from ..core.clock import now
from ..errors import BadRequest

PHOTO_BUCKET = os.environ.get("PHOTO_BUCKET", "")
MAX_PHOTO_BYTES = 4_500_000
TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def save(b64: str, kind: str, media_type: str = "image/jpeg") -> str:
    """Store one photo and return its key. Only JPEG, PNG and WebP are accepted."""
    if media_type not in TYPES:
        raise BadRequest("Please use a JPEG, PNG or WebP photo.")
    try:
        raw = base64.b64decode(b64, validate=True)
    except (ValueError, TypeError):
        raise BadRequest("The photo could not be read. Please try another photo.") from None
    if len(raw) > MAX_PHOTO_BYTES:
        raise BadRequest("Photo is too large. Please use a smaller photo (under 4 MB).")
    key = f"photos/{now().strftime('%Y-%m-%d')}/{kind}-{uuid.uuid4().hex[:10]}.{TYPES[media_type]}"
    if PHOTO_BUCKET:
        import boto3
        boto3.client("s3").put_object(Bucket=PHOTO_BUCKET, Key=key, Body=raw, ContentType=media_type)
    else:
        p = Path(os.environ.get("SURPLUS_LOCAL_PHOTOS", "local_photos")) / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
    return key
