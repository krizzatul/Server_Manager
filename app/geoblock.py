"""Blocare pe țări în firewall-ul Windows.

Două funcții, independente:
1. „Acces doar din…”: anumite porturi (implicit panoul și Remote Desktop) răspund doar adreselor din țările alese,
   din rețeaua locală și din IP-urile de încredere. Se face cu reguli de BLOCARE pentru tot restul internetului,
   care au prioritate față de regulile care permit portul, deci nu modifică nicio regulă existentă.
2. „Blochează țări”: orice conexiune intrată din țările alese e blocată, pe toate porturile.

Regulile sunt în grupul „ServerManager-Geo” (câte cel mult 1000 de intervale pe regulă) și se refac lunar, odată cu
baza de țări. Dezactivarea le șterge pe toate. Panoul refuză o configurație care ar bloca chiar IP-ul de pe care ești
conectat.
"""
import ipaddress
import re
import threading
import time

from . import geoip
from .config import CONFIG, DATA_DIR, IS_WINDOWS, save_config
from .winops import WinOpsError, _invalidate, ps

GROUP = "ServerManager-Geo"
CHUNK = 1000
RULE_DIR = DATA_DIR / "geoip" / "rules"
V4_MAX, V6_MAX = 2 ** 32 - 1, 2 ** 128 - 1
# adrese care nu sunt în internet: nu le blocăm niciodată (rețeaua locală, VPN, CGNAT, loopback, link-local, multicast)
NEVER_V4 = ["0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16",
            "224.0.0.0/3"]
NEVER_V6 = ["::/8", "fc00::/7", "fe80::/10", "ff00::/8"]

_lock = threading.Lock()
_state = {"busy": False, "step": "", "error": None}


class GeoBlockError(Exception):
    pass


def cfg() -> dict:
    c = {"restrict": {"enabled": False, "countries": ["RO"], "ports": "", "trusted": ""},
         "block": {"enabled": False, "countries": []}, "applied": None}
    g = CONFIG.get("geo", {})
    for k in ("restrict", "block"):
        c[k].update(g.get(k, {}))
    c["applied"] = g.get("applied")
    if not c["restrict"]["ports"]:
        c["restrict"]["ports"] = default_ports()
    return c


def default_ports() -> str:
    pub = CONFIG.get("public", {})
    panel = pub.get("port") if pub.get("active") else CONFIG.get("port")
    return ",".join(str(p) for p in dict.fromkeys([int(panel or 8443), 3389]))


# ----------------------------------------------------------------- intervale
def _parse_net(text: str) -> list:
    """„1.2.3.4”, „1.2.3.0/24” sau „1.2.3.4-1.2.3.9” → listă de (versiune, început, sfârșit)."""
    out = []
    for item in re.split(r"[\s,;]+", text or ""):
        if not item:
            continue
        try:
            if "-" in item:
                a, b = (ipaddress.ip_address(x) for x in item.split("-", 1))
                if a.version != b.version or int(b) < int(a):
                    raise ValueError
                out.append((a.version, int(a), int(b)))
            else:
                n = ipaddress.ip_network(item, strict=False)
                out.append((n.version, int(n.network_address), int(n.broadcast_address)))
        except ValueError:
            raise GeoBlockError(f"Adresă invalidă: {item}")
    return out


def _merge(iv: list) -> list:
    iv = sorted(iv)
    out = []
    for a, b in iv:
        if out and a <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _complement(iv: list, top: int) -> list:
    out, cur = [], 0
    for a, b in _merge(iv):
        if a > cur:
            out.append((cur, a - 1))
        cur = max(cur, b + 1)
    if cur <= top:
        out.append((cur, top))
    return out


def _subtract(iv: list, rem: list) -> list:
    """iv minus rem (ambele liste de intervale)."""
    top = max([b for _, b in iv] + [0])
    keep = _complement(rem, top)
    out = []
    for a, b in _merge(iv):
        for c, d in keep:
            lo, hi = max(a, c), min(b, d)
            if lo <= hi:
                out.append((lo, hi))
    return _merge(out)


def _never(version: int) -> list:
    return [(int(n.network_address), int(n.broadcast_address)) for n in map(ipaddress.ip_network, NEVER_V4 if version == 4 else NEVER_V6)]


def _fmt(version: int, a: int, b: int) -> str:
    A = ipaddress.IPv4Address(a) if version == 4 else ipaddress.IPv6Address(a)
    if a == b:
        return str(A)
    B = ipaddress.IPv4Address(b) if version == 4 else ipaddress.IPv6Address(b)
    return f"{A}-{B}"


