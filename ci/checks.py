"""Run from the repository root after staging the intended changes."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

lint = "rhysd/actionlint:1.7.9@sha256:a0383f60d92601e2694e24b24d37df7b6a40bed7cedbc447611c50009bf02d94"
gl = "zricethezav/gitleaks:v8.30.0@sha256:691af3c7c5a48b16f187ce3446d5f194838f91238f27270ed36eef6359a574d9"
out = Path(".release/ci/reports")
out.mkdir(parents=True, exist_ok=True)
root = Path.cwd()
report = dict(gitleaks=gl, actionlint=lint,
              head=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
              commits=int(subprocess.check_output(["git", "rev-list", "--count", "--all"])))
codes = {}
with tempfile.TemporaryDirectory() as folder:
    subprocess.run(["git", "checkout-index", "--all", "--prefix=" + Path(folder).as_posix() + "/"],
                   check=True)
    for name, source, tool, args in [
        ("workflow", root, lint, [".github/workflows/ci.yml"]),
        ("staged", root, gl, ["git", "--pre-commit", "--staged", "--redact", "."]),
        ("tracked", folder, gl, ["dir", "--redact", "."]),
        ("history", root, gl, ["git", "--log-opts=--all --full-history", "--redact", "."]),
    ]:
        result = subprocess.run(["docker", "run", "--rm", "--network", "none",
                                 "-v", f"{source}:/repo:ro", "-w", "/repo", tool, *args])
        codes[name] = result.returncode
report["exit"] = codes
print(codes)
(out / "checks.json").write_text(json.dumps(report, indent=2))
sys.exit(int(any(codes.values())))
