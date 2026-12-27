"""Scan a Docker save archive without mounting the Docker socket."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import os

scanner = "aquasec/trivy:0.74.0@sha256:62b1e65e8869bc4b4c6aa4fa2b21595256c7c2f6018a9d9ad61caf87187c1969"
work = Path(".release/ci").resolve()
out = work / "reports"
out.mkdir(parents=True, exist_ok=True)
sbom = work / "inventory.json"
raw = work / "private.json"
report = dict(scanner=scanner, timestamp=datetime.now(timezone.utc).isoformat(),
              passed=False, scan_exit=None, database="incomplete")
for path in (sbom, raw, out / "sbom.cdx.json"):
    path.unlink(missing_ok=True)


def run(*args):
    return subprocess.run(["docker", "run", "--rm", "-v", f"{work}:/work",
                           scanner, "--cache-dir", "/work/cache", "image",
                           "--no-progress", "--timeout", "8m", *args]).returncode


def scan():
    with (work / "image.tar").open("rb") as stream:
        report["archive_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    with tarfile.open(work / "image.tar") as archive:
        manifest, = json.load(archive.extractfile("manifest.json"))
        blob = archive.extractfile(manifest["Config"]).read()
        config = "sha256:" + hashlib.sha256(blob).hexdigest()
        revision = json.loads(blob)["config"]["Labels"]["org.opencontainers.image.revision"]
        report["revision"] = revision
        report["config_digest"] = config
        if os.getenv("GITHUB_SHA", revision) != revision or manifest["RepoTags"] != ["sams-shop:" + revision]:
            return
    report["db_exit"] = run("--download-db-only")
    if report["db_exit"]:
        return
    db = json.loads((work / "cache/db/metadata.json").read_bytes())
    report["database"] = db
    if datetime.fromisoformat(db["NextUpdate"]) <= datetime.now(timezone.utc):
        return
    args = ["--skip-db-update", "--input", "/work/image.tar"]
    report["scan_exit"] = run(*args, "--scanners", "vuln,secret", "--format", "json",
                              "--output", "/work/private.json")
    if report["scan_exit"]:
        return
    data = json.loads(raw.read_bytes())
    report["image"] = data["Metadata"]["ImageID"]
    if report["image"] != config:
        return
    results = data["Results"]
    report["secrets"] = sum(len(r.get("Secrets") or []) for r in results)
    issues = [{key: v.get(key, "") for key in ("VulnerabilityID", "PkgName",
               "InstalledVersion", "FixedVersion", "Severity")} for r in results
              for v in r.get("Vulnerabilities") or []]
    report["counts"] = dict(Counter(v["Severity"] + ("_fix" if v["FixedVersion"]
                                    else "_open") for v in issues))
    report["issues"] = issues
    report["blocking"] = sum(bool(v["FixedVersion"]) and v["Severity"] in ("HIGH", "CRITICAL")
                             for v in issues)
    if report["secrets"] or not {"os-pkgs", "lang-pkgs"} <= {r["Class"] for r in results}:
        return
    report["sbom_exit"] = run(*args, "--format", "cyclonedx", "--output", "/work/inventory.json")
    if report["sbom_exit"]:
        return
    inventory = json.loads(sbom.read_bytes())
    packages = [c.get("purl", "") for c in inventory["components"]]
    report["inventory"] = {k: sum(p.startswith("pkg:" + k + "/") for p in packages)
                           for k in ("deb", "pypi")}
    if inventory["bomFormat"] == "CycloneDX" and all(report["inventory"].values()):
        sbom.replace(out / "sbom.cdx.json")
        report["passed"] = report["blocking"] == 0


try:
    scan()
finally:
    raw.unlink(missing_ok=True)
    (out / "trivy.json").write_text(json.dumps(report, indent=2))
    print({k: v for k, v in report.items() if k != "issues"})
sys.exit(int(not report["passed"]))
