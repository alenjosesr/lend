#!/usr/bin/env python3
"""Lend phase 0: THROWAWAY test of how an iPhone treats the proxy (ADR 0001, section 13).

Control page: http://127.0.0.1:8898   Proxy, for scanned phones only: <Wi-Fi address>:8899
Stops by itself after 90 minutes. Visited sites stay in memory; results.json holds only
your answers and timings.
"""
import asyncio, html, ipaddress, json, pathlib, re, secrets, socket, subprocess, sys, tempfile, time

HERE = pathlib.Path(__file__).parent
PORT, CONTROL = 8899, 8898
HOLD_HOST, REFUSE_HOST, LIST_HOST = "example.com", "example.net", "example.org"
HOLD, REFUSE = {HOLD_HOST, "www." + HOLD_HOST}, {REFUSE_HOST, "www." + REFUSE_HOST}
TOKEN = secrets.token_urlsafe(16)


def run(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout.strip()


WIFI = next((i for i in ("en0", "en1") if run("ipconfig", "getifaddr", i)), None)
if not WIFI:
    sys.exit("Connect this Mac to Wi-Fi first.")
IP = run("ipconfig", "getifaddr", WIFI)
NAME = run("scutil", "--get", "LocalHostName") + ".local"

S = {"mode": "normal", "list": "everything", "approved": {}, "events": [], "seen": {}, "pac": [],
     "answers": {}, "off_until": 0, "list_changed": None, "facts": {}, "arrived": [], "refused": 0, "variant": "a", "offhits": 0, "style": "reset"}
held, tunnels = set(), set()
release = asyncio.Event()
server = None


def log(text):
    S["events"] = ([time.strftime("%H:%M:%S ") + text] + S["events"])[:40]


def fact(key, value):
    S["facts"][key] = value
    save()


def save():
    (HERE / "results.json").write_text(json.dumps({"answers": S["answers"], "facts": S["facts"]}, indent=2))


# ---- network facts ----
def interfaces():
    out, name = [], ""
    for line in run("ifconfig").splitlines():
        if m := re.match(r"(\w+):", line):
            name = m[1]
        elif m := re.match(r"\s+inet (\S+)(?: --> \S+)? netmask (0x\w+)", line):
            out.append((name, ipaddress.ip_interface(f"{m[1]}/{bin(int(m[2], 16)).count('1')}")))
        elif m := re.match(r"\s+inet6 ([0-9a-f:]+)(?:%\w+)? prefixlen (\d+)", line):
            out.append((name, ipaddress.ip_interface(f"{m[1]}/{m[2]}")))
    return out


def allowed(addr):
    a = ipaddress.ip_address(addr.split("%")[0])
    a = getattr(a, "ipv4_mapped", None) or a
    if a.is_loopback or a.is_link_local or a.is_multicast or a.is_unspecified or str(a) == "255.255.255.255":
        return False
    for name, i in interfaces():
        if a == i.ip or (name.startswith("en") and a.version == i.version and a in i.network):
            return False
    return True


def mac_of(ip):
    m = re.search(r" at (\S+) on", run("arp", "-n", ip))
    return m[1] if m else None


macs = {}


def is_approved(ip):
    if ip not in S["approved"]:
        mac = mac_of(ip)
        if mac and mac in S["approved"].values():
            log("The phone's IP address changed. Still approved.")
            fact("G5 phone changed IP address", True)
            S["approved"] = {ip: mac}
            macs[ip] = (time.time(), mac)
            return True
        S["refused"] += 1
        if S["refused"] in (1, 10, 100):
            log("Refused a device that hasn't scanned the code")
        return False
    if time.time() - macs.get(ip, (0,))[0] > 30:
        macs[ip] = (time.time(), mac_of(ip))
        if macs[ip][1] != S["approved"][ip]:
            log("The phone's hardware address changed. Scan again.")
            fact("G6 hardware address", "changed during the test")
            del S["approved"][ip]
            return False
    return True


async def connect(host, port):
    """Look up once, keep only allowed addresses, connect to one of those."""
    infos = await asyncio.wait_for(
        asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM), 10)
    good = [i[4][0] for i in infos if allowed(i[4][0])]
    if not good:
        raise PermissionError("blocked address")
    err = None
    for a in good[:4]:
        try:
            return await asyncio.wait_for(asyncio.open_connection(a, port), 5)
        except (OSError, asyncio.TimeoutError) as e:
            err = e
    raise err


