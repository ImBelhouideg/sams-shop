import json
import re
import subprocess
import sys
from pathlib import Path

out = Path(".release/ci/reports")
out.mkdir(parents=True, exist_ok=True)
p = subprocess.run([sys.executable, "scripts/tests.py"], stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT)
match = re.search(rb"Ran (\d+) tests in ([\d.]+)s", p.stdout)
count = int(match[1]) if match else 0
passed = p.returncode == 0 and count >= 45 and re.search(rb"^OK\s*$", p.stdout, re.M) is not None
report = dict(exit=p.returncode, tests=count, passed=passed,
              seconds=float(match[2]) if match else None, python=sys.version.split()[0])
print(report)
(out / "tests.json").write_text(json.dumps(report, indent=2))
sys.exit(int(not passed))