def _trusted(c: dict) -> list:
    """IP-urile de încredere: cele scrise de tine, lista albă a blocării automate și IP-ul public al serverului."""
    from . import security, website
    text = c["restrict"].get("trusted", "") + "," + ",".join(security.ab_cfg().get("whitelist", []) or [])
    try:
        me = website.public_ip()
        if me:
            text += "," + me
    except Exception:
        pass
    return _parse_net(text)


def plan(c: dict | None = None) -> dict:
    """Ce intervale ar bloca fiecare funcție (fără să atingă firewall-ul)."""
    c = c or cfg()
    out = {"restrict": {4: [], 6: []}, "block": {4: [], 6: []}}
    trusted = _trusted(c)
    for v, top in ((4, V4_MAX), (6, V6_MAX)):
        keep = _never(v) + [(a, b) for ver, a, b in trusted if ver == v]
        if c["restrict"]["enabled"]:
            allowed = geoip.ranges(set(c["restrict"]["countries"]), v)
            out["restrict"][v] = _complement(allowed + keep, top)
        if c["block"]["enabled"] and c["block"]["countries"]:
            out["block"][v] = _subtract(geoip.ranges(set(c["block"]["countries"]), v), keep)
    return out


def allowed_nets() -> list:
    """Rețelele care trec de „Acces doar din…”, pentru serverul web (portul 443, vezi webguard.py)."""
    c, out = cfg(), []
    trusted = _trusted(c)
    for v, cls in ((4, ipaddress.IPv4Address), (6, ipaddress.IPv6Address)):
        iv = geoip.ranges(set(c["restrict"]["countries"]), v) + _never(v) + [(a, b) for ver, a, b in trusted if ver == v]
        for a, b in _merge(iv):
            out += [str(n) for n in ipaddress.summarize_address_range(cls(a), cls(b))]
    return out


def _covers(iv: list, n: int) -> bool:
    import bisect
    i = bisect.bisect_right([a for a, _ in iv], n) - 1
    return i >= 0 and n <= iv[i][1]


# ----------------------------------------------------------------- aplicare
_PORTS_RE = re.compile(r"^\d{1,5}(-\d{1,5})?(,\d{1,5}(-\d{1,5})?)*$")


def save(d: dict, user: str, user_ip: str) -> dict:
    c = cfg()
    r, b = d.get("restrict") or {}, d.get("block") or {}
    cc_re = re.compile(r"^[A-Z]{2}$")
    if r:
        c["restrict"]["enabled"] = bool(r.get("enabled"))
        c["restrict"]["countries"] = sorted({x.strip().upper() for x in r.get("countries", []) if cc_re.match(x.strip().upper())})
        ports = str(r.get("ports", "")).replace(" ", "")
        if not _PORTS_RE.match(ports):
            raise GeoBlockError("Porturi invalide (ex: 8443,3389 sau 5000-5100).")
        c["restrict"]["ports"] = ports
        c["restrict"]["trusted"] = str(r.get("trusted", ""))[:4000]
        _parse_net(c["restrict"]["trusted"])
        if c["restrict"]["enabled"] and not c["restrict"]["countries"]:
            raise GeoBlockError("Alege cel puțin o țară din care să fie permis accesul.")
    if b:
        c["block"]["enabled"] = bool(b.get("enabled"))
        c["block"]["countries"] = sorted({x.strip().upper() for x in b.get("countries", []) if cc_re.match(x.strip().upper())})
    if (c["restrict"]["enabled"] or c["block"]["enabled"]) and not geoip.available():
        raise GeoBlockError("Descarcă întâi baza de țări.")
    # nu te lăsăm să te blochezi singur
    p = plan(c)
    try:
        ipa = ipaddress.ip_address(user_ip)
        if not (ipa.is_private or ipa.is_loopback):
            v, n = ipa.version, int(ipa)
            if c["block"]["enabled"] and _covers(p["block"][v], n):
                raise GeoBlockError(f"IP-ul tău ({user_ip}, {geoip.country(user_ip) or '?'}) ar fi blocat. Scoate țara lui din listă sau adaugă-l la IP-urile de încredere.")
            if c["restrict"]["enabled"] and _covers(p["restrict"][v], n):
                raise GeoBlockError(f"IP-ul tău ({user_ip}, {geoip.country(user_ip) or '?'}) nu ar mai avea acces la panou. Adaugă țara lui sau adaugă-l la IP-urile de încredere.")
    except ValueError:
        pass
    CONFIG["geo"] = {"restrict": c["restrict"], "block": c["block"], "applied": c.get("applied")}
    save_config(CONFIG)
    apply_async(user)
    return status()


