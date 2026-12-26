"""Exercise both running shop5 projects. Creates one synthetic order per project."""
import http.client
import json
import os
import pathlib
import re
import subprocess
import time
import uuid
from urllib.parse import urlencode

tag = os.environ["SAM_SHOP_IMAGE"]


def run(*args):
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    if result.returncode:
        raise RuntimeError(args[0], result.returncode)
    return result.stdout.decode(errors="replace").strip()


def compose(stage, *args):
    config = ".env." + stage
    os.environ.update(SHOP_CONFIG=config, SHOP_PORT=str(ports[stage]))
    return run("docker-compose", "--env-file", config, "-p", "shop5" + stage, *args)


def query(stage, sql):
    return run("docker", "exec", "shop5" + stage + "-postgres-1", "psql", "-U", "sams_shop",
               "-Atc", sql)


def send(stage, path, body=None, cookie=""):
    conn = http.client.HTTPConnection("127.0.0.1", ports[stage], timeout=8)
    conn.request("GET" if body is None else "POST", path, body,
                 {"Content-Type": "application/x-www-form-urlencoded", "Cookie": cookie,
                  "X-Request-ID": 'injected"}%0a123', "Authorization": "Bearer privateProbe"})
    resp = conn.getresponse()
    resp.read()
    conn.close()
    rid = resp.getheader("X-Request-ID")
    assert re.fullmatch("[a-f0-9]{32}", rid or "")
    return resp.status, rid, resp.getheader("Set-Cookie", "").split(";")[0]


ports = {"dev": 18091, "prod": 18092}
meta = json.loads(run("docker", "image", "inspect", tag))[0]
print(tag, meta["Id"], meta["Size"], meta["Config"]["User"])
assert meta["Config"]["Labels"]["org.opencontainers.image.revision"] == tag.split(":")[1]
assert meta["Config"]["User"] == "appuser"
secret_values = ["privateProbe", "injected", "queryProbe", "sam_shop_session",
                 "postgresql://", "redis://", "Authorization", "PasswordProbe"]
for stage in ports:
    project = "shop5" + stage
    config = pathlib.Path(".env." + stage).read_text(encoding="utf-8-sig")
    for line in config.splitlines():
        if line.startswith(("SECRET_KEY=", "DATABASE_URL=", "POSTGRES_PASSWORD=", "EMAIL_PASSWORD=")):
            value = line.partition("=")[2]
            if value:
                secret_values.append(value)
                assert value not in json.dumps(meta)
    names = [project + "-" + s for s in ("web-1", "web-2", "worker-1", "dispatcher-1",
                                        "nginx-1", "postgres-1", "redis-1")]
    containers = json.loads(run("docker", "inspect", *names))
    for index, c in enumerate(containers):
        assert c["State"]["Running"]
        if index < 4:
            assert c["Image"] == meta["Id"] and c["Config"]["User"] == "appuser"
        print(c["Name"], c["Config"]["Image"], c["State"].get("Health", {}).get("Status", "running"))
    print(query(stage, "SHOW server_version; SELECT version_num FROM alembic_version"))
    print(run("docker", "exec", names[-1], "redis-server", "--version"))
    print(run("docker", "exec", names[4], "nginx", "-v"))
    print(run("docker", "exec", names[0], "python", "-c",
              "import os,celery,platform;print(os.getuid(),platform.python_version(),celery.__version__)"))
    print(run("docker", "exec", names[0], "python", "-m", "pip", "check"))
    for path in ["/?password=queryProbe", "/health/live", "/health/ready"] + ["/"] * 5:
        code, _, _ = send(stage, path)
        assert code == 200, code
    print("catalog/live/ready 200")
    code, _, cookie = send(stage, "/cart/add/1", "")
    assert code == 302 and cookie
    marker = "Probe" + uuid.uuid4().hex
    email = marker + "@example.test"
    secret_values.extend([marker, email, cookie.partition("=")[2]])
    code, rid, _ = send(stage, "/checkout", urlencode(dict(customer_name=marker, customer_email=email,
                         password="PasswordProbe")), cookie)
    print("checkout", code, rid)
    assert code == 302
    check = ("SELECT n.order_id,n.status FROM notifications n JOIN outbox_events e USING(notification_id)"
             f" WHERE e.correlation_id='{rid}'")
    for _ in range(40):
        result = query(stage, check)
        if result.endswith("|completed"):
            break
        time.sleep(1)
    assert result.endswith("|completed"), result
    print(result)
    if stage == "dev":
        assert query("prod", f"SELECT count(*) FROM orders WHERE customer_name='{marker}'") == "0"
        assert query("prod", check) == ""
        print("dev order absent from prod")
    before = query(stage, "SELECT version_num,xmin FROM alembic_version")
    compose(stage, "restart", "web")
    time.sleep(5)
    assert before == query(stage, "SELECT version_num,xmin FROM alembic_version")
    assert query(stage, check) == result
    print("restart", before, send(stage, "/orders/" + result.split("|")[0])[0])
    logs = compose(stage, "logs", "--no-color", "--no-log-prefix", "nginx", "web", "worker", "dispatcher")
    assert not any(value in logs for value in secret_values)
    records = [json.loads(line) for line in logs.splitlines() if line.startswith("{")]
    print("parsed", len(records), "native", len(logs.splitlines()) - len(records))
    assert not any("migrate" in r["event"] for r in records)
    for service, event in (("nginx", "http_completed"), ("web", "checkout_succeeded"),
                           ("dispatcher", "outbox_published"), ("worker", "notification_completed")):
        match = next(r for r in records if r.get("correlation_id") == rid and r["service"] == service
                     and r["event"] == event)
        print(json.dumps(match, separators=(",", ":")))
    for replica in (1, 2):
        lines = compose(stage, "logs", "--index", str(replica), "--no-color", "--no-log-prefix", "web")
        rows = [json.loads(line) for line in lines.splitlines() if line.startswith("{")]
        sample = next(r for r in rows if r["event"] == "http_completed" and r["path"] == "/")
        print("web", replica, json.dumps(sample, separators=(",", ":")))
