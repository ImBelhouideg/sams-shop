"""Restore an ignored custom-format backup into an isolated project. Never touch the source."""
import os
import pathlib
import secrets
import subprocess
import sys

project = "shopcopy" + secrets.token_hex(5)
env = dict(os.environ, SHOP_CONFIG=".env.dev")
base = ["docker-compose", "--env-file", ".env.dev", "-p", project]
backup = pathlib.Path(sys.argv[1])
assert backup.is_file()


def compose(*args, source=None, expected=0):
    result = subprocess.run([*base, *args], stdin=source, env=env, capture_output=True, timeout=120)
    if result.returncode != expected:
        raise RuntimeError(args[0], result.returncode)
    return result.stdout.decode().strip()


def snapshot(after=False):
    counts = []
    fingerprints = []
    for table in ("products", "orders", "order_items", "notifications", "outbox_events"):
        row = "to_jsonb(t)"
        if after and table == "outbox_events":
            row += " - 'correlation_id'"
        sql = f"SELECT count(*),md5(string_agg(({row})::text, ',' ORDER BY ({row})::text)) FROM {table} t"
        result = compose("exec", "-T", "postgres", "psql", "-U", "sams_shop", "-Atc", sql)
        counts.append(int(result.split("|")[0]))
        fingerprints.append(result)
    print(counts)
    return fingerprints


try:
    compose("up", "-d", "--wait", "postgres", "redis")
    with backup.open("rb") as source:
        compose("exec", "-T", "postgres", "pg_restore", "--exit-on-error", "--no-owner",
                "-U", "sams_shop", "-d", "sams_shop", source=source)
    old = snapshot()
    print(compose("run", "--rm", "--no-deps", "adopt"))
    assert old == snapshot(True)
    print("row fingerprints identical")
    print(compose("run", "--rm", "--no-deps", "-e", "DATABASE_URL=invalid", "migrate", expected=1))
    print("failure exit 1")
finally:
    compose("down", "-v")
