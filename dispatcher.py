from events import configure, emit
import os
import signal
import time
import uuid

import psycopg

from celery_app import celery_app


running = True


def stop_dispatcher(signum, frame):
    global running
    running = False


signal.signal(signal.SIGTERM, stop_dispatcher)
signal.signal(signal.SIGINT, stop_dispatcher)


def claim_next_event(database_url, dispatcher_id):
    with psycopg.connect(database_url, connect_timeout=2) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT event_id, notification_id, correlation_id, attempts
                   FROM outbox_events
                   WHERE status = 'pending' OR (status = 'publishing' AND leased_until < NOW())
                   ORDER BY created_at
                   FOR UPDATE SKIP LOCKED
                   LIMIT 1"""
            )
            event = cursor.fetchone()
            if not event:
                return None
            cursor.execute(
                """UPDATE outbox_events
                   SET status = 'publishing', dispatcher_id = %s,
                       leased_until = NOW() + INTERVAL '60 seconds', attempts = attempts + 1,
                       updated_at = NOW()
                   WHERE event_id = %s""",
                (dispatcher_id, event[0]),
            )
            return event


def publish_event(database_url, dispatcher_id):
    event = claim_next_event(database_url, dispatcher_id)
    if not event:
        return False
    event_id, notification_id, correlation, attempts = event
    metadata = dict(notification_id=notification_id, correlation_id=correlation,
                    task_id=f"notification-{notification_id}", attempt=attempts + 1)
    if attempts:
        emit("publication_retry", **metadata)
    try:
        celery_app.send_task(
            "sams_shop.send_order_confirmation",
            args=[notification_id],
            headers={"shop_correlation": correlation},
            task_id=f"notification-{notification_id}",
            queue="sams-shop-notifications",
        )
        with psycopg.connect(database_url, connect_timeout=2) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE outbox_events
                       SET status = 'published', published_at = NOW(), leased_until = NULL,
                           dispatcher_id = NULL, updated_at = NOW()
                       WHERE event_id = %s""",
                    (event_id,),
                )
        emit("outbox_published", **metadata)
        return True
    except Exception as exc:
        emit("publication_failed", level="ERROR", error_type=type(exc).__name__, **metadata)
        with psycopg.connect(database_url, connect_timeout=2) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE outbox_events
                       SET status = 'pending', leased_until = NULL, dispatcher_id = NULL,
                           updated_at = NOW()
                       WHERE event_id = %s""",
                    (event_id,),
                )
        return False


def main():
    configure("dispatcher")
    emit("process_started")
    database_url = os.environ["DATABASE_URL"]
    dispatcher_id = uuid.uuid4().hex
    poll_seconds = int(os.environ.get("DISPATCHER_POLL_SECONDS", "1"))
    while running:
        try:
            publish_event(database_url, dispatcher_id)
        except Exception as exc:
            emit("dispatcher_failed", level="ERROR", error_type=type(exc).__name__)
        time.sleep(poll_seconds)
    emit("process_stopped")


if __name__ == "__main__":
    main()
