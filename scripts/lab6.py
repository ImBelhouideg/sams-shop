"""Disposable Compose stack for current-release probes."""
from fresh6 import (REV, TAG, ID, run, docker, inspect, project, http, ready, wait,
                    clock, sleep, Path, json, secrets, psycopg, redis, statistics,
                    subprocess, collections, concurrent, tempfile, sys)
import http.client as client

password = secrets.token_hex(24)
env = dict(APP_ENV="prod", SECRET_KEY=secrets.token_hex(32), PORT="8080",
           DATABASE_URL=f"postgresql://postgres:{password}@postgres/postgres",
           REDIS_URL="redis://redis:6379/0", CELERY_BROKER_URL="redis://broker:6379/1",
           CELERY_VISIBILITY_TIMEOUT="30", EMAIL_SIMULATION_DELAY="5", CACHE_TTL="900")
worker_cmd = "celery -q -A tasks.celery_app worker --concurrency=2 --time-limit=25 --soft-time-limit=20"
services = {
    "postgres": dict(image="postgres:17.6", environment={"POSTGRES_PASSWORD": password},
                     ports=["127.0.0.1:19101:5432"]),
    "redis": dict(image="redis:7.4.2", ports=["127.0.0.1:19102:6379"]),
    "broker": dict(image="redis:7.4.2", ports=["127.0.0.1:19103:6379"]),
    "web": dict(image=TAG, environment=env, ports=["127.0.0.1:19111-19112:8080"]),
    "worker": dict(image=TAG, environment=env, command=worker_cmd),
    "dispatcher": dict(image=TAG, environment=env, command="python dispatcher.py"),
    "nginx": dict(image="nginx:1.27.5", ports=["127.0.0.1:19100:8080"]),
}
broker = redis.Redis(port=19103, db=1, socket_timeout=3)
cache = redis.Redis(port=19102, socket_timeout=3)
proxy = 19100


def compose(*args, code=0):
    return run("docker-compose", "-p", project, "-f", "-", *args, code=code,
               data=json.dumps(dict(services=services)).encode())


def name(service, index=1):
    return f"{project}-{service}-{index}"


web, worker, dispatcher = map(name, ["web", "worker", "dispatcher"])


def port(index):
    return int(docker("port", name("web", index), "8080/tcp").split(":")[-1])


def logs(container):
    return docker("logs", container, stderr=True)


def records(container, event):
    rows = [json.loads(s) for s in docker("logs", container).splitlines() if s.startswith("{")]
    return [r for r in rows if r.get("event") == event]


def add(p):
    status, _, _, cookie, _ = http(p, "/cart/add/1", body="")
    assert status == 302 and cookie
    return cookie


def cart(p, cookie, qty=1):
    status, body, instance, new, _ = http(p, "/cart", cookie)
    if status == 200:
        assert new == cookie and b"Canvas Tote Bag" in body and f'value="{qty}"'.encode() in body
    return status, instance


def ms(t):
    return round((clock()-t)*1000)


def checkout(p, cookie):
    start = clock()
    status, _, instance, _, rid = http(p, "/checkout", cookie,
        "customer_name=PrivateSynthetic&customer_email=private%40example.test&password=AuditPassword")
    print("checkout", status, rid, instance, ms(start))
    assert status == 302
    return rid


def completed(db, total):
    wait(lambda: db.execute("SELECT count(*) FROM notifications WHERE status='completed'").fetchone()[0] == total, 155)
    for table in ("orders", "order_items", "notifications", "outbox_events"):
        assert db.execute("SELECT count(*) FROM " + table).fetchone()[0] == total
    assert db.execute("SELECT count(*) FROM outbox_events WHERE status='published'").fetchone()[0] == total


def admin(action, **changes):
    services["admin"] = dict(image=TAG, environment={**env, **changes}, command="python admin.py " + action)
    result = compose("run", "--rm", "--no-deps", "admin", code=1 if changes.get("DATABASE_URL") == "invalid" else 0)
    print("admin", json.loads(result.splitlines()[-1])["event"])


def connect(p):
    return psycopg.connect(host="127.0.0.1", port=p, user="postgres", password=password,
                           autocommit=True, connect_timeout=2, options="-c statement_timeout=18000")


def images(*names):
    for c in inspect(*names):
        assert c["Image"] == ID and c["Config"]["User"] == "appuser" and not c["Mounts"]


def scenario(fn, database_port=19101):
    assert inspect(TAG)[0]["Id"] == ID
    print("project", project, "image", ID)
    with tempfile.TemporaryDirectory() as tmp:
        conf = Path(tmp) / "nginx.conf"
        conf.write_text(run("git", "show", REV + ":nginx.conf").replace("stderr crit;", "stderr error;"))
        services["nginx"]["volumes"] = [f"{conf.as_posix()}:/etc/nginx/nginx.conf:ro"]
        try:
            compose("up", "-d", "postgres", "redis", "broker")
            db = wait(lambda: connect(database_port))
            wait(cache.ping)
            wait(broker.ping)
            admin("migrate")
            admin("seed")
            fn(db)
            db.close()
        finally:
            compose("down", "-v", "-t", "15")
            print("cleanup", project, "exit=0")


