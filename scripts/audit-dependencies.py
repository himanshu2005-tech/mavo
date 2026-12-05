"""Query OSV for installed Python or locked Rust dependencies. Sends names/versions only.

This finds known advisories, not all vulnerabilities. An unavailable service is a failed
check, never a clean result. Run with the backend virtualenv so its installed packages
are audited. Repository files, credentials and user data are never uploaded.
"""

import argparse
import importlib.metadata
import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ecosystem", choices=["python", "rust"])
    parser.add_argument("--target", help="Optional Rust target; default audits every locked platform")
    parser.add_argument("--cargo", default=shutil.which("cargo") or "cargo")
    args = parser.parse_args()
    if args.ecosystem == "python":
        packages = sorted({(d.metadata["Name"], d.version) for d in importlib.metadata.distributions() if d.metadata["Name"].lower() != "mavo-backend"})
        ecosystem = "PyPI"
    else:
        lock = Path(__file__).resolve().parents[1] / "src-tauri" / "Cargo.lock"
        data = tomllib.loads(lock.read_text(encoding="utf-8"))
        packages = {(d["name"], d["version"]) for d in data["package"] if d.get("source", "").startswith("registry+")}
        if args.target:
            tree = subprocess.run([args.cargo, "tree", "--manifest-path", str(lock.with_name("Cargo.toml")), "--locked", "--target", args.target, "--prefix", "none", "--format", "{p}", "--edges", "normal,build"], capture_output=True, text=True, check=True)
            selected = set(re.findall(r"^([\w-]+) v([^\s]+)", tree.stdout, re.MULTILINE))
            if not selected:
                raise RuntimeError("No target dependency graph was returned")
            packages &= selected
        packages = sorted(packages)
        ecosystem = "crates.io"
    findings = []
    with httpx.Client(timeout=60, follow_redirects=False) as client:
        for offset in range(0, len(packages), 200):
            batch = packages[offset:offset + 200]
            response = client.post("https://api.osv.dev/v1/querybatch", json={"queries": [{"package": {"name": name, "ecosystem": ecosystem}, "version": version} for name, version in batch]})
            response.raise_for_status()
            results = response.json()["results"]
            if len(results) != len(batch):
                raise RuntimeError("Incomplete advisory response")
            for (name, version), result in zip(batch, results, strict=True):
                ids = [v["id"] for v in result.get("vulns", [])]
                if ids:
                    findings.append({"name": name, "version": version, "advisories": ids})
    print(json.dumps({"ecosystem": ecosystem, "target": args.target, "packages_checked": len(packages), "findings": findings}, indent=2))
    return 1 if findings else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (httpx.HTTPError, ValueError, KeyError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"Advisory check could not complete ({type(exc).__name__}).", file=sys.stderr)
        sys.exit(2)
