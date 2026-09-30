import pytest
from django.db import connection, models
from django.test.utils import isolate_apps
from rest_framework.response import Response

from apps.core.enums import ActorType, SubjectType
from apps.core.exceptions import DomainError, IdempotencyKeyReused, ImmutableRecordError, InvalidStateTransition
from apps.core.idempotency import hash_request, run_idempotent
from apps.core.locks import lock
from apps.core.models import PUBLIC_ID_RE, AuditEvent, BaseModel, PublicIdMixin, new_public_id
from apps.core.services import ip_prefix, record_audit, redact
from apps.core.state import StateMachine
from apps.core.subjects import Subject


@pytest.fixture
def widget_model(transactional_db):
    """A throwaway exposed model with a status, created only for these tests."""
    with isolate_apps("apps.core"):

        class Widget(PublicIdMixin, BaseModel):
            PUBLIC_ID_PREFIX = "wdg"
            status = models.CharField(max_length=10, default="DRAFT")

            class Meta:
                app_label = "core"

        with connection.schema_editor() as editor:
            editor.create_model(Widget)
        yield Widget
        with connection.schema_editor() as editor:
            editor.delete_model(Widget)


def test_P1_T03_public_id_matches_prefixed_ulid(widget_model):
    widget = widget_model.objects.create()
    assert PUBLIC_ID_RE.fullmatch(widget.public_id)
    assert widget.public_id.startswith("wdg_")
    assert PUBLIC_ID_RE.fullmatch(new_public_id("usr"))
    assert new_public_id("usr") != new_public_id("usr")


@pytest.mark.django_db
def test_P1_T03_audit_event_is_append_only():
    event = record_audit(action="plan.published", target_type="subscriptions.plan", target_public_id="pln_x")
    assert event.actor_type == ActorType.SYSTEM
    with pytest.raises(ImmutableRecordError):
        event.save()
    with pytest.raises(ImmutableRecordError):
        event.delete()
    with pytest.raises(ImmutableRecordError):
        AuditEvent.objects.update(action="x")
    with pytest.raises(ImmutableRecordError):
        AuditEvent.objects.all().delete()


def test_P1_T03_audit_redacts_sensitive_keys_and_truncates_ips():
    assert redact({"email": "a@b.c", "profile": {"api_token": "t", "name": "Ali"}, "rows": [{"password": "p"}]}) == {
        "email": "[REDACTED]",
        "profile": {"api_token": "[REDACTED]", "name": "Ali"},
        "rows": [{"password": "[REDACTED]"}],
    }
    assert ip_prefix("203.0.113.77") == "203.0.113.0/24"
    assert ip_prefix("2001:db8:abcd:12::1") == "2001:db8:abcd::/48"
    assert ip_prefix("not-an-ip") is None


def test_P1_T03_state_machine_allows_listed_transitions_and_audits(widget_model):
    machine = StateMachine({"DRAFT": {"PUBLISHED"}, "PUBLISHED": {"ARCHIVED"}}, action_prefix="widget")
    widget = widget_model.objects.create()
    machine.transition(widget, "PUBLISHED", reason="ready")
    widget.refresh_from_db()
    assert widget.status == "PUBLISHED"
    event = AuditEvent.objects.get(action="widget.published")
    assert event.target_public_id == widget.public_id
    assert event.before == {"status": "DRAFT"}
    with pytest.raises(InvalidStateTransition) as raised:
        machine.transition(widget, "DRAFT")
    assert raised.value.status == 400
    widget.refresh_from_db()
    assert widget.status == "PUBLISHED"


def test_P1_T03_unknown_error_code_is_rejected():
    with pytest.raises(ValueError):
        DomainError("MADE_UP_CODE")


def test_P1_T03_lock_is_exclusive_until_released():
    with lock("source:1") as first:
        assert first is True
        with lock("source:1") as second:
            assert second is False
    with lock("source:1") as again:
        assert again is True


@pytest.mark.django_db
def test_P1_T03_idempotent_call_runs_once_and_rejects_changed_body():
    subject = Subject(SubjectType.USER, 7)
    calls = []

    def create():
        calls.append(1)
        return Response({"id": "job_1"}, status=202)

    body_hash = hash_request({"upload": "upl_1", "variant": "var_1"})
    first = run_idempotent(scope="tryon.job.create", subject=subject, key="k1", request_hash=body_hash, fn=create)
    replay = run_idempotent(scope="tryon.job.create", subject=subject, key="k1", request_hash=body_hash, fn=create)
    assert calls == [1]
    assert (replay.status_code, replay.data) == (first.status_code, first.data)
    assert replay["Idempotent-Replayed"] == "true"
    with pytest.raises(IdempotencyKeyReused):
        run_idempotent(scope="tryon.job.create", subject=subject, key="k1", request_hash=hash_request({}), fn=create)


@pytest.mark.django_db
def test_P1_T03_failed_idempotent_call_can_be_retried():
    subject = Subject(SubjectType.GUEST, 3)

    def boom():
        raise DomainError("QUOTA_EXCEEDED")

    with pytest.raises(DomainError):
        run_idempotent(scope="s", subject=subject, key="k", request_hash="h", fn=boom)
    ok = run_idempotent(scope="s", subject=subject, key="k", request_hash="h", fn=lambda: Response({}, status=201))
    assert ok.status_code == 201
