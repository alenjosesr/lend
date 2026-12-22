"""Compares Lend's speed with tinyproxy's on this computer: uv run scripts/speed.py

Needs curl and tinyproxy. Everything stays on this computer.
"""

import asyncio
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SIZE, ME = 1_500_000_000, "127.0.0.1"
sys.path.insert(0, str(Path(__file__).parent.parent / "tests"))


async def site() -> None:
    async def serve(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(f"HTTP/1.1 200 OK\r\nContent-Length: {SIZE}\r\n\r\n".encode())
        block = bytes(1_000_000)
        for _ in range(SIZE // len(block)):
            writer.write(block)
            await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, ME, 0)
    print(server.sockets[0].getsockname()[1], flush=True)
    await server.serve_forever()


async def lend() -> None:
    from fakes import FakeSystem

    from lend.engine.proxy import Proxy
    from lend.engine.setup import Setup
    from lend.policy.approval import Approvals
    from lend.settings import Settings

    system = FakeSystem()
    system.hardware = {ME: "6a:00:5e:00:53:01"}
    approvals = Approvals(system, Settings(), system.clock, lambda _: None)
    approvals.approve(ME, "speed")
    # Only here may a "phone" reach this computer itself: that's where the test site is.
    proxy = Proxy(system, approvals, Setup(system.clock), blocked=lambda *_: False)
    await proxy.start(ME, 0)
    proxy.sharing = True
    print(proxy.port, flush=True)
    await asyncio.Event().wait()


def start(part: str) -> tuple[subprocess.Popen, int]:
    process = subprocess.Popen([sys.executable, __file__, part], stdout=subprocess.PIPE, text=True)
    return process, int(process.stdout.readline())


def main() -> int:
    web, web_port = start("site")
    ours, our_port = start("lend")
    with tempfile.TemporaryDirectory() as folder:
        config = Path(folder) / "tinyproxy.conf"
        their_port = our_port + 1
        config.write_text(f"Port {their_port}\nListen {ME}\nAllow {ME}\nLogLevel Critical\n")
        theirs = subprocess.Popen(["tinyproxy", "-d", "-c", str(config)], stdout=subprocess.DEVNULL)
        time.sleep(1)
        best = {}
        try:
            for name, port in [("Lend", our_port), ("tinyproxy", their_port)] * 3:
                done = subprocess.run(
                    ["curl", "-sfp", "-x", f"http://{ME}:{port}", "-o", os.devnull,
                     "-w", "%{speed_download} %{size_download}", f"http://{ME}:{web_port}/"],
                    capture_output=True, text=True, check=True,
                )  # fmt: skip
                speed, size = done.stdout.split()
                assert int(size) == SIZE, f"{name} delivered {size} bytes"
                best[name] = max(best.get(name, 0), int(speed) * 8 / 1e9)
            memory = subprocess.run(
                ["ps", "-o", "rss=", "-p", str(ours.pid)], capture_output=True, text=True
            )
        finally:
            for process in (web, ours, theirs):
                process.terminate()
    for name, speed in best.items():
        print(f"{name}: {speed:.1f} Gbit/s")
    megabytes = int(memory.stdout) / 1024
    print(f"Lend's memory: {megabytes:.0f} MB")
    good = best["Lend"] >= 0.8 * best["tinyproxy"] and megabytes < 100
    print("Good" if good else "Too slow or too big")
    return 0 if good else 1


if __name__ == "__main__":
    parts = {"site": site, "lend": lend}
    if len(sys.argv) > 1:
        asyncio.run(parts[sys.argv[1]]())
    else:
        sys.exit(main())
