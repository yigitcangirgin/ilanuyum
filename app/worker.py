"""Celery application: the API puts slow work on the queue, the worker runs it."""

from celery import Celery

from app.config import settings

celery_app = Celery("ilanuyum", broker=settings.broker_url, include=["app.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_serializer="json",
    accept_content=["json"],
    task_always_eager=settings.task_always_eager,
)
