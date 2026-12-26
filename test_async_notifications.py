import os
import unittest

import psycopg
from psycopg.rows import dict_row

from init_db import initialize_database


DATABASE_URL = os.environ.get("SAM_SHOP_TEST_DATABASE_URL", "postgresql://sams_shop_test:test-only-password@127.0.0.1:15432/sams_shop_test")


class AsyncNotificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DATABASE_URL"] = DATABASE_URL
        os.environ["EMAIL_SIMULATION_DELAY"] = "0"
        initialize_database(DATABASE_URL)

    def setUp(self):
        with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
            with connection:
                with connection.cursor() as cursor:
                    cursor.execute("TRUNCATE TABLE outbox_events, notifications, order_items, orders RESTART IDENTITY CASCADE")

    def create_order_with_outbox(self):
        with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
            with connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """INSERT INTO orders (customer_name, customer_email, total, created_at, idempotency_key)
                           VALUES ('Async', 'async@example.test', 14.99, '2026-12-26T00:00:00', %s)
                           RETURNING id""",
                        ("a" * 64,),
                    )
                    order_id = cursor.fetchone()["id"]
                    notification_id = "b" * 64
                    event_id = "c" * 64
                    cursor.execute("INSERT INTO notifications (notification_id, order_id, status) VALUES (%s, %s, 'pending')", (notification_id, order_id))
                    cursor.execute("INSERT INTO outbox_events (event_id, notification_id, status) VALUES (%s, %s, 'pending')", (event_id, notification_id))
                    return notification_id

    def test_order_and_outbox_are_created(self):
        notification_id = self.create_order_with_outbox()
        with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS count FROM notifications WHERE notification_id = %s", (notification_id,))
                self.assertEqual(cursor.fetchone()["count"], 1)
                cursor.execute("SELECT COUNT(*) AS count FROM outbox_events WHERE notification_id = %s", (notification_id,))
                self.assertEqual(cursor.fetchone()["count"], 1)

    def test_duplicate_task_delivery_is_notification_idempotent(self):
        from tasks import send_order_confirmation

        notification_id = self.create_order_with_outbox()
        first = send_order_confirmation.run(notification_id)
        second = send_order_confirmation.run(notification_id)
        self.assertEqual(first["status"], "completed")
        self.assertTrue(second["duplicate"])
        with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS count, status FROM notifications WHERE notification_id = %s GROUP BY status", (notification_id,))
                row = cursor.fetchone()
                self.assertEqual(row["count"], 1)
                self.assertEqual(row["status"], "completed")

    def test_broker_publication_marks_outbox_status(self):
        from dispatcher import claim_next_event, publish_event

        notification_id = self.create_order_with_outbox()
        os.environ["CELERY_BROKER_URL"] = "redis://127.0.0.1:16379/1"
        broker_reachable = publish_event(DATABASE_URL, "test-dispatcher")
        self.assertTrue(broker_reachable)
        with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT status FROM outbox_events WHERE notification_id = %s", (notification_id,))
                self.assertEqual(cursor.fetchone()["status"], "published")


if __name__ == "__main__":
    unittest.main()