def apply_async(user: str = "automat"):
    with _lock:
        if _state["busy"]:
            raise GeoBlockError("Aplicarea regulilor rulează deja.")
        _state.update(busy=True, step="Calculez intervalele…", error=None)
    threading.Thread(target=_apply, args=(user,), daemon=True).start()


def _apply(user: str):
    try:
        c = cfg()
        p = plan(c)
        RULE_DIR.mkdir(parents=True, exist_ok=True)
        for f in RULE_DIR.glob("*.txt"):
            f.unlink()
        jobs = []   # (nume fișier, nume afișat, protocol, porturi)
        names = {"restrict": f"acces doar din {', '.join(c['restrict']['countries'])}", "block": f"țări blocate: {', '.join(c['block']['countries'])}"}
        for kind in ("restrict", "block"):
            lst = [_fmt(4, a, b) for a, b in p[kind][4]] + [_fmt(6, a, b) for a, b in p[kind][6]]
            chunks = [lst[i:i + CHUNK] for i in range(0, len(lst), CHUNK)]
            for i, ch in enumerate(chunks, 1):
                fn = RULE_DIR / f"{kind}-{i:03d}.txt"
                fn.write_text("\n".join(ch), encoding="ascii")
                label = f"Server Manager: {names[kind]} ({i}/{len(chunks)})"
                if kind == "restrict":
                    jobs += [(fn, label + " TCP", "TCP", c["restrict"]["ports"]), (fn, label + " UDP", "UDP", c["restrict"]["ports"])]
                else:
                    jobs.append((fn, label, "Any", ""))
        _state["step"] = f"Creez {len(jobs)} reguli în firewall…"
        total = 0
        if IS_WINDOWS:
            ps(f"Get-NetFirewallRule -Group '{GROUP}' -ErrorAction SilentlyContinue | Remove-NetFirewallRule", timeout=300)
            for i, (fn, label, proto, ports) in enumerate(jobs, 1):
                _state["step"] = f"Creez regula {i} din {len(jobs)}…"
                script = (
                    "$addr = @(Get-Content -LiteralPath $env:SM_FILE | Where-Object { $_ });"
                    "$p = @{Name=$env:SM_NAME; DisplayName=$env:SM_DISPLAY; Group='" + GROUP + "'; Direction='Inbound'; Action='Block';"
                    "Profile='Any'; RemoteAddress=$addr};"
                    "if ($env:SM_PROTO -ne 'Any') { $p.Protocol = $env:SM_PROTO; $p.LocalPort = ($env:SM_PORTS -split ',') };"
                    "New-NetFirewallRule @p | Out-Null")
                ps(script, {"FILE": str(fn), "NAME": f"SM-Geo-{fn.stem}-{proto}", "DISPLAY": label, "PROTO": proto, "PORTS": ports}, timeout=300)
                total += 1
            _invalidate("fw")
        from . import webguard
        _state["step"] = "Aplic și în serverul web…"
        if c["restrict"]["enabled"]:
            webguard.write_geo()
        else:
            webguard.GEO_FILE.unlink(missing_ok=True)
        try:
            webguard.apply()
        except Exception as e:  # noqa: BLE001
            raise GeoBlockError(f"Regulile sunt în firewall, dar serverul web nu le-a preluat pentru adresele fără port: {e}") from None
        CONFIG.setdefault("geo", {})["applied"] = {
            "time": time.time(), "rules": total if IS_WINDOWS else len(jobs), "db": geoip.info().get("month"),
            "ranges": {k: len(p[k][4]) + len(p[k][6]) for k in p}}
        save_config(CONFIG)
        from .auth import audit
        audit(user, "blocare pe țări", f"{len(jobs)} reguli · {names['restrict'] if c['restrict']['enabled'] else 'acces nerestricționat'}"
              f" · {names['block'] if c['block']['enabled'] else 'nicio țară blocată'}")
        _state.update(step="Gata.", error=None)
    except (WinOpsError, geoip.GeoError, GeoBlockError, OSError) as e:
        _state.update(error=str(e), step="")
    finally:
        _state["busy"] = False


def status() -> dict:
    c = cfg()
    return {"config": c, "state": dict(_state), "db": geoip.info(), "default_ports": default_ports()}


def monthly():
    """Pornit în fundal: actualizează baza de țări lunar și refă regulile, ca să urmeze schimbările de adrese."""
    def loop():
        time.sleep(300)
        while True:
            try:
                c = cfg()
                if (c["restrict"]["enabled"] or c["block"]["enabled"]) and geoip.needs_refresh():
                    geoip.download()
                    apply_async("automat")
            except Exception:
                pass
            time.sleep(6 * 3600)
    threading.Thread(target=loop, daemon=True, name="geo").start()
