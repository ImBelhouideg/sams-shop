"""Part 6 probes. Run through validate.ps1 from the repository root."""
import collections
import concurrent.futures
import http.client as client
import json
import os
from pathlib import Path
import re
import secrets
import socket
import statistics
import subprocess
import sys
import tempfile
import time

import psycopg
import redis

if not __debug__:
    raise RuntimeError("Checks require Python assertions")

REV = "401581faee1ce0ddbc6294d7a34d916643664f04"
TAG = "sams-shop:" + REV
ID = "sha256:9e628f419bfbb55ff5f9dfd0cb000fd15506da0dbbf8dc2be65c66406504f139"
project = "audit6" + secrets.token_hex(6)
clock = time.monotonic
sleep = time.sleep


def run(*cmd, cwd=None, data=None, timeout=120, code=0, stderr=False):
    p = subprocess.run(cmd, cwd=cwd, input=data, timeout=timeout, capture_output=True)
    if p.returncode != code:
        raise RuntimeError(cmd[0], cmd[1], p.returncode)
    return (p.stdout + (p.stderr if stderr else b"")).decode(errors="replace").strip()


def docker(*args, **kwargs):
    return run("docker", *args, **kwargs)


def inspect(*names):
    return json.loads(docker("inspect", *names))


def wait(fn, seconds=45):
    end = clock() + seconds
    while clock() < end:
        try:
            result = fn()
            if result:
                return result
        except (OSError, client.HTTPException, psycopg.OperationalError, redis.ConnectionError):
            pass
        sleep(.05)
    raise TimeoutError(fn.__name__)


def http(port, path, cookie="", body=None):
    conn = client.HTTPConnection("127.0.0.1", port, timeout=25 if body else 3)
    try:
        conn.request("POST" if body is not None else "GET", path, body,
                     {"Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded",
                      "Authorization": "Bearer PrivateAuditToken", "X-Request-ID": "bad%0AInjected"})
        r = conn.getresponse()
        return (r.status, r.read(), r.getheader("X-Instance-ID"),
                r.getheader("Set-Cookie", "").split(";")[0], r.getheader("X-Request-ID"))
    finally:
        conn.close()


def ready(port):
    wait(lambda: http(port, "/health/ready")[0] == 200)


def available():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def fresh():
    tag = project + ":" + REV
    web = project + "-direct"
    with tempfile.TemporaryDirectory(prefix="shop6-") as tmp:
        root = Path(tmp) / "clone"
        run("git", "clone", "--no-local", ".", str(root))
        run("git", "checkout", "--detach", REV, cwd=root)
        assert not run("git", "status", "--porcelain", cwd=root)
        assert not (root / ".venv").exists()
        print("clone", run("git", "rev-parse", "HEAD", cwd=root), "clean, no venv")
        def script(name, *args):
            run("powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                "scripts/" + name + ".ps1", *args, cwd=root, timeout=1200)
            print(name, "exit=0")

        network = project + "-net"
        names = []
        built = False
        try:
            script("build", "-ImageName", project)
            built = True
            image = inspect(tag)[0]
            assert image["Config"]["Labels"]["org.opencontainers.image.revision"] == REV
            print("fresh", tag, image["Id"], image["Size"])
            print(docker("run", "--rm", tag, "python", "-m", "pip", "check"))
            deps = docker("run", "--rm", tag, "python", "-m", "pip", "freeze")
            pins = (root / "requirements.txt").read_text().splitlines()
            normalize = lambda v: v.lower().replace("_", "-")
            assert all("==" in line for line in pins)
            assert set(map(normalize, deps.splitlines())) == set(map(normalize, pins))
            print("exact pinned packages", len(pins))
            docker("network", "create", network)
            password = secrets.token_hex(24)
            env = Path(tmp) / "runtime"
            env.write_text(f"APP_ENV=test\nSECRET_KEY={secrets.token_hex(32)}\nPORT=8797\n"
                           f"DATABASE_URL=postgresql://postgres:{password}@pg/postgres\n"
                           "REDIS_URL=redis://cache:6379/0\nCELERY_BROKER_URL=redis://cache:6379/1\n")
            pg = Path(tmp) / "pg"
            pg.write_text("POSTGRES_PASSWORD=" + password + "\n")
            for alias, args in (("pg", ["--env-file", str(pg), "postgres:17.6"]),
                                ("cache", ["redis:7.4.2"])):
                names.append(docker("run", "-d", "--network", network, "--network-alias", alias, *args))
            for i in range(30):
                if subprocess.run(["docker", "exec", names[0], "pg_isready", "-U", "postgres"],
                                  timeout=10, capture_output=True).returncode == 0:
                    break
                sleep(1)
            for action in ("migrate", "seed"):
                docker("run", "--rm", "--network", network, "--env-file", str(env),
                       tag, "python", "admin.py", action)
            port = str(available())
            script("release", "-ImageName", project, "-EnvironmentFile", str(env),
                   "-HostPort", port, "-ContainerPort", "8797")
            release = json.loads((root / ".release/release.json").read_text(encoding="utf-8-sig"))
            assert release["imageId"] == image["Id"]
            script("run", "-ContainerName", web)
            names.append(web)
            docker("network", "connect", network, web)
            ready(int(port))
            assert inspect(web)[0]["Image"] == image["Id"]
            codes = [http(int(port), p)[0] for p in ("/", "/health/live", "/health/ready")]
            print("fresh release direct 8797", codes)
            assert codes == [200]*3
        finally:
            if names:
                docker("rm", "-fv", *names)
            if network in docker("network", "ls", "--format", "{{.Name}}").splitlines():
                docker("network", "rm", network)
            if built:
                docker("image", "rm", tag)

if __name__ == "__main__":
    fresh()