def path_used(writer):
    local = writer.get_extra_info("sockname")[0].split("%")[0]
    name = next((n for n, i in interfaces() if str(i.ip) == local), "?")
    return "VPN" if name.startswith(("utun", "ipsec", "ppp")) else "Wi-Fi"


# ---- proxy ----
def pac():
    both = "" if S["variant"] == "b" else f"PROXY {NAME}:{PORT}; "
    via = f"PROXY {IP}:{PORT}; {both}DIRECT"
    rule = f'return "{via}";' if S["list"] == "everything" else \
        f'if (host === "{HOLD_HOST}" || host === "{REFUSE_HOST}") return "{via}"; return "DIRECT";'
    net = next(i.network for n, i in interfaces() if n == WIFI and i.version == 4)
    return ('function FindProxyForURL(url, host) {\n'
            '  if (isPlainHostName(host) || dnsDomainIs(host, ".local")) return "DIRECT";\n'
            f'  if (/^[0-9.]+$/.test(host) && isInNet(host, "{net.network_address}", "{net.netmask}")) return "DIRECT";\n'
            f'  {rule}\n}}\n')


def reply(writer, status, body="", kind="text/html"):
    data = body.encode()
    writer.write((f"HTTP/1.1 {status}\r\nContent-Type: {kind}; charset=utf-8\r\nContent-Length: {len(data)}\r\n"
                  "Cache-Control: no-store\r\nConnection: close\r\n\r\n").encode() + data)


async def pump(r, w):
    try:
        while data := await asyncio.wait_for(r.read(65536), 600):
            w.write(data)
            await w.drain()
    except (OSError, asyncio.TimeoutError):
        pass
    finally:
        w.close()


