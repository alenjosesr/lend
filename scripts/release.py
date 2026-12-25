"""Release helper: one version everywhere, checked against the tag.

python scripts/release.py bump 0.2.0     set the version in every file
python scripts/release.py check 0.2.0    fail unless every file says 0.2.0
python scripts/release.py notes 0.2.0    print the changelog section for 0.2.0
python scripts/release.py tested COMMIT  wait until CI passed on COMMIT, on a Mac too
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = r"\d+\.\d+\.\d+(?:[-.]?(?:a|b|rc)\d+)?"
FILES = {
    "pyproject.toml": re.compile(rf'^(version = ")({VERSION})(")', re.M),
    "src/lend/__init__.py": re.compile(rf'^(__version__ = ")({VERSION})(")', re.M),
}


def versions(root: Path) -> dict:
    out = {}
    for rel, pattern in FILES.items():
        m = pattern.search((root / rel).read_text())
        out[rel] = m.group(2) if m else None
    return out


def check(root: Path, version: str) -> None:
    wrong = {rel: v for rel, v in versions(root).items() if v != version}
    if wrong:
        sys.exit(f"version {version} expected, found: {wrong}")
    if f"## [{version}]" not in (root / "CHANGELOG.md").read_text():
        sys.exit(f"CHANGELOG.md has no section for {version}")


def notes(root: Path, version: str) -> str:
    text = (root / "CHANGELOG.md").read_text()
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.M | re.S)
    if not m:
        sys.exit(f"CHANGELOG.md has no section for {version}")
    return m.group(1).strip() + "\n"


def bump(root: Path, version: str) -> None:
    if not re.fullmatch(VERSION, version):
        sys.exit(f"not a version: {version}")
    for rel, pattern in FILES.items():
        path = root / rel
        text, n = pattern.subn(rf"\g<1>{version}\g<3>", path.read_text())
        if n == 0:
            sys.exit(f"no version found in {rel}")
        if rel.endswith(".json"):
            json.loads(text)  # still valid
        path.write_text(text)


def verdict(runs: list[dict], jobs: list[dict]) -> str:
    """What CI says about a commit. The newest run comes first, and jobs are that run's."""
    if not runs or runs[0]["status"] != "completed":
        return "waiting"
    on_a_mac = [job["conclusion"] for job in jobs if "macos" in job["name"]]
    passed = runs[0]["conclusion"] == "success" and "success" in on_a_mac
    return "passed" if passed else "failed"


def _github(path: str) -> dict:
    url = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/{path}"
    done = subprocess.run(["gh", "api", url], capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def tested(commit: str, minutes: int = 45) -> None:
    end = time.monotonic() + minutes * 60
    while time.monotonic() < end:
        query = f"workflows/ci.yml/runs?head_sha={commit}&event=push&branch=main"
        runs = _github(query)["workflow_runs"]
        done = bool(runs) and runs[0]["status"] == "completed"
        jobs = _github(f"runs/{runs[0]['id']}/jobs?per_page=100")["jobs"] if done else []
        says = verdict(runs, jobs)
        if says == "passed":
            return print(f"CI passed on {commit[:7]}, on a Mac too: {runs[0]['html_url']}")
        if says == "failed":
            sys.exit(f"CI didn't pass on {commit[:7]}, on a Mac too: {runs[0]['html_url']}")
        print(f"CI hasn't finished on {commit[:7]}. Checking again in 20 seconds.", flush=True)
        time.sleep(20)
    sys.exit(f"CI didn't finish on {commit[:7]} in {minutes} minutes. Run this job again later.")


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[1] not in ("bump", "check", "notes", "tested"):
        sys.exit(__doc__)
    if sys.argv[1] == "tested":
        return tested(sys.argv[2])
    command, version = sys.argv[1], sys.argv[2].removeprefix("v")
    if command == "bump":
        bump(ROOT, version)
    elif command == "check":
        check(ROOT, version)
    else:
        sys.stdout.write(notes(ROOT, version))


if __name__ == "__main__":
    main()
