"""Exercise one immutable local image in two private disposable networks."""
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

image, revision = sys.argv[1:]
out = Path(".release/ci/reports")
out.mkdir(parents=True, exist_ok=True)
probe = Path("ci/probe.py").read_text()


def docker(*args, env=None, stdin=None):
    result = subprocess.run(["docker", *args], capture_output=True, text=True,
                            encoding="utf8", input=stdin, env=env, timeout=150)
    if result.returncode:
        raise RuntimeError("Docker " + " ".join(args[:3]) + " failed")
    return result.stdout.strip()


def check(value, test):
    if not value:
        raise RuntimeError(test)


def wait(predicate, label):
    for _ in range(50):
        try:
            if predicate():
                return
        except RuntimeError:
            pass
        time.sleep(1)
    raise TimeoutError(label)


info = json.loads(docker("image", "inspect", image))[0]
config = info["Config"]
labels = config["Labels"]
check(labels["org.opencontainers.image.revision"] == revision, "revision")
check(labels["org.opencontainers.image.source"], "source")
check(config["User"] not in ("", "0", "root"), "user")
report = dict(image=image, id=info["Id"], bytes=info["Size"], revision=revision,
              user=config["User"], source=labels["org.opencontainers.image.source"], runs={})


def exercise(mode):
    prefix = "ci-" + secrets.token_hex(8)
    running = {}
    password = secrets.token_hex(24)
    settings = dict(APP_ENV=mode, PORT="8787", SECRET_KEY=secrets.token_hex(32),
                    DATABASE_URL=f"postgresql://postgres:{password}@db/postgres",
                    REDIS_URL="redis://cache:6379/3", CELERY_BROKER_URL="redis://cache:6379/4")
    check(not set(settings).intersection(x.split("=")[0] for x in config["Env"]), "baked config")

    def start(role, ref, *cmd, values=None, once=False):
        flags = [flag for key in values for flag in ("-e", key)]
        cid = docker("run", "--rm", "--network", prefix, "--network-alias", role,
                     *([] if once else ["-d"]), *flags, ref, *cmd, env={**os.environ, **values})
        if not once:
            running[role] = cid

    def execute(role, *cmd):
        return docker("exec", running[role], *cmd)

    def stop(role):
        docker("stop", "-t", "10", running[role])
        del running[role]

    def logged(role, event):
        for line in docker("logs", running[role]).splitlines():
            if line.startswith("{"):
                entry = json.loads(line)
                if entry.get("event") == event and entry.get("correlation_id") == rid:
                    return True
        return False

    docker("network", "create", "--internal", prefix)
    try:
        start("db", "postgres:17.6", values={"POSTGRES_PASSWORD": password})
        start("cache", "redis:7.4.2", values={})
        wait(lambda: execute("db", "pg_isready", "-h", "127.0.0.1", "-U", "postgres"), "postgres")
        wait(lambda: execute("cache", "redis-cli", "ping") == "PONG", "redis")
        for operation in ("migrate", "migrate", "seed", "seed"):
            start("admin", info["Id"], "python", "admin.py", operation, values=settings, once=True)
        start("worker", info["Id"], "celery", "-q", "-A", "tasks.celery_app", "worker",
              "--concurrency=2", "--time-limit=25", "--soft-time-limit=20", values=settings)
        start("dispatcher", info["Id"], "python", "dispatcher.py", values=settings)
        for role in ("first", "second"):
            start(role, info["Id"], values=settings)
        for role in ("worker", "dispatcher", "first", "second"):
            state = json.loads(docker("inspect", running[role]))[0]
            check(state["Image"] == info["Id"] and not state["Mounts"], role)
            check(int(execute(role, "id", "-u")) > 0, role)
        execute("second", "python", "-m", "pip", "check")
        cid = running["second"]
        cookie = docker("exec", "-i", cid, "python", "-", stdin=probe)
        check(cookie.startswith("sam_shop_session="), "session")
        stop("first")
        rid = docker("exec", "-i", "-e", "PROBE_COOKIE", cid, "python", "-", "checkout",
                     env={**os.environ, "PROBE_COOKIE": cookie}, stdin=probe)
        check(re.fullmatch("[a-f0-9]{32}", rid), "request ID")
        query = ("SELECT e.status,n.status FROM outbox_events e JOIN notifications n "
                 f"USING(notification_id) WHERE e.correlation_id='{rid}'")
        wait(lambda: execute("db", "psql", "-U", "postgres", "-Atc", query)
             == "published|completed", "delivery")
        for role, event in (("second", "checkout_succeeded"), ("dispatcher", "outbox_published"),
                            ("worker", "notification_completed")):
            wait(lambda: logged(role, event), event)
        return dict(port=8787, catalog=200, live=200, ready=200, checkout=302,
                    cart_after_stop=True, correlated_logs=True, published=True, completed=True,
                    nonroot=True, mounts=0, pip_check=0, migrations=2, seeds=2)
    finally:
        try:
            if running:
                docker("stop", "-t", "10", *running.values())
        finally:
            docker("network", "rm", prefix)


for mode in ("dev", "prod"):
    print("Smoke", mode, flush=True)
    report["runs"][mode] = exercise(mode)
print(report)
(out / "smoke.json").write_text(json.dumps(report, indent=2))
