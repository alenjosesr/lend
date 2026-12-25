"""Tries all of Lend with separate computers, played by containers.

    uv run tests/e2e/run.py

A Mac, a phone, a stranger, a work site that only the VPN reaches, and a normal site. The
networks have no way out, so nothing here touches this computer's network, its VPN or the
internet. Needs podman (or docker) and the python:3.13-slim image.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGES = next((ROOT / ".venv/lib").glob("python*/site-packages"))
IMAGE = "docker.io/library/python:3.13-slim"
TOOL = shutil.which(os.environ.get("LEND_E2E_TOOL", "podman")) or shutil.which("docker")
NETWORKS = {"home": "10.231.1", "work": "10.231.2", "web": "10.231.3"}
COMPUTERS = ["mac", "phone", "stranger", "worksite", "website"]
SITE = """
import http.server, sys
class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"lend" * (16 << 20) if self.path == "/big" else sys.argv[1].encode() + b"\\n"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *_): pass
class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 256
Server(("", 80), Site).serve_forever()
"""


def tool(*command: str, check: bool = True) -> str:
    done = subprocess.run([TOOL, *command], capture_output=True, text=True, timeout=90)
    if check and done.returncode:
        sys.exit(f"{' '.join(command[:4])}: {done.stderr or done.stdout}")
    return done.stdout


def start(name: str, networks: dict[str, str], *command: str, names: dict | None = None) -> None:
    """`networks` gives this computer's last number on each one."""
    (first, number), *others = networks.items()
    hosts = [f"--add-host={host}:{ip}" for host, ip in (names or {}).items()]
    tool(
        "create", "--name", f"lend-e2e-{name}", "--pull=never",
        "--network", f"lend-e2e-{first}", "--ip", f"{NETWORKS[first]}.{number}", *hosts,
        "-v", f"{ROOT}/src:/app:ro", "-v", f"{PACKAGES}:/packages:ro",
        "-v", f"{ROOT}/tests/e2e:/e2e:ro", "-e", "PYTHONPATH=/app:/packages",
        "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "LEND_FOLDER=/tmp/lend", IMAGE, *command,
    )  # fmt: skip
    for network, number in others:
        ip = f"{NETWORKS[network]}.{number}"
        tool("network", "connect", "--ip", ip, f"lend-e2e-{network}", f"lend-e2e-{name}")
    tool("start", f"lend-e2e-{name}")


def on(name: str, *command: str) -> str:
    return tool("exec", f"lend-e2e-{name}", *command)


def ask(action: str, **values) -> dict:
    code = (
        "import json,sys; from lend import control; v=json.loads(sys.argv[2]); "
        "print(json.dumps(control.call(control.folder(), sys.argv[1], **v)))"
    )
    return json.loads(on("mac", "python", "-c", code, action, json.dumps(values)))


def clean_up() -> None:
    """Only what this script makes. Its names all start with lend-e2e."""
    tool("rm", "-f", "-t", "0", *(f"lend-e2e-{name}" for name in COMPUTERS), check=False)
    tool("network", "rm", *(f"lend-e2e-{name}" for name in NETWORKS), check=False)


def main() -> int:
    results: list[str] = []

    def report(text: str) -> None:
        print(text, end="", flush=True)
        results.extend(text.splitlines())

    for name, start_of in NETWORKS.items():
        tool("network", "create", "--internal", "--subnet", f"{start_of}.0/24", f"lend-e2e-{name}")
    work, web = f"{NETWORKS['work']}.3", f"{NETWORKS['web']}.3"
    names = {"work.test": work, "web.test": web, "stranger": f"{NETWORKS['home']}.5"}
    mac = {"mac": f"{NETWORKS['home']}.2"}
    start("worksite", {"work": 3}, "python", "-c", SITE, "work site")
    start("website", {"web": 3}, "python", "-c", SITE, "normal site")
    start(
        "mac", {"home": 2, "work": 2, "web": 2}, "python", "/e2e/mac.py", "engine",
        *(f"{net}.2" for net in NETWORKS.values()), names={**names, **mac},
    )  # fmt: skip
    start("phone", {"home": 4}, "sleep", "300", names=mac)
    start("stranger", {"home": 5}, "sleep", "300", names=mac)

    screen = subprocess.Popen(
        [TOOL, "exec", "lend-e2e-mac", "python", "/e2e/mac.py", "screen"],
        stdout=subprocess.PIPE, text=True,
    )  # fmt: skip
    for line in screen.stdout:  # Ends if the screen gives up, which it does by itself.
        report(line)
        if line == "screen: showed the code\n":
            break
    else:
        return 1
    report(on("phone", "python", "/e2e/phone.py", "before", work))
    path = ask("token")["url"].split(":8899")[1]
    words = on("phone", "python", "/e2e/phone.py", "scan", path).strip()
    on("mac", "python", "-c", f"open('/tmp/words','w').write({words!r})")
    report(on("phone", "python", "/e2e/phone.py", "allowed"))
    report(on("stranger", "python", "/e2e/phone.py", "stranger"))
    recent = dict(ask("watch")["recent"])
    right = recent.get("work.test") is True and recent.get("web.test") is False
    report(("ok    " if right else "FAILED ") + "each site is labelled VPN or Wi-Fi correctly\n")
    on("mac", "touch", "/tmp/finish")
    report(screen.communicate(timeout=60)[0])
    report(on("phone", "python", "/e2e/phone.py", "off"))
    left = ask("watch")
    clear = not left["recent"] and left["status"]["state"] == "off"
    report(("ok    " if clear else "FAILED ") + "the list of sites is forgotten\n")
    log = on("mac", "sh", "-c", "cat /tmp/lend/*.log 2>/dev/null; true") + tool(
        "logs", "lend-e2e-mac"
    )
    report(("FAILED " if ".test" in log else "ok    ") + "no site names in the logs\n")
    failed = [line for line in results if line.startswith("FAILED")]
    good = sum(line.startswith("ok") for line in results)
    print(f"\n{good} passed, {len(failed)} failed")
    return 1 if failed or "screen: closed with 0" not in results else 0


if __name__ == "__main__":
    if not TOOL:
        sys.exit("This needs podman or docker.")
    clean_up()
    try:
        sys.exit(main())
    finally:
        clean_up()
