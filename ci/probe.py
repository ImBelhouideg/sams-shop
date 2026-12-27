"""Sent via stdin to a running replica. No source mount or host port."""
import http.client
import os
import sys
import time

cookie = os.environ["PROBE_COOKIE"] if len(sys.argv) > 1 else ""


def request(host, path, body=None):
    global cookie
    conn = http.client.HTTPConnection(host, 8787, timeout=4)
    conn.request("GET" if body is None else "POST", path, body,
                 {"Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded"})
    response = conn.getresponse()
    content = response.read()
    if response.status != (200 if body is None else 302):
        raise RuntimeError(path)
    cookie = (response.getheader("Set-Cookie") or cookie).split(";")[0]
    return content, response.getheader("X-Request-ID")


if not cookie:
    for host in ("first", "second"):
        for attempt in range(40):
            try:
                request(host, "/health/ready")
                break
            except (OSError, RuntimeError):
                time.sleep(1)
        else:
            raise TimeoutError(host)
        request(host, "/health/live")
        request(host, "/")
    request("first", "/cart/add/1", "")
if b"Canvas Tote Bag" not in request("second", "/cart")[0]:
    raise RuntimeError("cart")
if len(sys.argv) == 1:
    print(cookie)
else:
    print(request("second", "/checkout", "customer_name=Synthetic&customer_email=ci%40example.test")[1])
