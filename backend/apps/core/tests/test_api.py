import pytest
from rest_framework.test import APIClient

from apps.core.services import record_audit

pytestmark = [pytest.mark.django_db, pytest.mark.urls("apps.core.tests.urls")]


@pytest.fixture
def client():
    return APIClient(raise_request_exception=False)


def test_P1_T03_request_without_id_gets_one_and_valid_id_is_echoed(client):
    generated = client.get("/api/v1/test/private")
    assert len(generated["X-Request-ID"]) == 32
    assert generated["X-API-Version"] == "1"
    echoed = client.get("/api/v1/test/private", HTTP_X_REQUEST_ID="abc12345-trace")
    assert echoed["X-Request-ID"] == "abc12345-trace"
    unsafe = client.get("/api/v1/test/private", HTTP_X_REQUEST_ID="<script>")
    assert unsafe["X-Request-ID"] != "<script>"


def test_P1_T03_domain_exception_matches_error_envelope_with_trace_id(client):
    response = client.get("/api/v1/test/domain-error", HTTP_X_REQUEST_ID="trace-0001")
    assert response.status_code == 429
    assert response.json() == {
        "error": {
            "code": "QUOTA_EXCEEDED",
            "message": "Quota exceeded.",
            "fields": {},
            "retryable": False,
            "trace_id": "trace-0001",
            "details": {"feature": "TRYON_LIVE"},
        }
    }
    assert response["Cache-Control"] == "no-store"


def test_P1_T03_unhandled_exception_is_generic_internal_error(client):
    response = client.get("/api/v1/test/crash")
    body = response.json()["error"]
    assert response.status_code == 500
    assert body["code"] == "INTERNAL_ERROR"
    assert body["retryable"] is True
    assert "secret" not in response.content.decode()


def test_P1_T03_unauthenticated_is_401_not_403(client):
    response = client.get("/api/v1/test/private")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"


def test_P1_T03_validation_error_lists_fields(client):
    response = client.post("/api/v1/test/validate", {"email": "nope"}, format="json")
    error = response.json()["error"]
    assert response.status_code == 400
    assert error["code"] == "VALIDATION_ERROR"
    assert "email" in error["fields"]


def test_P1_T03_unrouted_api_path_and_wrong_method_use_envelope(client):
    missing = client.get("/api/v1/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"
    wrong = client.delete("/api/v1/test/domain-error")
    assert wrong.status_code == 405
    assert wrong.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_P1_T03_cursor_pagination_shape(client):
    for i in range(3):
        record_audit(action=f"test.{i}", target_type="core.test")
    first = client.get("/api/v1/test/audit?limit=2").json()
    assert [r["action"] for r in first["results"]] == ["test.2", "test.1"]
    assert first["has_more"] is True
    second = client.get(f"/api/v1/test/audit?limit=2&cursor={first['next_cursor']}").json()
    assert [r["action"] for r in second["results"]] == ["test.0"]
    assert second == {"results": second["results"], "next_cursor": None, "has_more": False}
