"""Current release swap, direct binding, state and bounded scaling."""
import collections
import concurrent.futures
import http.client as client
import statistics
from lab6 import (TAG, ID, env, services, admin, compose, connect, images, inspect, name,
                  web, worker, dispatcher, port, cache, records, completed, cart, add,
                  checkout, scenario, docker, proxy, ready, wait, http, ms, clock, sleep)


def scale(db):
    def version():
        return db.execute("SELECT version_num,xmin FROM alembic_version").fetchone()

    def products():
        return db.execute("SELECT count(*) FROM products").fetchone()[0]

    before = version()
    assert before[0] == "0002" and products() == 6
    admin("migrate")
    admin("seed")
    assert version() == before and products() == 6
    admin("migrate", DATABASE_URL="invalid")
    print("F12", before, "repeat", version(), "products", products(), "invalid exit=1")
    services["other"] = dict(services["postgres"], ports=["127.0.0.1:19104:5432"])
    compose("up", "-d", "other")
    other = wait(lambda: connect(19104))
    alt = env["DATABASE_URL"].replace("@postgres/", "@other/")
    admin("migrate", DATABASE_URL=alt)
    admin("seed", DATABASE_URL=alt)
    for conn, mark in [(db, "Only-A"), (other, "Only-B")]:
        conn.execute("INSERT INTO products(name,description,price,emoji) VALUES (%s,'demo',1,'x')", (mark,))
    volumes = [c["Mounts"][0]["Name"] for c in inspect(name("postgres"), name("other"))]
    assert len(set(volumes)) == 2
    print("DB volumes distinct", volumes)
    for i, url in enumerate([env["DATABASE_URL"], alt, env["DATABASE_URL"]]):
        services["direct"] = dict(image=TAG, environment=dict(env, DATABASE_URL=url, PORT="8798"),
                                  ports=["127.0.0.1:19105:8798"])
        compose("up", "-d", "direct")
        ready(19105)
        c = name("direct")
        images(c)
        assert "00000000:225E" in docker("exec", c, "cat", "/proc/net/tcp")
        codes = [http(19105, p)[0] for p in ("/", "/health/live", "/health/ready")]
        assert codes == [200]*3
        body = http(19105, "/")[1]
        flags = (b"Only-A" in body, b"Only-B" in body)
        assert flags == (i != 1, i == 1)
        if not i:
            checkout(19105, add(19105))
        counts = [conn.execute("SELECT count(*) FROM orders").fetchone()[0] for conn in (db, other)]
        print("F4 F7", i, flags, codes, "0.0.0.0:8798", counts, inspect(c)[0]["Image"])
        assert counts == [1, 0]
    assert len(list(cache.scan_iter("sams-shop:*:catalog:v1"))) == 2
    print("cache namespaces=2")
    compose("stop", "direct")
    services["web"]["ports"] = ["127.0.0.1:19111-19113:8080"]
    compose("up", "-d", "web", "worker", "dispatcher", "nginx")
    completed(db, 1)
    initial = inspect(worker)[0]["Id"]

    def request(_):
        start = clock()
        try:
            result = http(proxy, "/")
            return result[0], result[2], ms(start)
        except (OSError, client.HTTPException):
            return 0, None, ms(start)

    for n in (1, 2, 3):
        if n > 1:
            compose("up", "-d", "--scale", f"web={n}", "web")
        assert inspect(worker)[0]["Id"] == initial
        images(worker, dispatcher, *[name("web", j+1) for j in range(n)])
        sleep(11)
        ready(proxy)
        mapping = {}
        for j in range(1, n+1):
            p = port(j)
            ready(p)
            mapping[j] = sorted({http(p, "/health/live")[2] for _ in range(25)})
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            batch = list(pool.map(request, range(48), timeout=60))
        durations = [r[2] for r in batch]
        hits = collections.Counter(r[1] for r in batch if r[0] == 200)
        print("F8", n, "web", mapping, "success", sum(hits.values()), "failed", 48-sum(hits.values()),
              hits, "median max ms", statistics.median(durations), max(durations))
        assert sum(hits.values()) == 48 and all(set(group) & hits.keys() for group in mapping.values())
        if n == 2:
            a, b = port(1), port(2)
            cookie = add(a)
            print("F6", cart(a, cookie), cart(b, cookie))
            assert http(b, "/cart/update", cookie, "quantity_1=3")[0] == 302
            assert cart(a, cookie, 3)[0] == 200
            print("session/cart keys", [sum(1 for _ in cache.scan_iter("sams-shop:"+k+":*"))
                                        for k in ("sessions", "carts")])
            backing = [name("postgres"), name("redis")]
            started = [c["State"]["StartedAt"] for c in inspect(*backing)]
            compose("restart", "web")
            for j in (1, 2):
                p = port(j)
                ready(p)
                result = cart(p, cookie, 3)
                assert result[0] == 200
                print("restored qty=3", result)
            assert started == [c["State"]["StartedAt"] for c in inspect(*backing)]
            assert version() == before and db.execute("SELECT count(*) FROM orders").fetchone()[0] == 1
    compose("up", "-d", "--scale", "worker=2", "worker")
    second = name("worker", 2)
    images(worker, second)
    wait(lambda: records(second, "process_started"))
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        ids = set(pool.map(lambda _: checkout(proxy, add(proxy)), range(8), timeout=60))
    completed(db, 9)
    sleep(1)
    distribution = [sum(r.get("correlation_id") in ids for r in records(c, "notification_completed"))
                    for c in (worker, second)]
    print("workers", distribution, "orders and completed", 9, "revision", version())
    assert min(distribution) > 0 and sum(distribution) == len(ids) == 8
    assert inspect(TAG)[0]["Id"] == ID and not any("/app/" in l for l in docker("diff", web).splitlines())
    other.close()


if __name__ == "__main__":
    scenario(scale)
