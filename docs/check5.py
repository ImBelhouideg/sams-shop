"""Check release layers and runtime logs without printing secrets."""
import gzip
import json
import http.client
import secrets
import urllib.parse
import os
import pathlib
import subprocess
import tarfile

tag = os.environ["SAM_SHOP_IMAGE"]
values = set()
for stage in ("dev", "prod"):
    for line in pathlib.Path(".env." + stage).read_text(encoding="utf-8-sig").splitlines():
        key, _, value = line.partition("=")
        if key in {"SECRET_KEY", "DATABASE_URL", "POSTGRES_PASSWORD", "EMAIL_PASSWORD"} and value:
            values.add(value.encode())


def check(data):
    if any(v in data for v in values):
        raise ValueError("runtime value found")


with subprocess.Popen(["docker", "save", tag], stdout=subprocess.PIPE) as proc:
    with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
        count = 0
        for entry in archive:
            if entry.isfile():
                data = archive.extractfile(entry).read()
                if data.startswith(b"\x1f\x8b"):
                    data = gzip.decompress(data)
                check(data)
                count += 1
    assert proc.wait() == 0
    print("checked archive files", count)

for stage, port in (("dev", 18091), ("prod", 18092)):
    nonce = secrets.token_hex(16)
    values.add(nonce.encode())
    probe = "redis://user:" + nonce + "@test.invalid/1"
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
    conn.request("GET", "/?" + urllib.parse.urlencode({"connection": probe, "password": nonce}),
                 headers={"X-Request-ID": "bad%0A" + nonce, "Authorization": "Bearer " + nonce})
    response = conn.getresponse()
    response.read()
    assert response.status == 200 and nonce not in response.getheader("X-Request-ID")
    conn.close()
    for service in ("web-1", "web-2", "worker-1", "dispatcher-1", "nginx-1"):
        name = "shop5" + stage + "-" + service
        logs = subprocess.check_output(["docker", "logs", name], stderr=subprocess.STDOUT)
        check(logs)
        native = [s for s in logs.splitlines() if s.strip() and not s.startswith(b"{")]
        print(name, "native lines", len(native))
        assert not any(v in logs for v in (b"postgresql://", b"redis://", b"sam_shop_session", b"privateProbe"))
        for line in logs.splitlines():
            if line.startswith(b"{"):
                json.loads(line)
