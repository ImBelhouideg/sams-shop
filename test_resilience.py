import unittest
from pathlib import Path
from unittest.mock import patch

import psycopg

import test_app  # use the same isolated configuration as the application tests
import app
from cache import RedisCatalogCache
from celery_app import celery_app
from database import connect, transaction


class ResilienceTests(unittest.TestCase):
    def test_proxy_retry_scope(self):
        config = Path("nginx.conf").read_text()
        read, write = config.split("location @single_attempt {")
        self.assertIn("if ($request_method !~ ^(GET|HEAD)$) { return 418; }", read)
        self.assertIn("error_page 418 = @single_attempt;", read)
        self.assertIn("proxy_next_upstream_tries 2;", read)
        self.assertIn("proxy_next_upstream off;", write)
        self.assertNotIn("non_idempotent", config)

    def test_connection_limits_and_single_attempt(self):
        for factory in (connect, transaction):
            with patch("database.psycopg.connect", side_effect=psycopg.OperationalError()) as db:
                with self.assertRaises(psycopg.OperationalError):
                    with factory(app.DATABASE_URL):
                        self.fail("database unavailable")
                self.assertEqual(db.call_count, 1)
                self.assertEqual(db.call_args.kwargs["connect_timeout"], 2)

    def test_catalog_socket_timeouts(self):
        cache = RedisCatalogCache(app.CONFIG.redis_url, 60, app.DATABASE_URL)
        config = cache.client.connection_pool.connection_kwargs
        self.assertEqual(config["socket_connect_timeout"], 2)
        self.assertEqual(config["socket_timeout"], 2)

    def test_sweep_does_not_shorten_visibility(self):
        opts = celery_app.conf.broker_transport_options
        self.assertEqual(opts["unacked_restore_interval"] * opts["unacked_restore_throttle"], 10)
        self.assertGreater(opts["visibility_timeout"], 25)
        self.assertTrue(celery_app.conf.task_acks_late)

    def test_unavailable_cart_cannot_commit_checkout(self):
        client = app.app.test_client()
        with patch.object(app.STATE_STORE, "ensure_session", return_value="a"*64), \
             patch.object(app, "get_cart_items", side_effect=psycopg.OperationalError()), \
             patch.object(app, "transaction") as write:
            response = client.post("/checkout", data={"idempotency_key": "b"*64})
        self.assertEqual(response.status_code, 503)
        write.assert_not_called()
