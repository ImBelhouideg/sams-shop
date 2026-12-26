"""Launch disposable services on the ports used by the original test suite."""
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import redis

fixture = urlsplit(next(line.split('"')[3] for line in Path("test_app.py").read_text().splitlines()
                        if line.startswith('os.environ["DATABASE_URL"]')))
assert fixture.hostname == "127.0.0.1" and fixture.port == 15432
env = {k: v for k, v in os.environ.items() if not k.startswith("SAM_SHOP_TEST_")}
env.update(POSTGRES_PASSWORD=fixture.password, POSTGRES_DB=fixture.path[1:],
           POSTGRES_USER=fixture.username)
containers = []


def start(port, image, *args):
    name = "shop-test-" + secrets.token_hex(6)
    subprocess.run(["docker", "run", "--rm", "-d", "--name", name, "-p",
                    "127.0.0.1:" + port, *args, image], check=True, env=env)
    containers.append(name)


try:
    start("15432:5432", "postgres:17.6", "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_DB",
          "-e", "POSTGRES_USER")
    start("16379:6379", "redis:7.4.2")
    for attempt in range(60):
        try:
            psycopg.connect(fixture.geturl(), connect_timeout=2).close()
            redis.Redis(port=16379).ping()
            break
        except (psycopg.Error, redis.RedisError):
            time.sleep(1)
    else:
        raise TimeoutError("Test services")
    sys.exit(subprocess.call([sys.executable, "-m", "unittest", "discover", "-v"], env=env))
finally:
    for name in containers:
        subprocess.run(["docker", "stop", name], check=True)
