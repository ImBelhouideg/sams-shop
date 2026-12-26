"""Disposable experiments only. Use load-test.ps1 from the repository root."""
import collections
import concurrent.futures
import datetime
import http.client
import json
from pathlib import Path
import re
import tempfile
import time

import lab6 as lab
from fresh6 import docker, inspect, run, ready, wait, clock, sleep
from lab6 import (add, admin, cart, checkout, completed, compose, connect, images,
                  ms, name, port, proxy, records, services, web, worker, dispatcher)

OUT = Path("docs/evidence")


def save(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")


def isolated(rev, fn, load=False):
    if not re.fullmatch("[0-9a-f]{40}", rev):
        raise ValueError("Full release SHA required")
    tag = "sams-shop:" + rev
    meta = inspect(tag)[0]
    assert meta["Config"]["Labels"]["org.opencontainers.image.revision"] == rev
    if rev == lab.REV:
        assert meta["Id"] == lab.ID
    lab.TAG, lab.ID = tag, meta["Id"]
    for s in ("web", "worker", "dispatcher"):
        services[s]["image"] = tag
    lab.env["WEB_CONCURRENCY"] = "2"
    services["redis"]["command"] = "redis-server --appendonly yes --appendfsync everysec --maxmemory 256mb --maxmemory-policy noeviction"
    if load:
        services["web"].pop("ports")
        services["broker"].pop("ports")
        lab.env["CELERY_VISIBILITY_TIMEOUT"] = "300"
    report = dict(project=lab.project, revision=rev, image=lab.ID)
    print(report)
    with tempfile.TemporaryDirectory() as tmp:
        conf = Path(tmp) / "nginx.conf"
        text = run("git", "show", rev + ":nginx.conf")
        if not load:
            text = text.replace("stderr crit;", "stderr error;").replace(
                '"method":"$request_method"', '"up":"$upstream_status","peer":"$upstream_addr","method":"$request_method"')
        conf.write_text(text + "\n")
        services["nginx"]["volumes"] = [f"{conf.as_posix()}:/etc/nginx/nginx.conf:ro"]
        try:
            compose("up", "-d", "postgres", "redis", "broker")
            db = wait(lambda: connect(19101))
            wait(lab.cache.ping)
            admin("migrate")
            admin("seed")
            compose("up", "-d", "--scale", "web=1" if load else "web=2",
                    "web", "nginx", "worker", "dispatcher")
            ready(proxy)
            images(web, worker, dispatcher)
            fn(db, report)
        finally:
            compose("down", "-v", "-t", "35")
            print("removed", lab.project)


def call(path, cookie="", body=None):
    conn = http.client.HTTPConnection("127.0.0.1", proxy, timeout=12)
    t = clock()
    try:
        conn.request("POST" if body is not None else "GET", path, body,
                     {"Cookie":cookie, "Content-Type":"application/x-www-form-urlencoded"})
        r = conn.getresponse()
        data = r.read()
        return dict(status=r.status, ms=ms(t), rid=r.getheader("X-Request-ID"),
                    instance=r.getheader("X-Instance-ID")), data, r.getheader("Set-Cookie","").split(";")[0]
    except (OSError, http.client.HTTPException):
        return dict(status=0, ms=ms(t), rid=None, instance=None), b"", ""
    finally:
        conn.close()


def trial(db, cookie, mode):
    a, b = port(1), port(2)
    ready(a)
    ready(b)
    mapping = [sorted({lab.http(p,"/health/live")[2] for _ in range(28)}) for p in (a,b)]
    sleep(11)
    assert cart(proxy, cookie)[0] == 200
    old = inspect(web)[0]
    start = clock()
    ok = []
    samples = []
    preserved = True
    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        for i in range(180):
            if clock()-start > 80:
                break
            if i == 40:
                signal = pool.submit(docker, *(("stop","-t","35",web) if mode == "stop" else ("kill","-s","SIGKILL",web)))
            row, data, returned = call("/cart", cookie)
            samples.append(row)
            if row["status"] == 200:
                ok.append(clock())
                preserved &= cookie == returned and b"Canvas Tote Bag" in data
            sleep(.06)
        signal.result()
    end = inspect(web)[0]["State"]
    access = {r["request_id"]:r for r in records(name("nginx"), "http_completed")}
    errors = []
    for sample in samples:
        row = access.get(sample["rid"], {})
        if sample["status"] != 200 or "," in row.get("up",""):
            errors.append(row)
    native = docker("logs", name("nginx"), "--since", old["State"]["StartedAt"], stderr=True)
    diag = re.findall(r"(?:Connection refused|Connection reset by peer|upstream prematurely closed connection|upstream timed out|no live upstreams)", native)
    gunicorn = [r["timestamp"] for r in records(web, "process_stopped")][-1:] if mode=="stop" else []
    docker("start",web)
    ready(a)
    recovered = cart(a,cookie)[0] == 200 and cart(b,cookie)[0] == 200
    assert db.execute("select count(*) from orders").fetchone()[0] == 1
    result = dict(mode=mode, attempted=len(samples), success=len(ok),
                  bad_gateway=sum(s["status"]==502 for s in samples),
                  other=sum(s["status"] not in (0,200,502) for s in samples),
                  connection=sum(not s["status"] for s in samples), instances=mapping,
                  distribution=dict(collections.Counter(s["instance"] or "-" for s in samples)),
                  gap_ms=max(round((y-x)*1000) for x,y in zip(ok,ok[1:])),
                  preserved=preserved, orders=1, recovered=recovered,
                  started=old["State"]["StartedAt"], stopped=end["FinishedAt"], exit=end["ExitCode"],
                  gunicorn=gunicorn, diagnostics=diag, upstream=errors,
                  sample_ids=[samples[i]["rid"] for i in (0,39,40,-1)])
    print(mode, result["success"], result["bad_gateway"], diag, errors[:1])
    return result


def outage(service, cookie):
    assert call("/", cookie)[0]["status"] == 200
    sleep(2)
    docker("stop","-t","30", name(service))
    rows = {}
    for key, path, body in [("live","/health/live",None),("ready","/health/ready",None),
                            ("catalog","/",None),("new","/",None),("cart","/cart",None),
                            ("update","/cart/update","quantity_1=1"),
                            ("checkout","/checkout","customer_name=Lab&customer_email=lab%40example.test")]:
        rows[key] = call(path, "" if key=="new" else cookie, body)[0]
        print(service, key, rows[key]["status"], rows[key]["ms"])
    t = clock()
    docker("start", name(service))
    wait(lambda: call("/health/ready")[0]["status"]==200, 90)
    duration = ms(t)
    state = cart(proxy, cookie)[0] == 200
    db = connect(19101)
    assert db.execute("select count(*) from orders").fetchone()[0] == (1 if service=="postgres" else 2)
    assert call("/orders/1", cookie)[0]["status"]==200
    checkout(proxy,add(proxy))
    completed(db, 2 if service=="postgres" else 3)
    db.close()
    print("recovered", duration, state)
    return dict(requests=rows, recovery_ms=duration, cart=state, previous=True, new_completed=True)


def chaos(db, report):
    baseline = report["revision"] == lab.REV
    path = Path("test-results") / f"chaos-{report['project']}.json"
    print("Sanitized report", path)
    checkout(proxy, add(proxy))
    completed(db, 1)
    cookie = add(proxy)
    report["trials"] = []
    for _ in range(1 if baseline else 3):
        for mode in ("stop","kill"):
            report["trials"].append(trial(db, cookie, mode))
            save(path, report)
            last = report["trials"][-1]
            assert last["attempted"] == 180 and last["recovered"] and last["preserved"]
    db.close()
    for service in ("postgres","redis"):
        report[service] = outage(service, cookie)
        save(path,report)
        result = report[service]
        rows = result["requests"]
        assert result["cart"] and rows["live"]["status"] == 200
        assert all(rows[key]["status"] == 503 for key in ("ready", "cart", "checkout"))
        if service == "redis":
            assert all(rows[key]["status"] == 503 for key in ("catalog", "new", "update"))
    partial = any(t["success"] != t["attempted"] for t in report["trials"])
    print("Replica reads", "PARTIAL" if partial else "PASS")
    if not baseline and partial:
        raise SystemExit(2)


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 3 or sys.argv[1] != "--inject":
        raise SystemExit("Explicit --inject and full SHA required")
    isolated(sys.argv[2], chaos)
