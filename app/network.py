"""Rețea: plăcile de rețea (stare, viteză, IP, DNS, trafic), unelte de diagnostic (ping, traceroute, port, DNS)
și test de viteză la internet. Destinațiile introduse în browser sunt validate strict și ajung în PowerShell doar prin $env:SM_*.
"""
import ipaddress
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .config import DATA_DIR
from .winops import WinOpsError, _as_list, _cached, _invalidate, ps

_HOST_RE = re.compile(r"^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.?$")


def _host(h: str) -> str:
    h = (h or "").strip()
    try:
        return str(ipaddress.ip_address(h))
    except ValueError:
        pass
    if not _HOST_RE.match(h):
        raise WinOpsError("Adresă invalidă: scrie un nume (ex. google.com) sau un IP.")
    return h


# ------------------------------------------------------------------ plăci de rețea
_ADAPTERS_PS = r"""
function Safe($blk) { try { & $blk } catch { $null } }
$def = @(Safe { Get-NetRoute -DestinationPrefix '0.0.0.0/0' } | Sort-Object RouteMetric | Select-Object -First 1)
@(Get-NetAdapter | ForEach-Object {
  $a = $_; $i = $a.ifIndex
  $ip = Safe { Get-NetIPConfiguration -InterfaceIndex $i }
  $st = Safe { Get-NetAdapterStatistics -Name $a.Name }
  $v4 = @(Safe { Get-NetIPAddress -InterfaceIndex $i -AddressFamily IPv4 } | ForEach-Object { "$($_.IPAddress)/$($_.PrefixLength)" })
  $v6 = @(Safe { Get-NetIPAddress -InterfaceIndex $i -AddressFamily IPv6 } | Where-Object { $_.PrefixOrigin -ne 'WellKnown' } | ForEach-Object { "$($_.IPAddress)/$($_.PrefixLength)" })
  $dhcp = Safe { (Get-NetIPInterface -InterfaceIndex $i -AddressFamily IPv4).Dhcp }
  [pscustomobject]@{ name = $a.Name; desc = $a.InterfaceDescription; status = [string]$a.Status; speed = [string]$a.LinkSpeed;
    bps = [int64]$a.ReceiveLinkSpeed; mac = $a.MacAddress; mtu = $(Safe { [int](Get-NetIPInterface -InterfaceIndex $i -AddressFamily IPv4).NlMtu });
    index = [int]$i; virtual = [bool]$a.Virtual; hidden = [bool]$a.Hidden; media = [string]$a.MediaType; driver = $a.DriverVersion;
    ipv4 = $v4; ipv6 = $v6; dhcp = [string]$dhcp;
    gateway = @($ip.IPv4DefaultGateway | ForEach-Object { $_.NextHop });
    dns = @(Safe { (Get-DnsClientServerAddress -InterfaceIndex $i -AddressFamily IPv4).ServerAddresses });
    primary = ($def -and $def.ifIndex -eq $i);
    rx = $(if ($st) { [int64]$st.ReceivedBytes } else { 0 }); tx = $(if ($st) { [int64]$st.SentBytes } else { 0 });
    rx_err = $(if ($st) { [int64]$st.ReceivedPacketErrors } else { 0 }); tx_err = $(if ($st) { [int64]$st.OutboundPacketErrors } else { 0 });
    rx_drop = $(if ($st) { [int64]$st.ReceivedDiscardedPackets } else { 0 }); tx_drop = $(if ($st) { [int64]$st.OutboundDiscardedPackets } else { 0 }) }
}) | ConvertTo-Json -Depth 4 -Compress
"""


def adapters() -> list:
    def run():
        out = _as_list(ps(_ADAPTERS_PS, timeout=90))
        for a in out:
            for k in ("ipv4", "ipv6", "gateway", "dns"):
                a[k] = [x for x in _as_list(a.get(k)) if x]
        out.sort(key=lambda a: (not a.get("primary"), a.get("status") != "Up", a.get("virtual"), a.get("name", "").lower()))
        return out
    return _cached("net:adapters", 3, run)


def _adapter(name: str) -> dict:
    a = next((x for x in adapters() if x["name"] == name), None)
    if not a:
        raise WinOpsError("Placa de rețea nu există.")
    return a


