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
    with psycopg.connect(database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT event_id, notification_id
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
    event_id, notification_id = event
    try:
        celery_app.send_task(
            "sams_shop.send_order_confirmation",
            args=[notification_id],
            task_id=f"notification-{notification_id}",
            queue="sams-shop-notifications",
        )
        with psycopg.connect(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE outbox_events
                       SET status = 'published', published_at = NOW(), leased_until = NULL,
                           dispatcher_id = NULL, updated_at = NOW()
                       WHERE event_id = %s""",
                    (event_id,),
                )
        return True
    except Exception:
        with psycopg.connect(database_url) as connection:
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
    database_url = os.environ["DATABASE_URL"]
    dispatcher_id = uuid.uuid4().hex
    poll_seconds = int(os.environ.get("DISPATCHER_POLL_SECONDS", "1"))
    while running:
        try:
            publish_event(database_url, dispatcher_id)
        except Exception:
            pass
        time.sleep(poll_seconds)


if __name__ == "__main__":
    main()
