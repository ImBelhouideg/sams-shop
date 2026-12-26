import os
import unittest
from unittest.mock import patch

from config import load_config

os.environ["APP_ENV"] = "test"
os.environ["SECRET_KEY"] = "test-only-secret-key-with-enough-length"
os.environ["PORT"] = "5000"
os.environ["DATABASE_URL"] = "postgresql://sams_shop_test:test-only-password@127.0.0.1:15432/sams_shop_test"
os.environ["REDIS_URL"] = "redis://127.0.0.1:16379/15"
os.environ["CACHE_TTL"] = "60"
os.environ["LOG_LEVEL"] = "INFO"
os.environ["CELERY_BROKER_URL"] = "redis://127.0.0.1:16379/1"
os.environ["CELERY_WORKER_CONCURRENCY"] = "2"
os.environ["CELERY_TASK_MAX_RETRIES"] = "3"
os.environ["CELERY_TASK_RETRY_DELAY"] = "1"
os.environ["CELERY_VISIBILITY_TIMEOUT"] = "300"
os.environ["EMAIL_SIMULATION_DELAY"] = "5"

import app as shop
import psycopg
from psycopg.rows import dict_row
from init_db import initialize_database


class ShopFunctionalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        initialize_database(shop.DATABASE_URL)

    def setUp(self):
        with psycopg.connect(shop.DATABASE_URL, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute("TRUNCATE TABLE order_items, orders RESTART IDENTITY CASCADE")
        shop.STATE_STORE.client.flushdb()
        self.client = shop.app.test_client()

    def test_customer_can_add_update_and_remove_cart_items(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.get_data(as_text=True).count('class="product-card"'), 6)

        self.assertEqual(self.client.post("/cart/add/1").status_code, 302)
        self.assertEqual(self.client.post("/cart/add/1").status_code, 302)
        response = self.client.get("/cart")
        self.assertIn("$29.98", response.get_data(as_text=True))

        self.client.post("/cart/update", data={"quantity_1": "3"})
        response = self.client.get("/cart")
        self.assertIn("$44.97", response.get_data(as_text=True))

        self.client.post("/cart/remove/1")
        self.assertIn("Your cart is taking a little break", self.client.get("/cart").get_data(as_text=True))

    def test_checkout_saves_order_and_shows_confirmation(self):
        self.client.post("/cart/add/2")
        response = self.client.post(
            "/checkout",
            data={"customer_name": "Taylor", "customer_email": "taylor@example.test"},
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Your order is in!", response.get_data(as_text=True))
        with psycopg.connect(shop.DATABASE_URL, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS count FROM orders")
                order_count = cursor.fetchone()["count"]
                cursor.execute("SELECT COUNT(*) AS count FROM order_items")
                item_count = cursor.fetchone()["count"]
                cursor.execute("SELECT COUNT(*) AS count FROM notifications")
                notification_count = cursor.fetchone()["count"]
                cursor.execute("SELECT COUNT(*) AS count FROM outbox_events")
                outbox_count = cursor.fetchone()["count"]
        self.assertEqual(order_count, 1)
        self.assertEqual(item_count, 1)
        self.assertEqual(notification_count, 1)
        self.assertEqual(outbox_count, 1)

    def test_checkout_rejects_empty_cart(self):
        response = self.client.post(
            "/checkout",
            data={"customer_name": "Taylor", "customer_email": "taylor@example.test"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Your cart is empty", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
