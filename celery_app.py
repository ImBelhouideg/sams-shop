import os

from celery import Celery, signals
from events import configure, emit


BROKER_URL = os.environ.get("CELERY_BROKER_URL") or os.environ.get("REDIS_URL")
if not BROKER_URL:
    raise RuntimeError("CELERY_BROKER_URL or REDIS_URL is required")

visibility_timeout = int(os.environ.get("CELERY_VISIBILITY_TIMEOUT", "300"))

celery_app = Celery("sams_shop", broker=BROKER_URL)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue="sams-shop-notifications",
    broker_transport_options={
        "visibility_timeout": visibility_timeout,
        "priority_steps": [0, 3, 6, 9],
        # Kombu 5.7.0 otherwise skips nine of every ten periodic Redis sweeps.
        "unacked_restore_interval": 10,
        "unacked_restore_throttle": 1,
    },
    broker_connection_timeout=5,
    broker_connection_retry=True,
    broker_connection_max_retries=10,
    task_track_started=True,
    task_serializer="json",
    accept_content=["json"],
    result_backend=None,
)


@signals.setup_logging.connect
def setup_worker_logging(**kwargs):
    configure("worker")


@signals.worker_ready.connect
def started(**kwargs):
    emit("process_started")


@signals.worker_shutdown.connect
def stopped(**kwargs):
    emit("process_stopped")