async def phone(reader, writer):
    ip = writer.get_extra_info("peername")[0]
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
        method, target, _ = head.split(b"\r\n")[0].decode("latin-1").split(" ")
        if target.startswith("/"):
            return await page(writer, ip, head, target)
        if S["mode"] == "off":
            # Off still answers, by hanging up at once. A closed port is ignored by a Mac in
            # stealth mode, and the phone would stall instead of using its own internet.
            S["offhits"] += 1
            if S["style"] == "close":      # close normally, having read the request
                return
            return writer.transport.abort()
        if not is_approved(ip):
            return reply(writer, "403 Forbidden")
        await proxy(reader, writer, method, target, head)
    except (OSError, ValueError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        pass
    finally:
        try:
            await writer.drain()
        except OSError:
            pass
        writer.close()


async def proxy(reader, writer, method, target, head):
    if method == "CONNECT":
        host, port = target.rsplit(":", 1)
    else:
        m = re.match(r"http://([^/:]+)(?::(\d+))?(/.*)?$", target)
        if not m:
            return reply(writer, "400 Bad Request")
        host, port = m[1], m[2] or 80
    host = host.strip("[]").lower()
    S["arrived"] = (S["arrived"] + [host])[-200:]
    if host in REFUSE and S["mode"] == "refuse":
        log(f"Refused {host}. Did the page load on the phone anyway?")
        return reply(writer, "403 Forbidden")
    if host in HOLD and S["mode"] == "hold":
        start = time.time()
        log(f"Holding {host}")
        held.add(writer)
        S["facts"]["G2 held requests"] = S["facts"].get("G2 held requests", 0) + 1
        gone = asyncio.create_task(reader.read(1))
        freed = asyncio.create_task(release.wait())
        await asyncio.wait({gone, freed}, return_when=asyncio.FIRST_COMPLETED)
        held.discard(writer)
        waited = round(time.time() - start, 1)
        if gone.done():
            freed.cancel()
            log(f"The phone gave up after {waited}s")
            return fact("G2 phone gave up after seconds", waited)
        gone.cancel()
        await asyncio.gather(gone, return_exceptions=True)
        log(f"Continued the held request after {waited}s")
        fact("G2 continued after seconds", waited)
    try:
        up_r, up_w = await connect(host, int(port))
    except PermissionError:
        return reply(writer, "403 Forbidden")
    except (OSError, asyncio.TimeoutError):
        log("A site could not be reached from this Mac")
        return reply(writer, "502 Bad Gateway")
    via = path_used(up_w)
    S["seen"].pop(host, None)
    S["seen"][host] = via
    while len(S["seen"]) > 25:
        S["seen"].pop(next(iter(S["seen"])))
    S["facts"]["G1 requests through the Mac"] = S["facts"].get("G1 requests through the Mac", 0) + 1
    if via == "VPN":
        S["facts"]["G1 a site used the VPN"] = True
    if method == "CONNECT":
        writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
    else:
        lines = [l for l in head.split(b"\r\n")[1:-2]
                 if not l.lower().startswith((b"connection:", b"proxy-"))]
        path = (re.match(r"http://[^/]+(/.*)?$", target)[1] or "/").encode()
        up_w.write(method.encode() + b" " + path + b" HTTP/1.1\r\n" + b"\r\n".join(lines) + b"\r\nConnection: close\r\n\r\n")
    pair = (host, writer, up_w)
    tunnels.add(pair)
    await asyncio.gather(pump(reader, up_w), pump(up_r, writer))
    tunnels.discard(pair)


def cut(*hosts):
    for h, a, b in list(tunnels):
        if not hosts or h in hosts:
            a.transport.abort()
            b.transport.abort()


PHONE = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1"><title>Lend test</title>
<style>body{font:17px/1.5 -apple-system;background:#0a0c0b;color:#d7dccf;padding:20px;max-width:560px;margin:auto}
h1{color:#f2f5ec}button{display:block;background:#b6ff4a;color:#0a0c0b;padding:14px;border-radius:12px;margin:10px 0;
text-align:center;font:600 17px -apple-system;width:100%;border:0}button:disabled{opacity:.4}input{width:100%;box-sizing:border-box;font:15px Menlo;padding:12px;
background:#121813;color:#b6ff4a;border:1px solid #26302a;border-radius:10px}li{margin:6px 0}</style>"""


# Runs on the phone. Each probe loads a page nobody else uses, and the Mac says if the request arrived.
PROBE = r"""
const $=i=>document.getElementById(i),wait=s=>new Promise(r=>setTimeout(r,s*1000)),FAST=location.search=="?fast"
const mac=async p=>{for(let i=0;i<40;i++){try{const c=new AbortController();setTimeout(()=>c.abort(),4000)
  const r=await fetch(T+p,{cache:"no-store",signal:c.signal});if(r.ok)return await r.json()}catch{}await wait(1)}throw Error("The Mac stopped answering")}
const probe=async(host,limit)=>{const c=new AbortController(),t=Date.now(),k=setTimeout(()=>c.abort(),limit*1000);let ok=true
  try{await fetch("https://"+host+"/?"+Math.random(),{mode:"no-cors",cache:"no-store",signal:c.signal})}catch{ok=false}
  clearTimeout(k);return{ok,secs:((Date.now()-t)/1000).toFixed(1)}}
const say=(t,c)=>{const l=document.createElement("li");l.textContent=t;l.style.color=c||"#b6ff4a";$("res").append(l)}
const report=async(name,host,r)=>{const n=(await mac("arrived")).filter(h=>h==host).length
  await mac("report/"+name+"/"+(r.ok?"loaded":"failed")+"-"+r.secs+"/"+n);return n}
const BAD="#ff7a6b"
$("go").onclick=async()=>{$("go").disabled=true;$("res").textContent="";try{let r,n
  $("out").textContent="1 of 5: is this phone using the Mac?"
  await mac("mode/normal");r=await probe("example.org",15);n=await report("normal","example.org",r)
  if(!n){say("This phone is NOT using the Mac"+(r.ok?" (pages load over its own internet)":""),BAD)
    $("out").textContent="Check Settings → Wi-Fi → ⓘ → Configure Proxy → Automatic, with the address above, and Save. If it is already set, turn off iCloud Private Relay (Settings → your name → iCloud) and any VPN on this phone, then turn Wi-Fi off and on. Then run the test again.";return}
  say("Using the Mac: yes")
  $("out").textContent="2 of 5: VPN dropped. This one waits on purpose."
  await mac("mode/hold");r=await probe("www.example.com",FAST?6:40);n=await report("hold","www.example.com",r)
  r.ok?say("Held site LOADED after "+r.secs+"s. Reached the Mac: "+n,BAD):say("Held site stayed blocked")
  $("out").textContent="3 of 5: VPN comes back"
  await mac("mode/hold");const p=probe("example.com",25);await wait(5);await mac("mode/normal");r=await p;n=await report("back","example.com",r)
  r.ok&&r.secs>=4?say("Waited, then loaded by itself"):say((r.ok?"Loaded too early, ":"Did not load, ")+r.secs+"s",BAD)
  $("out").textContent="4 of 5: refused instead of held"
  await mac("mode/refuse");r=await probe("www.example.net",15);await report("refuse","www.example.net",r);say("Refused site "+(r.ok?"loaded anyway, as expected":"stayed blocked"));await mac("mode/normal")
  $("out").textContent="5 of 5: Lend turned off"
  await mac("off");await wait(1);r=await probe("www.example.org",12);await report("off","www.example.org",r)
  r.ok?say("Lend off: normal internet after "+r.secs+"s"):say("Lend off: no internet within 12s",BAD)
  $("out").textContent="Finished. Tell Claude the test is done."
}catch(e){$("out").textContent="Stopped: "+e.message;}finally{$("go").disabled=false}}
$("offs").onclick=async()=>{$("offs").disabled=true;$("res").textContent="";try{
  const v=(await mac("variant"))[0],NAMES={reset:"Cut off",close:"Closed politely",shut:"Door shut"};let k=0
  for(const style of ["reset","close","shut"]){k++
    $("out").textContent=k+" of 3: is this phone using the Mac?"
    await mac("mode/normal");let r=await probe("example.org",20),n=await report("on"+v+style,"example.org",r)
    say(NAMES[style]+". Before: "+(n?"using the Mac":r.ok?"NOT using the Mac":"no internet"),n?"":BAD)
    $("out").textContent=k+" of 3: "+NAMES[style]+". Up to 45 seconds."
    await mac("off/42/"+style);await wait(1);const t=[]
    for(const host of ["www.example.org","www.example.net"]){r=await probe(host,20);t.push(r)
      say("Off, load "+t.length+": "+(r.ok?"":"FAILED after ")+r.secs+"s",r.ok&&r.secs<5?"":BAD)}
    await mac("mode/normal");const hits=(await mac("variant"))[1]
    for(let i=0;i<2;i++)await mac("report/off"+v+style+"xy"[i]+"/"+(t[i].ok?"loaded":"failed")+"-"+t[i].secs+"/"+hits)
  }
  $("out").textContent="Finished. Tell Claude the test is done."
}catch(e){$("out").textContent="Stopped: "+e.message}finally{$("offs").disabled=false}}
if(FAST)$("go").click()
if(location.search=="?off")$("offs").click()
"""


async def page(writer, ip, head, target):
    host = next((l.split(b":", 1)[1].strip().decode("latin-1").lower() for l in head.split(b"\r\n")
                 if l.lower().startswith(b"host:")), "")
    if host not in (f"{NAME.lower()}:{PORT}", f"{IP}:{PORT}"):
        return reply(writer, "403 Forbidden")
    if target.split("?")[0] == f"/s/{TOKEN}":
        S["approved"] = {ip: mac_of(ip)}
        macs[ip] = (time.time(), S["approved"][ip])
        log("Phone scanned and approved")
        fact("G1 setup page opened by", "name" if host.startswith(NAME.lower()) else "IP address")
        base = NAME if host.startswith(NAME.lower()) else IP
        return reply(writer, "200 OK", PHONE + f"""<h1>Lend test</h1><p>Copy this address:</p>
<input readonly value="http://{base}:{PORT}/lend.pac" onclick="this.setSelectionRange(0,999)">
<ol><li>Settings → Wi-Fi → ⓘ next to this network<li>Configure Proxy → <b>Automatic</b><li>Paste it → <b>Save</b></ol>
<button id=offs>Test turning off</button><p id=out>Takes 1 to 3 minutes. Keep this page open.</p><button id=go hidden style="display:none">Run the first test</button><ol id=res></ol>
<p>When finished, set Configure Proxy back to <b>Off</b>.</p>
<script>const T="/s/{TOKEN}/";""" + PROBE + "</script>")
    if target.startswith(f"/s/{TOKEN}/") and is_approved(ip):   # the phone's own test
        what = target.split("/")[3:]
        if what[0] == "mode" and what[1] in ("normal", "hold", "refuse"):
            if not (what[1] == "normal" and S["mode"] == "hold"):   # keep the count while releasing
                S["arrived"] = []
            await set_mode(what[1])
        elif what[0] == "off":
            S["arrived"] = []
            reply(writer, "200 OK", "[]", "application/json")
            await writer.drain()
            S["offhits"] = 0
            S["style"] = what[2] if len(what) > 2 and what[2] in ("reset", "close", "shut") else "reset"
            return await set_mode("off", int(what[1]) if len(what) > 1 and what[1].isdigit() else 15)
        elif what[0] == "variant":
            return reply(writer, "200 OK", json.dumps([S["variant"], S["offhits"]]), "application/json")
        elif what[0] == "report" and re.fullmatch(r"[a-z]+", what[1]) and re.fullmatch(r"(loaded|failed)-[0-9.]{1,6}", what[2]):
            result, secs = what[2].split("-")
            S["answers"]["auto " + what[1]] = f"{result} after {secs}s, reached the Mac {what[3] if what[3].isdigit() else '?'} times"
            log(f"Phone test, {what[1]}: {S['answers']['auto ' + what[1]]}")
            save()
        return reply(writer, "200 OK", json.dumps(S["arrived"]), "application/json")
    if re.fullmatch(r"/[ab]\.pac", target):      # Two addresses for the Mac, or one
        S["variant"] = target[1]
        log(f"Phone is now using variant {target[1]}")
        target = "/lend.pac"
    if target == "/lend.pac" and not S["approved"]:
        # Right after a restart nobody is approved yet. Refusing would make the phone skip this
        # Mac until its Wi-Fi restarts. The proxy itself still refuses it until it scans.
        return reply(writer, "200 OK", pac(), "application/x-ns-proxy-autoconfig")
    if target == "/lend.pac" and is_approved(ip):
        S["pac"] = ([time.strftime("%H:%M:%S")] + S["pac"])[:5]
        log("Phone fetched its routing file")
        S["facts"]["G1 routing file fetched"] = True
        if S["list_changed"]:
            fact("G4 noticed list change after seconds", round(time.time() - S["list_changed"]))
            S["list_changed"] = None
        return reply(writer, "200 OK", pac(), "application/x-ns-proxy-autoconfig")
    reply(writer, "403 Forbidden")


# ---- control page, this Mac only ----
async def listen():
    global server
    server = await asyncio.start_server(phone, IP, PORT, limit=32768)


async def set_mode(mode, seconds=90):
    S["off_until"] = 0
    if not server.is_serving():
        await listen()
    release.clear()
    if mode == "off":
        cut()
        S["off_until"] = time.time() + seconds
        asyncio.create_task(back_on(S["off_until"], seconds))
        if S["style"] == "shut":
            server.close()
    elif mode == "hold":
        S["mode"] = mode
        cut(*HOLD)
    elif mode == "refuse":
        S["mode"] = mode
        cut(*REFUSE)
    if mode != "hold":
        release.set()
    S["mode"] = mode
    log({"normal": "Back to normal", "hold": "Pretending the VPN dropped: site A is held",
         "refuse": "Refusing site B", "off": f"Lend is off for {seconds} seconds"}[mode])


async def back_on(stamp, seconds):
    await asyncio.sleep(seconds)
    if S["mode"] == "off" and S["off_until"] == stamp:
        await set_mode("normal")


async def control(reader, writer):
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
        text = head.decode("latin-1").lower()
        method, target, _ = head.split(b"\r\n")[0].decode("latin-1").split(" ")
        if not re.search(rf"\r\nhost: (127\.0\.0\.1|localhost):{CONTROL}\r\n", text):
            return reply(writer, "403 Forbidden")
        if method == "POST":
            if "\r\nx-lend: 1\r\n" not in text:   # other web pages can't send this header
                return reply(writer, "403 Forbidden")
            kind, _, value = target[1:].partition("/")
            if kind == "mode" and value in ("normal", "hold", "refuse", "off"):
                await set_mode(value)
            elif kind == "list" and value in ("everything", "sites"):
                S["list"], S["list_changed"] = value, time.time()
                log(f"List changed to: {value}")
            elif kind == "answer" and re.fullmatch(r"[a-z0-9]+/[a-z]+", value):
                q, a = value.split("/")
                S["answers"][q] = a
                save()
            return reply(writer, "204 No Content")
        if target == "/state":
            return reply(writer, "200 OK", json.dumps({
                "mode": S["mode"], "list": S["list"], "phone": bool(S["approved"]), "events": S["events"],
                "seen": list(reversed(S["seen"].items())), "pac": S["pac"], "answers": S["answers"],
                "held": len(held), "off": max(0, round(S["off_until"] - time.time())), "facts": S["facts"]}),
                "application/json")
        if target in ("/qr.png", "/qr-ip.png"):
            data = (QR / target[1:]).read_bytes()
            writer.write(f"HTTP/1.1 200 OK\r\nContent-Type: image/png\r\nContent-Length: {len(data)}\r\nConnection: close\r\n\r\n".encode() + data)
            return
        if target == "/":
            return reply(writer, "200 OK", (HERE / "control.html").read_text())
        reply(writer, "404 Not Found")
    except (OSError, ValueError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        pass
    finally:
        try:
            await writer.drain()
        except OSError:
            pass
        writer.close()


async def main():
    await listen()
    await asyncio.start_server(control, "127.0.0.1", CONTROL)
    print(f"Open http://127.0.0.1:{CONTROL} on this Mac. Press Ctrl+C to stop.", flush=True)
    await asyncio.sleep(90 * 60)
    print("Stopped after 90 minutes.")


with tempfile.TemporaryDirectory() as d:
    QR = pathlib.Path(d)
    for file, base in (("qr.png", NAME), ("qr-ip.png", IP)):
        subprocess.run(["swift", str(HERE / "qr.swift"), f"http://{base}:{PORT}/s/{TOKEN}", str(QR / file)], check=True, timeout=120)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
