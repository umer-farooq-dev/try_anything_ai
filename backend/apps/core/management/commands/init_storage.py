"""Creates the ADR-008 buckets with their policies and lifecycle rules. Idempotent (compose `storage-init`)."""

import json

from django.core.management.base import BaseCommand

from apps.core import storage

EXPIRE_DAYS = {"private-uploads": 1, "private-results": 30, "ingestion-raw": 30, "exports": 7}  # D-15: photos 24 h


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
                rule = {"ID": "expire", "Status": "Enabled", "Filter": {"Prefix": ""}}
                rule["Expiration"] = {"Days": EXPIRE_DAYS[purpose]}
                s3.put_bucket_lifecycle_configuration(Bucket=bucket, LifecycleConfiguration={"Rules": [rule]})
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
