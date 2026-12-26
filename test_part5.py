import json
import logging
import os
import subprocess
import sys
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import psycopg
from psycopg import sql

import test_app  # Configure the original isolated test endpoints.
import app
import events
from admin import LOCK, MigrationBusy, SchemaMismatch, migrate
from dispatcher import publish_event
from init_db import seed
from migrations.versions.baseline import DDL


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()

    def test_json_utc_and_redaction(self):
        record = logging.LogRecord("native", 30, "", 0, "redis://private", (), None)
        record.shop_fields = dict(password="private", cookie="private", task_id="private")
        line = events.JsonFormatter("worker").format(record)
        data = json.loads(line)
        self.assertFalse({"timestamp", "event", "service", "instance_id", "level", "message"} - data.keys())
        self.assertEqual(datetime.fromisoformat(data["timestamp"]).utcoffset(), timedelta())
        self.assertNotIn("private", line)

    def test_generated_response_id_and_teardown(self):
        ids = [self.client.get("/health/live").headers["X-Request-ID"] for _ in range(2)]
        self.assertNotEqual(*ids)
        self.assertRegex(ids[0], r"^[a-f0-9]{32}$")
        self.assertIsNone(events.trace.get())

    def test_invalid_request_id(self):
        for bad in ("x" * 100, "a" * 32 + "\nforged", 'a"}'):
            self.assertNotEqual(events.request_id(bad), bad)
        response = self.client.get("/", headers={"X-Request-ID": "forged"})
        self.assertNotEqual(response.headers["X-Request-ID"], "forged")

    def test_parallel_context(self):
        def send(value):
            response = app.app.test_client().get("/health/live", headers={"X-Request-ID": value})
            self.assertIsNone(events.trace.get())
            return response.headers["X-Request-ID"]
        values = [uuid.uuid4().hex for _ in range(12)]
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(list(pool.map(send, values)), values)

    def test_checkout_to_task(self):
        from celery_app import celery_app
        import redis
        queue = redis.Redis.from_url(celery_app.conf.broker_url)
        def cleanup():
            with psycopg.connect(app.DATABASE_URL) as db:
                db.execute("TRUNCATE orders CASCADE")
        self.addCleanup(cleanup)
        self.client.post("/cart/add/1")
        r = self.client.post("/checkout", data=dict(customer_name="Test", customer_email="x@example.test"))
        rid = r.headers["X-Request-ID"]
        with psycopg.connect(app.DATABASE_URL) as db:
            row = db.execute("SELECT notification_id FROM outbox_events WHERE correlation_id=%s", (rid,)).fetchone()
            self.assertIsNotNone(row)
        for _ in range(10):
            if not publish_event(app.DATABASE_URL, "test"):
                break
        headers = [json.loads(v)["headers"] for v in queue.lrange("sams-shop-notifications", 0, -1)]
        self.assertTrue(any(h.get("shop_correlation") == rid and h["id"] == "notification-" + row[0]
                            for h in headers))


class MigrationTests(unittest.TestCase):
    def setUp(self):
        parsed = urlsplit(app.DATABASE_URL)
        self.assertEqual((parsed.hostname, parsed.port), ("127.0.0.1", 15432))
        self.root = psycopg.connect(app.DATABASE_URL, autocommit=True)
        self.addCleanup(self.root.close)
        name = "probe_" + uuid.uuid4().hex
        self.root.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        self.addCleanup(self.root.execute, sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
        self.url = parsed._replace(path="/" + name).geturl()
        self.db = psycopg.connect(self.url, autocommit=True)
        self.addCleanup(self.db.close)

    def test_empty_repeat_and_seed(self):
        self.assertEqual(migrate(self.url), "0002")
        self.assertEqual(migrate(self.url), "0002")
        self.assertEqual(self.db.execute("SELECT count(*) FROM products").fetchone(), (0,))
        for _ in range(2):
            seed(self.url)
            self.assertEqual(self.db.execute("SELECT count(*) FROM products").fetchone(), (6,))

    def test_adoption(self):
        for statement in DDL:
            self.db.execute(statement)
        seed(self.url)
        self.assertEqual(migrate(self.url, adopt=True), "0002")
        self.assertEqual(self.db.execute("SELECT count(*) FROM products").fetchone(), (6,))

    def test_refuse_drift(self):
        for statement in DDL:
            self.db.execute(statement)
        self.db.execute("DROP INDEX uq_orders_idempotency_key")
        with self.assertRaises(SchemaMismatch):
            migrate(self.url, adopt=True)
        self.assertIsNone(self.db.execute("SELECT to_regclass('alembic_version')").fetchone()[0])

    def test_locked(self):
        with self.db.transaction():
            self.db.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK,))
            with self.assertRaises(MigrationBusy):
                migrate(self.url)
        self.assertEqual(migrate(self.url), "0002")

    def test_two_migrators(self):
        for statement in DDL:
            self.db.execute(statement)
        seed(self.url)
        args = [sys.executable, "admin.py", "adopt"]
        env = dict(os.environ, DATABASE_URL=self.url)
        with self.db.transaction():
            # Block the incremental ALTER after the first process has taken the advisory lock.
            self.db.execute("LOCK TABLE outbox_events IN ACCESS SHARE MODE")
            first = subprocess.Popen(args, env=env, stdout=subprocess.PIPE)
            self.addCleanup(first.wait, timeout=15)
            for _ in range(150):
                if self.db.execute("SELECT 1 FROM pg_locks WHERE NOT granted AND "
                                   "relation='outbox_events'::regclass").fetchone():
                    break
                time.sleep(.05)
            else:
                self.fail("First migration did not reach ALTER TABLE")
            other = subprocess.run(args, env=env, capture_output=True, timeout=8)
            self.assertEqual(other.returncode, 2)
            self.assertEqual(json.loads(other.stdout.splitlines()[-1])["error_type"], "MigrationBusy")
        first.communicate(timeout=15)
        self.assertEqual(first.returncode, 0)
        self.assertEqual(self.db.execute("SELECT version_num FROM alembic_version").fetchone(), ("0002",))
        self.assertEqual(self.db.execute("SELECT count(*) FROM products").fetchone(), (6,))

    def test_failure_exit(self):
        result = subprocess.run([sys.executable, "admin.py", "migrate"], capture_output=True,
                                env=dict(os.environ, DATABASE_URL="invalid"))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout.splitlines()[-1])["event"], "migrate_failed")

    def test_startup_no_ddl(self):
        subprocess.run([sys.executable, "-c", "import app, tasks, dispatcher"], check=True,
                       env=dict(os.environ, DATABASE_URL=self.url))
        self.assertIsNone(self.db.execute("SELECT to_regclass('products')").fetchone()[0])
