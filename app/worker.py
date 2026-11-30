"""Celery application: the API puts slow work on the queue, the worker runs it."""

from celery import Celery

from app.config import settings

celery_app = Celery("ilanuyum", broker=settings.broker_url)
celery_app.conf.update(
    # Mesaj, görev bittikten sonra onaylanır: worker görev ortasında ölürse
    # RabbitMQ mesajı başka bir worker'a yeniden verir.
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_serializer="json",
    accept_content=["json"],
)
