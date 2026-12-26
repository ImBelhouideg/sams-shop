import os
import time
import unittest
from decimal import Decimal

import psycopg
import redis
from psycopg.rows import dict_row

from cache import RedisCatalogCache
from init_db import initialize_database


DATABASE_URL = os.environ.get(
    "SAM_SHOP_TEST_DATABASE_URL",
    "postgresql://sams_shop_test:test-only-password@127.0.0.1:15432/sams_shop_test",
)
REDIS_URL = os.environ.get("SAM_SHOP_TEST_REDIS_URL", "redis://127.0.0.1:16379/15")


class BackingServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        initialize_database(DATABASE_URL)

    def setUp(self):
        with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute("TRUNCATE TABLE order_items, orders RESTART IDENTITY CASCADE")
        self.redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
        self.redis_client.flushdb()

    def test_postgresql_connectivity_and_product_retrieval(self):
        with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS count FROM products")
                self.assertEqual(cursor.fetchone()["count"], 6)

    def test_order_creation_and_exact_monetary_calculation(self):
        with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
            with connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT id, price FROM products WHERE name = %s", ("Canvas Tote Bag",))
                    product = cursor.fetchone()
                    cursor.execute(
                        "INSERT INTO orders (customer_name, customer_email, total, created_at) VALUES (%s, %s, %s, %s) RETURNING id",
                        ("Test", "test@example.test", Decimal("29.98"), "2026-12-26T00:00:00"),
                    )
                    order_id = cursor.fetchone()["id"]
                    cursor.execute(
                        "INSERT INTO order_items (order_id, product_id, product_name, quantity, unit_price) VALUES (%s, %s, %s, %s, %s)",
                        (order_id, product["id"], "Canvas Tote Bag", 2, product["price"]),
                    )
                    cursor.execute("SELECT SUM(quantity * unit_price) AS total FROM order_items WHERE order_id = %s", (order_id,))
                    self.assertEqual(cursor.fetchone()["total"], Decimal("29.98"))

    def test_transaction_rolls_back(self):
        with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
            try:
                with connection:
                    with connection.cursor() as cursor:
                        cursor.execute("INSERT INTO orders (customer_name, customer_email, total, created_at) VALUES (%s, %s, %s, %s)", ("Rollback", "rollback@example.test", Decimal("1.00"), "2026-12-26T00:00:00"))
                        raise RuntimeError("force rollback")
            except RuntimeError:
                pass
        with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS count FROM orders WHERE customer_name = %s", ("Rollback",))
                self.assertEqual(cursor.fetchone()["count"], 0)

    def test_foreign_key_integrity(self):
        with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                try:
                    cursor.execute(
                        "INSERT INTO order_items (order_id, product_id, product_name, quantity, unit_price) VALUES (%s, %s, %s, %s, %s)",
                        (999999, 999999, "invalid", 1, Decimal("1.00")),
                    )
                    connection.commit()
                    self.fail("Foreign key violation was not enforced")
                except psycopg.errors.ForeignKeyViolation:
                    connection.rollback()

    def test_redis_connectivity_cache_hit_miss_and_expiration(self):
        cache = RedisCatalogCache(REDIS_URL, 1, DATABASE_URL)
        self.assertTrue(cache.ping())
        self.assertIsNone(cache.get())
        cache.set([{"id": 1, "name": "cache-test", "price": "1.00"}])
        hit = cache.get()
        self.assertEqual(hit[0]["name"], "cache-test")
        time.sleep(1.2)
        self.assertIsNone(cache.get())

    def test_controlled_behavior_when_redis_is_unavailable(self):
        unavailable = RedisCatalogCache("redis://127.0.0.1:1/15", 1, DATABASE_URL)
        with self.assertRaises(redis.RedisError):
            unavailable.ping()


if __name__ == "__main__":
    unittest.main()
