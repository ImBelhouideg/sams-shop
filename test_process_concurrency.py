import os
import unittest
from concurrent.futures import ThreadPoolExecutor

import psycopg
from psycopg.rows import dict_row

os.environ["APP_ENV"] = "test"
os.environ["SECRET_KEY"] = "test-only-secret-key-with-enough-length"
os.environ["PORT"] = "5000"
os.environ["DATABASE_URL"] = "postgresql://sams_shop_test:test-only-password@127.0.0.1:15432/sams_shop_test"
os.environ["REDIS_URL"] = "redis://127.0.0.1:16379/14"
os.environ["CACHE_TTL"] = "60"
os.environ["SESSION_TTL"] = "86400"
os.environ["CART_TTL"] = "604800"
os.environ["WEB_CONCURRENCY"] = "2"
os.environ["LOG_LEVEL"] = "INFO"
os.environ["CELERY_BROKER_URL"] = "redis://127.0.0.1:16379/1"
os.environ["CELERY_WORKER_CONCURRENCY"] = "2"
os.environ["CELERY_TASK_MAX_RETRIES"] = "3"
os.environ["CELERY_TASK_RETRY_DELAY"] = "1"
os.environ["CELERY_VISIBILITY_TIMEOUT"] = "300"
os.environ["EMAIL_SIMULATION_DELAY"] = "5"

import app as shop


class ProcessConcurrencyTests(unittest.TestCase):
    def setUp(self):
        shop.app.config["TESTING"] = True

    def test_liveness_does_not_require_backing_services(self):
        response = shop.app.test_client().get("/health/live")
        self.assertEqual(response.status_code, 200)

    def test_readiness_and_instance_header(self):
        client = shop.app.test_client()
        response = client.get("/health/ready")
        self.assertIn(response.status_code, (200, 503))
        catalog = client.get("/")
        self.assertIn("X-Instance-ID", catalog.headers)

    def test_checkout_idempotency_key_in_database(self):
        key = "a" * 64
        with psycopg.connect(shop.DATABASE_URL, row_factory=dict_row) as connection:
            with connection:
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM order_items")
                    cursor.execute("DELETE FROM orders")
                    cursor.execute(
                        """INSERT INTO orders (customer_name, customer_email, total, created_at, idempotency_key)
                           VALUES (%s, %s, %s, %s, %s)
                           ON CONFLICT (idempotency_key) DO NOTHING RETURNING id""",
                        ("Concurrent", "concurrent@example.test", "1.00", "2026-12-26T00:00:00", key),
                    )
                    first = cursor.fetchone()
                    cursor.execute(
                        """INSERT INTO orders (customer_name, customer_email, total, created_at, idempotency_key)
                           VALUES (%s, %s, %s, %s, %s)
                           ON CONFLICT (idempotency_key) DO NOTHING RETURNING id""",
                        ("Concurrent", "concurrent@example.test", "1.00", "2026-12-26T00:00:00", key),
                    )
                    second = cursor.fetchone()
        self.assertIsNotNone(first)
        self.assertIsNone(second)


if __name__ == "__main__":
    unittest.main()
