"""Read-only inspection except for an explicitly requested synthetic dev checkout."""
import json
import re
import secrets
import sys
from pathlib import Path

from fresh6 import REV, ID, TAG, docker, inspect, run, http, wait


def sql(stage, statement):
    return docker("exec", f"shop5{stage}-postgres-1", "psql", "-U", "sams_shop", "-Atc", statement)


def parity(checkout):
    assert run("git", "rev-parse", "--is-inside-work-tree") == "true"
    assert run("git", "rev-parse", REV) == REV
    tracked = run("git", "ls-files").splitlines()
    assert [p for p in tracked if Path(p).name == "app.py"] == ["app.py"]
    assert not any(p.endswith((".log", ".dump", ".db", ".pyc", ".sql")) or
                   p.startswith(("backups/", ".release/", ".venv/")) or
                   (p.startswith(".env") and not p.endswith(".example")) for p in tracked)
    assert run("git", "check-ignore", ".env.dev", ".env.prod").splitlines() == [".env.dev", ".env.prod"]
    meta = inspect(TAG)[0]
    assert meta["Id"] == ID and meta["Config"]["Labels"]["org.opencontainers.image.revision"] == REV
    print("F1 revision", REV, ID, "tracked", len(tracked), "remotes", len(run("git","remote").splitlines()))
    assert "latest" not in Path("compose.yaml").read_text()
    print(docker("run", "--rm", TAG, "python", "-m", "pip", "check"))
    failure = docker("run", "--rm", TAG, code=2, stderr=True)
    assert "Configuration error" in failure and "://" not in failure
    print("F3 missing configuration exit=2")
    deps = []
    for stage in ("dev", "prod"):
        prefix = "shop5" + stage
        names = [prefix + "-" + s for s in ("web-1", "web-2", "worker-1", "dispatcher-1",
                                            "postgres-1", "redis-1", "nginx-1")]
        containers = inspect(*names)
        for i, c in enumerate(containers):
            assert c["State"]["Running"] and prefix + "_default" in c["NetworkSettings"]["Networks"]
            if i < 4:
                assert c["Image"] == ID and not c["Mounts"]
                assert "APP_ENV=" + stage in c["Config"]["Env"]
                assert not any("/app/" in s for s in docker("diff", names[i]).splitlines())
            else:
                assert c["Config"]["Image"] == ["postgres:17.6","redis:7.4.2","nginx:1.27.5"][i-4]
        volumes = [containers[i]["Mounts"][0]["Name"] for i in (4,5)]
        assert all(v.startswith(prefix + "_") for v in volumes)
        deps.append(docker("exec", names[0], "python", "-m", "pip", "freeze"))
        versions = docker("exec", names[0], "python", "-c",
                          "import platform,celery;print(platform.python_version(),celery.__version__)")
        pg = sql(stage, "SHOW server_version; SELECT version_num FROM alembic_version").splitlines()
        redis = docker("exec", names[5], "redis-server", "--version").split()[2]
        nginx = docker("exec", names[6], "nginx", "-v", stderr=True)
        print(stage, versions, pg, redis, nginx, volumes, "4 image matches; /app unchanged")
        assert versions == "3.12.10 5.6.2" and pg[0].startswith("17.6 ") and pg[1] == "0002"
        assert redis == "v=7.4.2" and "1.27.5" in nginx
    assert deps[0] == deps[1]
    print("identical freeze", len(deps[0].splitlines()))
    if not checkout:
        return
    marker = "Synthetic" + secrets.token_hex(9)
    for i in range(10):
        assert http(18091, "/?password=AuditPassword")[0] == 200
    code, _, _, cookie, _ = http(18091, "/cart/add/1", body="")
    assert code == 302 and cookie
    code, _, _, _, rid = http(18091, "/checkout", cookie,
        f"customer_name={marker}&customer_email={marker}%40example.test&password=AuditPassword")
    assert code == 302 and re.fullmatch("[a-f0-9]{32}", rid)
    q = ("SELECT count(*) FROM outbox_events e JOIN notifications n USING(notification_id) "
         f"WHERE e.correlation_id='{rid}' AND n.status='completed'")
    wait(lambda: sql("dev", q) == "1")
    assert sql("prod", q) == "0"
    assert sql("prod", f"SELECT count(*) FROM orders WHERE customer_name='{marker}'") == "0"
    print("checkout 302", rid, "dev completed=1 prod matches=0")
    deny = [marker, cookie.split("=",1)[1], "PrivateAuditToken", "sam_shop_session", "AuditPassword",
            "postgresql://", "redis://", "bad%0AInjected"]
    for line in Path(".env.dev").read_text(encoding="utf-8-sig").splitlines():
        if line.startswith(("POSTGRES_PASSWORD=", "SECRET_KEY=", "EMAIL_PASSWORD=")) and line.partition("=")[2]:
            deny.append(line.partition("=")[2])
    seen = set()
    ids = set()
    for s in ("nginx-1","web-1","web-2","dispatcher-1","worker-1"):
        c = "shop5dev-" + s
        stdout = docker("logs", c)
        raw = docker("logs", c, stderr=True)
        assert not any(v in raw for v in deny)
        rows = [json.loads(v) for v in stdout.splitlines() if v.startswith("{")]
        print(c, "stdout JSON", len(rows), "native", sum(not v.startswith("{") for v in raw.splitlines()))
        if s.startswith("web"):
            row = next(v for v in reversed(rows) if v["event"] == "http_completed" and v["path"] == "/")
            print("GET", row["instance_id"], row["request_id"])
            ids.add(row["request_id"])
        for row in rows:
            if row.get("correlation_id") == rid and row["event"] in (
                    "http_completed", "outbox_published", "notification_completed", "checkout_succeeded"):
                print(row["service"], row["event"], row["instance_id"], rid)
                seen.add(row["service"])
    assert len(ids) == 2 and seen == {"web","worker","dispatcher","nginx"}


if __name__ == "__main__":
    parity("--dev-order" in sys.argv)
