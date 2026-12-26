import os
import time
import unittest

from state_store import RedisStateStore, RedisStateError


REDIS_URL = os.environ.get("SAM_SHOP_TEST_REDIS_URL", "redis://127.0.0.1:16379/14")


class RedisStateStoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = RedisStateStore(REDIS_URL, session_ttl=2, cart_ttl=2)
        cls.store.client.flushdb()

    def setUp(self):
        self.store.client.flushdb()

    def test_session_creation_and_retrieval_across_instances(self):
        session_id = self.store.new_session()
        second = RedisStateStore(REDIS_URL, 2, 2)
        self.assertEqual(second.ensure_session(session_id), session_id)

    def test_invalid_session_cookie_is_replaced(self):
        session_id = self.store.ensure_session("invalid-cookie")
        self.assertTrue(self.store.is_valid_id(session_id))

    def test_cart_retrieval_across_instances_and_atomic_increment(self):
        session_id = self.store.new_session()
        other = RedisStateStore(REDIS_URL, 2, 2)
        other.cart_increment(session_id, 7, 1)
        other.cart_increment(session_id, 7, 1)
        self.assertEqual(self.store.get_cart(session_id)["7"], 2)

    def test_atomic_quantity_limit(self):
        session_id = self.store.new_session()
        for _ in range(120):
            self.store.cart_increment(session_id, 3, 1)
        self.assertEqual(self.store.get_cart(session_id)["3"], 99)

    def test_cart_and_session_expiration(self):
        session_id = self.store.new_session()
        self.store.cart_increment(session_id, 1, 1)
        time.sleep(2.2)
        self.assertFalse(self.store.client.exists(self.store.session_prefix + session_id))
        self.assertFalse(self.store.client.exists(self.store.cart_prefix + session_id))

    def test_cart_update_validation(self):
        session_id = self.store.new_session()
        self.store.cart_set(session_id, 4, 150)
        self.assertEqual(self.store.get_cart(session_id)["4"], 99)
        self.store.cart_set(session_id, 4, 0)
        self.assertEqual(self.store.get_cart(session_id), {})

    def test_redis_unavailable_is_explicit(self):
        unavailable = RedisStateStore("redis://127.0.0.1:1/14", 2, 2)
        with self.assertRaises(RedisStateError):
            unavailable.new_session()


if __name__ == "__main__":
    unittest.main()
