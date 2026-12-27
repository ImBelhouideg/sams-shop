import json
import re
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

out = Path(".release/ci/reports")
out.mkdir(parents=True, exist_ok=True)
p = subprocess.run([sys.executable, "-m", "pip_audit", "-r", "requirements.txt",
                    "--no-deps", "--disable-pip", "--format", "json",
                    "--progress-spinner", "off"], capture_output=True)
deps = json.loads(p.stdout or b"{}").get("dependencies", [])
pins = Path("requirements.txt").read_text().splitlines()


def normalize(name):
    return re.sub("[-_.]+", "-", name.lower())


expected = {(normalize(name), ver) for name, ver in (line.split("==") for line in pins)}
actual = {(normalize(d["name"]), d.get("version")) for d in deps
          if "skip_reason" not in d and "vulns" in d}
issues = {(d["name"], v["id"]): dict(package=d["name"], installed=d["version"],
          id=v["id"], aliases=v.get("aliases", []), fixes=v["fix_versions"])
          for d in deps for v in d.get("vulns", [])}
passed = bool(expected) and actual == expected and len(deps) == len(expected) and (
    p.returncode == int(bool(issues))) and not any(i["fixes"] for i in issues.values())
report = dict(scanner=version("pip-audit"), exit=p.returncode, checked=len(actual),
              passed=passed, issues=list(issues.values()))
print(report)
(out / "audit.json").write_text(json.dumps(report, indent=2))
sys.exit(int(not passed))
