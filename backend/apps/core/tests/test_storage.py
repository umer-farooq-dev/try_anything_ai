from datetime import UTC, datetime
from io import StringIO
from urllib.parse import parse_qs, urlparse

import boto3
import pytest
import requests
from django.core.management import call_command
from moto import mock_aws

from apps.core import storage


@pytest.fixture
def s3():
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        for purpose in storage.BUCKETS:
            client.create_bucket(Bucket=storage.bucket_name(purpose))
        yield client


def test_P1_T09_init_storage_is_idempotent_and_sets_rules():
    with mock_aws():
        call_command("init_storage", stdout=StringIO())
        call_command("init_storage", stdout=StringIO())
        client = boto3.client("s3", region_name="us-east-1")
        names = {b["Name"] for b in client.list_buckets()["Buckets"]}
        assert names == {storage.bucket_name(p) for p in storage.BUCKETS}
        rules = client.get_bucket_lifecycle_configuration(Bucket="test-private-uploads")["Rules"]
        assert {r["ID"]: r["Expiration"]["Days"] for r in rules} == {"expire": 90, "expire-short": 1}  # D-15: 24 h
        short = next(r for r in rules if r["ID"] == "expire-short")
        assert short["Filter"] == {"Tag": {"Key": "retention", "Value": "short"}}
        cors = client.get_bucket_cors(Bucket="test-private-uploads")["CORSRules"][0]
        assert (cors["AllowedMethods"], cors["AllowedOrigins"]) == (["PUT"], ["http://localhost:8017"])
        assert client.get_bucket_versioning(Bucket="test-public-assets")["Status"] == "Enabled"
        assert "s3:GetObject" in client.get_bucket_policy(Bucket="test-public-assets")["Policy"]


def _query(url):
    return parse_qs(urlparse(url).query)


def test_P1_T05_buckets_are_env_prefixed_and_closed_set():
    assert storage.bucket_name("private-uploads") == "test-private-uploads"
    with pytest.raises(ValueError):
        storage.bucket_name("anything-else")


def test_P1_T05_object_key_convention_has_no_personal_data():
    at = datetime(2026, 10, 1, tzinfo=UTC)
    assert storage.object_key("private-uploads", "upl_01J", ".jpg", at=at) == "test/private-uploads/2026/10/upl_01J.jpg"


def test_P1_T05_signed_get_expires_in_five_minutes_and_works(s3):
    key = storage.object_key("private-results", "res_1", "jpg")
    s3.put_object(Bucket="test-private-results", Key=key, Body=b"img")
    url = storage.signed_get("private-results", key)
    assert _query(url)["X-Amz-Expires"] == ["300"]
    assert requests.get(url, timeout=5).content == b"img"


def test_P1_T05_signed_put_is_bound_to_type_and_size(s3):
    key = storage.object_key("private-uploads", "upl_1", "jpg")
    signed = storage.signed_put("private-uploads", key, content_type="image/jpeg", content_length=3)
    query = _query(signed["url"])
    assert query["X-Amz-Expires"] == ["600"]
    assert {"content-length", "content-type"} <= set(query["X-Amz-SignedHeaders"][0].split(";"))
    assert signed["headers"] == {"Content-Type": "image/jpeg", "Content-Length": "3"}
    assert requests.put(signed["url"], data=b"abc", headers=signed["headers"], timeout=5).status_code == 200
    assert s3.get_object(Bucket="test-private-uploads", Key=key)["Body"].read() == b"abc"
