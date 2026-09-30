import json
import logging

import pytest
import structlog
from rest_framework.test import APIClient
from waffle.models import Switch

from apps.core import health

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def all_probes_ok(monkeypatch):
    monkeypatch.setattr(health, "PROBES", {name: (lambda: None) for name in health.PROBES})


def test_P1_T06_liveness_is_always_ok(client):
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_P1_T06_ready_is_200_when_all_dependencies_answer(client, all_probes_ok):
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json()["checks"] == {"database": "ok", "cache": "ok", "broker": "ok", "storage": "ok"}


def test_P1_T06_ready_is_503_when_redis_is_down(client, all_probes_ok, monkeypatch):
    def redis_down():
        raise ConnectionError("redis refused")

    monkeypatch.setitem(health.PROBES, "broker", redis_down)
    monkeypatch.setitem(health.PROBES, "cache", redis_down)
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["broker"] == "unavailable"
    assert "refused" not in response.content.decode()


def test_P1_T06_meta_reports_public_features_from_switches(client, django_capture_on_commit_callbacks):
    body = client.get("/api/v1/meta").json()
    assert body["api_version"] == "1"
    assert body["features"]["vton_enabled"] is False
    assert "asset_factory_enabled" not in body["features"]
    switch = Switch.objects.get(name="vton_enabled")
    switch.active = True
    with django_capture_on_commit_callbacks(execute=True):  # waffle flushes its cache on commit
        switch.save()
    assert client.get("/api/v1/meta").json()["features"]["vton_enabled"] is True


def test_P1_T06_all_docs_feature_flags_are_seeded_off():
    names = set(Switch.objects.values_list("name", flat=True))
    assert {"vton_enabled", "maintenance_mode", "auto_translate", "guest_captcha"} <= names
    assert not Switch.objects.filter(active=True).exists()


def _rendered(caplog, event):
    """Render captured records through the real JSON formatter configured in settings.LOGGING."""
    formatter = logging.getLogger().handlers[0].formatter
    assert formatter is not None
    records = [r for r in caplog.records if isinstance(r.msg, dict) and r.msg.get("event") == event]
    return [json.loads(formatter.format(r)) for r in records]


def test_P1_T06_logs_redact_secrets_and_hash_emails(caplog):
    structlog.get_logger("test").info("user.login", email="Ali@Example.com", password="hunter2", api_token="t")
    line = _rendered(caplog, "user.login")[-1]
    assert line["password"] == "[REDACTED]"
    assert line["api_token"] == "[REDACTED]"
    assert line["email"].startswith("sha256:")
    assert "Ali@Example.com" not in json.dumps(line)
    assert {"ts", "level", "msg"} <= line.keys()


def test_P1_T06_request_log_carries_the_response_request_id(client, caplog):
    response = client.get("/api/v1/health/live")
    entries = _rendered(caplog, "http.request")
    assert entries[-1]["request_id"] == response["X-Request-ID"]
    assert entries[-1]["status"] == 200
    assert entries[-1]["route"] == "api/v1/health/live"


def test_P1_T06_prometheus_metrics_are_exposed(client):
    response = client.get("/metrics")
    assert response.status_code == 200
    assert b"django_http_requests" in response.content
