from apps.core.tasks import health_roundtrip
from config.celery import app


def test_P1_T04_all_adr007_queues_are_declared():
    names = {queue.name for queue in app.conf.task_queues}
    assert names == {"default", "notifications", "billing", "analytics", "ingestion", "assets", "gpu-vton", "gpu-3d"}
    assert app.conf.task_default_queue == "default"


def test_P1_T04_tasks_route_by_app_prefix():
    router = app.amqp.router
    assert router.route({}, "ingestion.sync_source")["queue"].name == "ingestion"
    assert router.route({}, "billing.process_payment_event")["queue"].name == "billing"
    assert router.route({}, "core.health_roundtrip")["queue"].name == "default"


def test_P1_T04_reliability_defaults_and_db_scheduler():
    assert app.conf.task_acks_late is True
    assert app.conf.worker_prefetch_multiplier == 1
    assert app.conf.beat_scheduler == "django_celery_beat.schedulers:DatabaseScheduler"


def test_P1_T04_example_task_is_registered_and_idempotent():
    assert "core.health_roundtrip" in app.tasks
    assert health_roundtrip.delay("n-1").get() == "n-1"
    assert health_roundtrip.delay("n-1").get() == "n-1"
