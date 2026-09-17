from io import StringIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from moto import mock_aws

from src.configuration.audit import AuditEvent
from src.configuration.models import FeatureFlag
from src.configuration.services import feature_enabled
from src.core.health import readiness


class OperationTests(TestCase):
    def test_audit_is_append_only_through_orm(self):
        event = AuditEvent.objects.create(action="test.created")
        with self.assertRaises(ValidationError):
            event.save()
        with self.assertRaises(ValidationError):
            event.delete()
        with self.assertRaises(ValidationError):
            AuditEvent.objects.filter(pk=event.pk).update(action="changed")
        with self.assertRaises(ValidationError):
            AuditEvent.objects.all().delete()
        with self.assertRaises(ValidationError):
            AuditEvent.objects.bulk_create(
                [AuditEvent(pk=event.pk, action="overwrite")],
                update_conflicts=True, update_fields=["action"], unique_fields=["id"],
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            AuditEvent(pk=event.pk, action="overwrite").save()

    def test_roles_are_idempotent_and_flags_fail_closed(self):
        call_command("seed_roles", stdout=StringIO())
        call_command("seed_roles", stdout=StringIO())
        self.assertEqual(Group.objects.filter(name="Support").count(), 1)
        self.assertEqual(Group.objects.get(name="Support").permissions.count(), 11)
        self.assertEqual(Group.objects.get(name="Product Admin").permissions.count(), 40)
        self.assertEqual(Group.objects.get(name="Billing Operator").permissions.count(), 7)
        self.assertGreater(Group.objects.get(name="Super Admin").permissions.count(), 20)
        self.assertFalse(feature_enabled("unpublished-feature"))
        FeatureFlag.objects.create(key="preview", enabled=True)
        self.assertTrue(feature_enabled("preview"))

    def test_readiness_reports_each_failure(self):
        with patch("src.core.health.probe_database", side_effect=RuntimeError), patch("src.core.health.probe_cache", side_effect=RuntimeError), patch("src.core.health.probe_storage", side_effect=RuntimeError):
            self.assertEqual(readiness(), {"database": "error", "cache": "error", "broker": "disabled", "storage": "error"})

    def test_eager_worker_is_not_misreported_as_real_roundtrip(self):
        with TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            with self.assertRaises(CommandError):
                call_command("check_services", "--roundtrip", stdout=StringIO())
            self.assertFalse(default_storage.exists("health/not-ours.txt"))

    @override_settings(USE_S3=True, S3_BUCKET_NAME="phase1-test", STORAGES={
        "default": {"BACKEND": "storages.backends.s3.S3Storage", "OPTIONS": {
            "bucket_name": "phase1-test", "access_key": "testing", "secret_key": "testing",
            "region_name": "us-east-1", "querystring_auth": True,
        }},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_s3_storage_roundtrip_and_private_url(self):
        with mock_aws():
            client = default_storage.connection.meta.client
            client.create_bucket(Bucket="phase1-test")
            key = default_storage.save("health/sample.txt", ContentFile(b"phase1"))
            with default_storage.open(key) as handle:
                self.assertEqual(handle.read(), b"phase1")
            self.assertIn("Signature=", default_storage.url(key))
            default_storage.delete(key)
            self.assertFalse(default_storage.exists(key))

    @override_settings(ENVIRONMENT="production")
    def test_local_provisioning_cannot_mutate_production(self):
        with self.assertRaises(CommandError):
            call_command("prepare_local_storage", stdout=StringIO())