def set_dns(name: str, servers: list) -> str:
    a = _adapter(name)
    clean = []
    for s in servers or []:
        s = str(s).strip()
        if not s:
            continue
        try:
            clean.append(str(ipaddress.IPv4Address(s)))
        except ValueError:
            raise WinOpsError(f"„{s}” nu e o adresă IPv4 validă.")
    if len(clean) > 4:
        raise WinOpsError("Cel mult 4 servere DNS.")
    if clean:
        ps("Set-DnsClientServerAddress -InterfaceIndex ([int]$env:SM_I) -ServerAddresses ($env:SM_S -split ',')", {"I": a["index"], "S": ",".join(clean)})
        msg = f"{a['name']}: DNS {', '.join(clean)}"
    else:
        ps("Set-DnsClientServerAddress -InterfaceIndex ([int]$env:SM_I) -ResetServerAddresses", {"I": a["index"]})
        msg = f"{a['name']}: DNS automat (de la DHCP)"
    ps("Clear-DnsClientCache", timeout=30)
    _invalidate("net:")
    return msg


def set_enabled(name: str, on: bool) -> str:
    a = _adapter(name)
    if not on and (a.get("primary") or a.get("gateway")):
        raise WinOpsError("Pe această placă trece conexiunea serverului (are gateway). Dezactivarea ei ar tăia accesul la panou și la internet.")
    ps(("Enable" if on else "Disable") + "-NetAdapter -Name $env:SM_N -Confirm:$false", {"N": a["name"]}, timeout=60)
    _invalidate("net:")
    return f"{a['name']} {'activată' if on else 'dezactivată'}"


def flush_dns() -> str:
    ps("Clear-DnsClientCache", timeout=30)
    return "memoria DNS a fost golită"


# ------------------------------------------------------------------ diagnostic
_busy = threading.Semaphore(3)   # cel mult 3 diagnosticuri simultan


def _guard(fn):
    if not _busy.acquire(blocking=False):
        raise WinOpsError("Sunt deja câteva teste în desfășurare; așteaptă să se termine.")
    try:
        return fn()
    finally:
        _busy.release()


_PING_PS = r"""
$p = New-Object Net.NetworkInformation.Ping
$n = [int]$env:SM_N
$out = @()
for ($k = 0; $k -lt $n; $k++) {
  try { $r = $p.Send($env:SM_H, 2000)
        $out += [pscustomobject]@{ status = [string]$r.Status; ms = [int64]$r.RoundtripTime; ip = [string]$r.Address; ttl = $(if ($r.Options) { $r.Options.Ttl } else { $null }) } }
  catch { $out += [pscustomobject]@{ status = 'Error'; ms = $null; ip = ''; ttl = $null; err = $_.Exception.InnerException.Message } }
  if ($k -lt $n - 1) { Start-Sleep -Milliseconds 500 }
}
@($out) | ConvertTo-Json -Compress
"""


def ping(host: str, count: int = 4) -> dict:
    h = _host(host)
    count = max(1, min(int(count or 4), 20))
    rows = _guard(lambda: _as_list(ps(_PING_PS, {"H": h, "N": count}, timeout=count * 3 + 20)))
    ok = [r["ms"] for r in rows if r.get("status") == "Success"]
    return {"host": h, "ip": next((r["ip"] for r in rows if r.get("ip")), ""), "rows": rows, "sent": len(rows), "received": len(ok),
            "loss": round(100 * (1 - len(ok) / max(1, len(rows)))), "min": min(ok) if ok else None, "max": max(ok) if ok else None,
            "avg": round(sum(ok) / len(ok), 1) if ok else None}


