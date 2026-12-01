"""Celery app configuration."""

from app.config import settings
from app.worker import celery_app


def test_celery_runs_eagerly_in_tests() -> None:
    assert celery_app.conf.task_always_eager is True
    assert celery_app.conf.task_eager_propagates is False


def test_celery_uses_configured_broker() -> None:
    assert celery_app.conf.broker_url == settings.broker_url


def test_celery_acks_late_for_reliability() -> None:
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.worker_prefetch_multiplier == 1


def test_task_is_requeued_if_the_worker_dies() -> None:
    assert celery_app.conf.task_reject_on_worker_lost is True
