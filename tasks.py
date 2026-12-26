from events import emit
import os
import time

import psycopg

from celery_app import celery_app


def get_database_url():
    return os.environ["DATABASE_URL"]


@celery_app.task(
    name="sams_shop.send_order_confirmation",
    bind=True,
    max_retries=int(os.environ.get("CELERY_TASK_MAX_RETRIES", "3")),
    soft_time_limit=20,
    time_limit=25,
)
def send_order_confirmation(self, notification_id):
    """Simulate a notification and update durable PostgreSQL state idempotently."""
    if not notification_id:
        raise ValueError("notification_id is required")

    metadata = dict(notification_id=notification_id, task_id=self.request.id,
                    correlation_id=(self.request.headers or {}).get("shop_correlation"))
    emit("notification_started", **metadata)
    started = time.monotonic()
    delay = int(os.environ.get("EMAIL_SIMULATION_DELAY", "5"))

    try:
        with psycopg.connect(get_database_url(), connect_timeout=2) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT status FROM notifications WHERE notification_id = %s",
                    (notification_id,),
                )
                row = cursor.fetchone()
                if not row:
                    raise LookupError("Notification record not found")
                if row[0] == "completed":
                    emit("duplicate_notification", **metadata)
                    return {"notification_id": notification_id, "status": "completed", "duplicate": True}
                cursor.execute(
                    """UPDATE notifications
                       SET status = 'processing', attempts = attempts + 1,
                           updated_at = NOW(), started_at = COALESCE(started_at, NOW())
                       WHERE notification_id = %s""",
                    (notification_id,),
                )

        time.sleep(delay)

        with psycopg.connect(get_database_url(), connect_timeout=2) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE notifications
                       SET status = 'completed', updated_at = NOW(), completed_at = NOW()
                       WHERE notification_id = %s AND status <> 'completed'""",
                    (notification_id,),
                )
        emit("notification_completed", duration_ms=round((time.monotonic()-started)*1000), **metadata)
        return {"notification_id": notification_id, "status": "completed", "duplicate": False}

    except Exception as exc:
        emit("notification_retry", level="WARNING", error_type=type(exc).__name__, **metadata)
        retry_delay = int(os.environ.get("CELERY_TASK_RETRY_DELAY", "5"))
        try:
            with psycopg.connect(get_database_url(), connect_timeout=2) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """UPDATE notifications
                           SET status = 'retrying', updated_at = NOW(), error = %s
                           WHERE notification_id = %s""",
                        (type(exc).__name__, notification_id),
                    )
        except psycopg.Error:
            pass
        raise self.retry(exc=RuntimeError(type(exc).__name__), countdown=retry_delay, headers=self.request.headers)