_TRACE_PS = r"""
$p = New-Object Net.NetworkInformation.Ping
$buf = [byte[]](,0x61 * 32)
$dest = $null
try { $dest = ([Net.Dns]::GetHostAddresses($env:SM_H) | Where-Object { $_.AddressFamily -eq 'InterNetwork' } | Select-Object -First 1) } catch { }
if (-not $dest) { throw "Nu pot găsi adresa IP pentru $env:SM_H." }
$hops = @()
for ($ttl = 1; $ttl -le [int]$env:SM_MAX; $ttl++) {
  $o = New-Object Net.NetworkInformation.PingOptions($ttl, $true)
  $sw = [Diagnostics.Stopwatch]::StartNew()
  try { $r = $p.Send($dest, 1500, $buf, $o) } catch { $r = $null }
  $sw.Stop()
  $addr = if ($r -and $r.Address) { [string]$r.Address } else { '' }
  $hops += [pscustomobject]@{ hop = $ttl; ip = $addr; status = $(if ($r) { [string]$r.Status } else { 'Error' }); ms = $(if ($r -and $addr) { [int64]$sw.ElapsedMilliseconds } else { $null }) }
  if ($r -and $r.Status -eq 'Success') { break }
}
[pscustomobject]@{ dest = [string]$dest; hops = $hops } | ConvertTo-Json -Depth 3 -Compress
"""


def traceroute(host: str, max_hops: int = 30, cc=None) -> dict:
    h = _host(host)
    max_hops = max(1, min(int(max_hops or 30), 30))
    d = _guard(lambda: ps(_TRACE_PS, {"H": h, "MAX": max_hops}, timeout=max_hops * 3 + 30)) or {}
    hops = _as_list(d.get("hops"))
    # numele (DNS invers) în paralel, cu limită de timp, ca un router fără nume să nu țină testul pe loc
    from concurrent.futures import ThreadPoolExecutor, wait

    def rname(ip):
        try:
            return socket.gethostbyaddr(ip)[0]
        except Exception:
            return ""
    ex = ThreadPoolExecutor(max_workers=10)
    futs = {i: ex.submit(rname, x["ip"]) for i, x in enumerate(hops) if x.get("ip")}
    wait(list(futs.values()), timeout=4)
    ex.shutdown(wait=False, cancel_futures=True)
    for i, x in enumerate(hops):
        f = futs.get(i)
        x["name"] = f.result() if f and f.done() else ""
        x["cc"] = cc(x["ip"]) if cc and x.get("ip") else ""
    return {"host": h, "dest": d.get("dest", ""), "hops": hops,
            "reached": bool(hops and hops[-1].get("status") == "Success")}


def port(host: str, port_no: int, timeout: float = 4.0) -> dict:
    h = _host(host)
    p = int(port_no)
    if not 1 <= p <= 65535:
        raise WinOpsError("Port invalid (1–65535).")

    def run():
        t0 = time.time()
        try:
            ip = socket.getaddrinfo(h, p, proto=socket.IPPROTO_TCP)[0][4][0]
        except socket.gaierror:
            return {"host": h, "port": p, "open": False, "ip": "", "error": "Numele nu poate fi găsit în DNS."}
        try:
            with socket.create_connection((ip, p), timeout=timeout):
                return {"host": h, "port": p, "ip": ip, "open": True, "ms": round((time.time() - t0) * 1000)}
        except socket.timeout:
            return {"host": h, "port": p, "ip": ip, "open": False, "error": "Fără răspuns (port filtrat de un firewall sau gazdă oprită)."}
        except ConnectionRefusedError:
            return {"host": h, "port": p, "ip": ip, "open": False, "error": "Refuzat (gazda răspunde, dar nimic nu ascultă pe acest port)."}
        except OSError as e:
            return {"host": h, "port": p, "ip": ip, "open": False, "error": str(e)}
    return _guard(run)


