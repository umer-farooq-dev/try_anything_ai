"""Creates the ADR-008 buckets with their policies and lifecycle rules. Idempotent (compose `storage-init`)."""

import json

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.core import storage

EXPIRE_DAYS = {"private-uploads": 90, "private-results": 30, "ingestion-raw": 30, "exports": 7}
# D-15: shopper photos 24 h. Photos kept for reuse (PHOTO_REUSE consent) live longer, so the 24 h backstop applies
# to objects tagged retention=short; the app's hourly expiry (tryon.expire_vton) deletes everything on time anyway.
SHORT = {"private-uploads": 1}


class Command(BaseCommand):
    help = "Create the storage buckets, public-read + versioning on public-assets, and expiry lifecycle rules."

    def handle(self, *args, **options):
        s3 = storage.client()
        existing = {bucket["Name"] for bucket in s3.list_buckets().get("Buckets", [])}
        for purpose in storage.BUCKETS:
            bucket = storage.bucket_name(purpose)
            if bucket not in existing:
                s3.create_bucket(Bucket=bucket)
            if purpose in EXPIRE_DAYS:
                rules = [
                    {
                        "ID": "expire",
                        "Status": "Enabled",
                        "Filter": {"Prefix": ""},
                        "Expiration": {"Days": EXPIRE_DAYS[purpose]},
                    }
                ]
                if purpose in SHORT:
                    rules.append(
                        {
                            "ID": "expire-short",
                            "Status": "Enabled",
                            "Filter": {"Tag": {"Key": "retention", "Value": "short"}},
                            "Expiration": {"Days": SHORT[purpose]},
                        }
                    )
                s3.put_bucket_lifecycle_configuration(Bucket=bucket, LifecycleConfiguration={"Rules": rules})
            self.stdout.write(f"bucket ready: {bucket}")
        public = storage.bucket_name("public-assets")
        s3.put_bucket_versioning(Bucket=public, VersioningConfiguration={"Status": "Enabled"})
        policy = {
            "Version": "2012-10-17",
            "Statement": [
                {"Effect": "Allow", "Principal": "*", "Action": "s3:GetObject", "Resource": f"arn:aws:s3:::{public}/*"}
            ],
        }
        s3.put_bucket_policy(Bucket=public, Policy=json.dumps(policy))
        # The website uploads shopper photos straight to private-uploads with a signed PUT (P8-T02).
        origins = settings.STORAGE_CORS_ORIGINS
        if origins:
            s3.put_bucket_cors(Bucket=storage.bucket_name("private-uploads"), CORSConfiguration={"CORSRules": [
                {"AllowedOrigins": origins, "AllowedMethods": ["PUT"], "AllowedHeaders": ["Content-Type"],
                 "MaxAgeSeconds": 3600}]})  # fmt: skip
