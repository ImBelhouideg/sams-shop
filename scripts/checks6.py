"""Isolate output to avoid emitting raw diagnostics or sensitive values."""
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile

from fresh6 import TAG, docker, run


def security():
    scanner = "zricethezav/gitleaks:v8.30.0"
    print(docker("run", "--rm", "--network", "none", scanner, "version"))
    with tempfile.TemporaryDirectory(prefix="shop6-index-") as folder:
        run("git", "checkout-index", "--all", "--prefix=" + Path(folder).as_posix() + "/")
        for scope, path, args in [
            ("staged", Path.cwd(), ["git", "--pre-commit", "--staged"]),
            ("tracked", Path(folder), ["dir"]),
            ("history", Path.cwd(), ["git", "--log-opts=--all --full-history"]),
        ]:
            out = docker("run", "--rm", "--network", "none", "--mount",
                         f"type=bind,source={path},target=/repo,readonly", "-w", "/repo",
                         scanner, *args, "--redact", ".", stderr=True)
            assert "no leaks found" in out
            print(scope, "exit=0 no leaks", re.findall(r"\d+ commits scanned", out))
    os.environ["SAM_SHOP_IMAGE"] = TAG
    print(run(sys.executable, "docs/check5.py", timeout=240))


def regression():
    print(run(sys.executable, "-m", "pip", "check"))
    result = run(sys.executable, "scripts/tests.py", timeout=420, stderr=True)
    match = re.search(r"Ran (\d+) tests in [\d.]+s", result)
    assert match and int(match[1]) >= 40 and "OK" in result
    print(match[0], "exit=0")


if __name__ == "__main__":
    {"security": security, "regression": regression}[sys.argv[1]]()