_DNS_TYPES = ("A", "AAAA", "MX", "TXT", "CNAME", "NS", "PTR", "SOA", "SRV", "CAA")
_DNS_PS = r"""
$p = @{ Name = $env:SM_H; Type = $env:SM_T; DnsOnly = $true; QuickTimeout = $true; ErrorAction = 'Stop' }
if ($env:SM_S) { $p.Server = $env:SM_S }
$sw = [Diagnostics.Stopwatch]::StartNew()
$r = Resolve-DnsName @p
$sw.Stop()
[pscustomobject]@{ ms = [int64]$sw.ElapsedMilliseconds; rows = @($r | Where-Object { $_.Section -eq 'Answer' -or -not $_.Section } | ForEach-Object {
  $v = switch ($_.Type) { 'A' { $_.IPAddress } 'AAAA' { $_.IPAddress } 'MX' { "$($_.Preference) $($_.NameExchange)" } 'TXT' { ($_.Strings -join '') }
       'CNAME' { $_.NameHost } 'NS' { $_.NameHost } 'PTR' { $_.NameHost } 'SOA' { "$($_.PrimaryServer) $($_.NameAdministrator) serial $($_.SerialNumber)" }
       'SRV' { "$($_.Priority) $($_.Weight) $($_.Port) $($_.NameTarget)" } default { [string]$_ } }
  [pscustomobject]@{ name = $_.Name; type = [string]$_.Type; ttl = [int]$_.TTL; value = [string]$v } }) } | ConvertTo-Json -Depth 3 -Compress
"""


def dns(name: str, rtype: str = "A", server: str = "") -> dict:
    rtype = (rtype or "A").upper()
    if rtype not in _DNS_TYPES:
        raise WinOpsError("Tip de înregistrare necunoscut.")
    n = name.strip()
    if rtype == "PTR":
        try:
            n = ipaddress.ip_address(n).reverse_pointer
        except ValueError:
            pass
    n = _host(n) if rtype != "PTR" or not n.endswith(".arpa") else n
    srv = ""
    if server:
        try:
            srv = str(ipaddress.ip_address(server.strip()))
        except ValueError:
            raise WinOpsError("Serverul DNS trebuie să fie o adresă IP (ex. 1.1.1.1).")
    try:
        d = _guard(lambda: ps(_DNS_PS, {"H": n, "T": rtype, "S": srv}, timeout=30)) or {}
    except WinOpsError as e:
        msg = str(e)
        if re.search(r"(?i)does not exist|DNS name|9003|NXDOMAIN", msg):
            return {"name": n, "type": rtype, "server": srv, "rows": [], "error": "Numele nu există (NXDOMAIN)."}
        if re.search(r"(?i)timeout|timed out|1460", msg):
            return {"name": n, "type": rtype, "server": srv, "rows": [], "error": "Serverul DNS nu a răspuns."}
        raise
    return {"name": n, "type": rtype, "server": srv, "ms": d.get("ms"), "rows": _as_list(d.get("rows"))}


# ------------------------------------------------------------------ test de viteză
_SPEED_FILE = DATA_DIR / "speedtest.json"


def _load_hist() -> list:
    try:
        return json.loads(_SPEED_FILE.read_text(encoding="utf-8"))[:20]
    except Exception:
        return []


_speed = {"running": False, "phase": "", "result": None, "history": _load_hist()}
_speed_lock = threading.Lock()
_CF = "https://speed.cloudflare.com"
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 ServerManager"
# fișiere mari de test pentru descărcare, în ordinea preferinței (dacă Cloudflare nu merge)
_DOWN_URLS = [f"{_CF}/__down?bytes=25000000", "https://fsn1-speed.hetzner.com/100MB.bin", "https://proof.ovh.net/files/100Mb.dat"]


def _open(url, data=None, timeout=15):
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                 headers={"User-Agent": _UA, "Accept": "*/*", "Content-Type": "application/octet-stream"} if data is not None
                                 else {"User-Agent": _UA, "Accept": "*/*"})
    return urllib.request.urlopen(req, timeout=timeout)


def _why(e) -> str:
    if isinstance(e, urllib.error.HTTPError):
        return f"serverul a răspuns HTTP {e.code}"
    r = getattr(e, "reason", None) or e
    t = str(r)
    if "CERTIFICATE" in t.upper():
        return "certificatul HTTPS nu a putut fi verificat (" + t[:120] + ")"
    if isinstance(r, socket.gaierror) or "getaddrinfo" in t:
        return "numele serverului nu poate fi găsit în DNS"
    if isinstance(r, (socket.timeout, TimeoutError)) or "timed out" in t:
        return "fără răspuns (blocat de un firewall?)"
    return t[:160]