def failure(db):
    compose("up", "-d", "--scale", "web=2", "web", "nginx")
    compose("create", "worker", "dispatcher")
    images(web, name("web", 2), worker, dispatcher)
    a, b = port(1), port(2)
    ready(b)

    def state(i):
        rows = db.execute("""SELECT e.status,e.attempts,n.status,n.attempts FROM notifications n
                             JOIN outbox_events e USING(notification_id) WHERE n.order_id=%s""", (i,)).fetchall()
        assert len(rows) == 1 and db.execute("SELECT count(*) FROM orders").fetchone()[0] == i
        return rows[0]

    def start(container, check):
        t = clock()
        docker("start", container)
        if container == web:
            print("binding", a, port(1))
        wait(check)
        return ms(t)

    times = [[], [], []]
    for i in range(1, 4):
        docker("stop", web)
        times[0].append(start(web, lambda: http(a, "/health/ready")[0] == 200))
        checkout(a, add(a))
        times[1].append(start(dispatcher, lambda: state(i)[0] == "published"))
        times[2].append(start(worker, lambda: state(i)[2] == "processing"))
        completed(db, i)
        print("cycle", i, [v[-1] for v in times])
        if i < 3:
            docker("stop", "-t", "45", worker, dispatcher)
    for label, samples in zip(("web", "dispatcher", "worker"), times):
        print(label, samples, "min median max", sorted(samples))
    saved = add(a)
    customer = add(a)
    assert cart(a, saved)[0] == 200
    previous = len(records(web, "worker_stopped"))
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        with db.transaction():
            db.execute("LOCK TABLE orders IN ACCESS EXCLUSIVE MODE")
            task = pool.submit(checkout, a, customer)
            wait(lambda: db.execute("SELECT 1 FROM pg_locks WHERE relation='orders'::regclass AND mode='RowExclusiveLock' AND NOT granted").fetchone(), 8)
            stop = pool.submit(docker, "stop", "-t", "35", web)
            wait(lambda: len(records(web, "worker_stopped")) > previous, 12)
            sleep(2)
            assert not task.done()
            print("checkout blocked, idle Gunicorn worker stopped")
        task.result()
        stop.result()
        code = inspect(web)[0]["State"]["ExitCode"]
        print("grace exit", code, "survivor", cart(b, saved), "order", state(4))
        assert code == 0 and cart(b, saved)[0] == 200
        completed(db, 4)
        docker("start", web)
        ready(a)
        sleep(11)
        ready(proxy)
        for p in (a, b):
            print("before stop", p, sorted({http(p, "/health/live")[2] for _ in range(25)}))
        counts = collections.Counter()
        successes = []
        t = clock()
        for j in range(180):
            if clock()-t > 70:
                break
            if j == 40:
                stop = pool.submit(docker, "stop", "-t", "35", web)
            try:
                key = cart(proxy, saved)
                if key[0] == 200:
                    successes.append(clock())
            except (OSError, client.HTTPException):
                key = "connection"
            counts[key] += 1
            sleep(.06)
        stop.result()
        gap = max(round(1000*(y-x)) for x,y in zip(successes, successes[1:]))
        print("replica", counts.total(), counts, "gap_ms", gap, "duration_ms", ms(t))
        assert counts.total() >= 100 and cart(proxy, saved)[0] == 200
        raw = logs(name("nginx"))
        print("upstream diagnostics", {k:raw.count(k) for k in
              ("Connection refused", "Connection reset", "upstream prematurely closed", "timed out", "no live upstreams")})
        for row in records(name("nginx"), "http_completed"):
            if row["status_code"] != 200:
                print("proxy error", row)
        docker("start", web)
        ready(a)
        assert cart(a, saved)[0] == 200
    checkout(b, add(b))
    wait(lambda: state(5)[2] == "processing")
    print("before kill", state(5), broker.hlen("unacked"))
    t = clock()
    docker("kill", "-s", "SIGKILL", worker)
    print("kill", ms(t), state(5), broker.hlen("unacked"), inspect(worker)[0]["State"]["ExitCode"])
    assert state(5)[2] == "processing" and broker.hlen("unacked") == 1
    restart = clock()
    docker("start", worker)
    completed(db, 5)
    print("recovered", ms(t), ms(restart), state(5), broker.hlen("unacked"))
    assert state(5)[3] == 2
    docker("stop", name("broker"))
    rid = checkout(b, add(b))
    print("broker down", state(6), cart(b, saved), cache.ping())
    wait(lambda: state(6)[0] == "publishing")
    print("publishing", state(6))
    wait(lambda: state(6)[:2] == ("pending", 1), 100)
    print("failed", state(6))
    t = clock()
    docker("start", name("broker"))
    wait(lambda: state(6)[0] == "published", 100)
    print("published", ms(t), state(6))
    completed(db, 6)
    print("completed", ms(t), state(6), "6 orders 6 completed")
    for c in (dispatcher, worker):
        for line in docker("logs", c).splitlines():
            if rid in line:
                row = json.loads(line)
                print(row["timestamp"], row["event"], row.get("error_type"), row.get("attempt"))
    print("F9", "PARTIAL" if len(successes) < counts.total() else "PASS", "exit=0")


if __name__ == "__main__" and sys.argv[1:] == ["--inject"]:
    scenario(failure)