def _measure_latency(n=8) -> tuple:
    """Timpul de stabilire a unei conexiuni TCP (nu depinde de HTTP sau de filtrele anti-robot)."""
    vals, err = [], None
    for host in ("speed.cloudflare.com", "1.1.1.1"):
        for _ in range(n):
            t0 = time.perf_counter()
            try:
                with socket.create_connection((host, 443), timeout=4):
                    vals.append((time.perf_counter() - t0) * 1000)
            except OSError as e:
                err = e
        if vals:
            break
    if not vals:
        raise RuntimeError(f"Serverul nu poate ieși pe internet pe portul 443: {_why(err)}.")
    vals.sort()
    med = vals[len(vals) // 2]
    jitter = sum(abs(vals[i] - vals[i - 1]) for i in range(1, len(vals))) / max(1, len(vals) - 1)
    return round(med, 1), round(jitter, 1)


def _down_from(url, seconds, threads, errs) -> float:
    total = [0]
    stop = time.time() + seconds
    lk = threading.Lock()

    def worker():
        while time.time() < stop:
            try:
                with _open(url) as r:
                    while time.time() < stop:
                        b = r.read(65536)
                        if not b:
                            break
                        with lk:
                            total[0] += len(b)
            except Exception as e:
                errs.append(e)
                if not total[0]:
                    return           # nici un octet: renunțăm repede la serverul ăsta
                time.sleep(0.2)
    t0 = time.time()
    ts = [threading.Thread(target=worker, daemon=True) for _ in range(threads)]
    [t.start() for t in ts]
    [t.join(seconds + 20) for t in ts]
    return total[0] * 8 / max(0.1, time.time() - t0) / 1e6


def _down(seconds=8, threads=4) -> tuple:
    errs = []
    for url in _DOWN_URLS:
        mbps = _down_from(url, seconds, threads, errs)
        if mbps > 0.05:
            return mbps, urllib.parse.urlparse(url).hostname
    raise RuntimeError("Descărcarea de test nu a mers: " + (_why(errs[-1]) if errs else "fără date") + ".")


def _up(seconds=8, threads=3) -> float:
    total = [0]
    stop = time.time() + seconds
    lk = threading.Lock()
    chunk = b"0" * (4 * 1024 * 1024)
    errs = []

    def worker():
        while time.time() < stop:
            try:
                with _open(f"{_CF}/__up", data=chunk, timeout=20) as r:
                    r.read()
                with lk:
                    total[0] += len(chunk)
            except Exception as e:
                errs.append(e)
                if not total[0]:
                    return
                time.sleep(0.2)
    t0 = time.time()
    ts = [threading.Thread(target=worker, daemon=True) for _ in range(threads)]
    [t.start() for t in ts]
    [t.join(seconds + 25) for t in ts]
    if not total[0]:
        raise RuntimeError("Încărcarea de test nu a mers: " + (_why(errs[-1]) if errs else "fără date") + ".")
    return total[0] * 8 / max(0.1, time.time() - t0) / 1e6


def speed_start(by: str) -> dict:
    with _speed_lock:
        if _speed["running"]:
            raise WinOpsError("Testul de viteză rulează deja.")
        _speed.update(running=True, phase="latency", result=None)

    def run():
        res = {"t": int(time.time()), "by": by}
        try:
            res["ping"], res["jitter"] = _measure_latency()
            _speed["phase"] = "download"
            down, res["server"] = _down()
            res["down"] = round(down, 1)
            _speed["phase"] = "upload"
            try:
                res["up"] = round(_up(), 1)
            except Exception as e:     # descărcarea a mers; arătăm rezultatul și motivul pentru încărcare
                res["up"] = None
                res["warn"] = str(e)
        except Exception as e:
            res["error"] = str(e)
        _speed.update(running=False, phase="", result=res)
        if "error" not in res:
            _speed["history"] = ([res] + _speed["history"])[:20]
            try:
                _SPEED_FILE.write_text(json.dumps(_speed["history"]), encoding="utf-8")
            except OSError:
                pass
    threading.Thread(target=run, daemon=True, name="speedtest").start()
    return speed_status()


def speed_status() -> dict:
    return {"running": _speed["running"], "phase": _speed["phase"], "result": _speed["result"], "history": _speed["history"]}
