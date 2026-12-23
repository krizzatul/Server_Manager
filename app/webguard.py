"""Cine poate ajunge la panou și la aplicații prin portul 443.

Pe portul panoului (ex. 8443), „Permis de la” și „Acces doar din anumite țări” sunt reguli în firewall-ul Windows. Portul 443
e deschis tuturor, pentru site-ul firmei, deci acolo aceleași restricții se aplică în Caddy, pentru fiecare nume în parte:
cine nu e permis primește conexiunea închisă, ca de la firewall. „Țări blocate complet” și blocarea automată a atacatorilor
sunt pe toate porturile și nu au nevoie de asta.

Dacă restricțiile nu pot fi citite sau traduse, aplicația rămâne doar pe portul panoului, unde o apără firewall-ul.
"""
import ipaddress
import logging
import threading
import time

from .config import CONFIG, DATA_DIR, IS_WINDOWS, save_config

FRONT = 443
GEO_FILE = DATA_DIR / "geoip" / "permise-caddy.txt"
_LOCAL = ["127.0.0.0/8", "::1/128"]
_lock = threading.Lock()
log = logging.getLogger("servermanager")


# ============================================================ restricțiile de acum
def _nets(allowed: str) -> list | None:
    """Lista din regula de firewall, în forma lui Caddy. [] = de oriunde; None = conține ceva ce nu știm traduce."""
    items = [x.strip() for x in allowed.split(",") if x.strip()]
    if not items or any(x.lower() == "any" for x in items):
        return []
    out = list(_LOCAL)
    for x in items:
        try:
            if x.lower() == "localsubnet":
                out.append("private_ranges")
            elif "-" in x:
                a, b = (ipaddress.ip_address(p.strip()) for p in x.split("-", 1))
                out += [str(n) for n in ipaddress.summarize_address_range(a, b)]
            else:
                out.append(str(ipaddress.ip_network(x, strict=False)))
        except (ValueError, TypeError):
            return None
    return list(dict.fromkeys(out))


def _geo(port: int) -> bool:
    """„Acces doar din anumite țări” e pornit pentru acest port?"""
    from . import geoblock
    r = geoblock.cfg()["restrict"]
    if not r["enabled"]:
        return False
    for p in r["ports"].split(","):
        a, _, b = p.partition("-")
        if a.isdigit() and int(a) <= port <= int(b if b.isdigit() else a):
            return True
    return False


def lines(port: int, addresses: bool = True) -> str | None:
    """Regulile de pus în blocul Caddy al unei aplicații apărate până acum pe „port”; None = nu o deschidem pe 443."""
    out = ""
    if addresses:
        a = CONFIG.get("public", {}).get("allowed")
        nets = _nets(a) if isinstance(a, str) else None
        if nets is None:
            return None
        if nets:
            out += "\timport sm_adrese\n"
    if _geo(port):
        if not GEO_FILE.exists():
            return None
        out += "\timport sm_tari\n"
    return out


def snippets(used: str) -> str:
    """Definițiile regulilor folosite în restul configurației."""
    out = ""
    if "import sm_adrese" in used:
        out += _snippet("sm_adrese", " ".join(_nets(CONFIG["public"]["allowed"])))
    if "import sm_tari" in used:
        out += _snippet("sm_tari", GEO_FILE.read_text(encoding="ascii"))
    return out


def _snippet(name: str, nets: str) -> str:
    return f"({name}) {{\n\t@{name} not remote_ip {nets}\n\tabort @{name}\n}}\n\n"


# ============================================================ portul public al fiecărui nume
def port(domain: str = "") -> int:
    """443 dacă numele se deschide fără port; altfel portul panoului."""
    from . import website
    panel = int(CONFIG["public"]["port"])
    if website.cfg().get("enabled") and domain in website.names():
        return panel                                      # pe 443, numele acesta e al site-ului
    return FRONT if lines(panel) is not None else panel


def url(domain: str) -> str:
    p = port(domain)
    return f"https://{domain}/" if p == FRONT else f"https://{domain}:{p}/"


def from_outside(ip: str) -> bool:
    """Cel care folosește panoul e în afara biroului? Din birou, numele public poate ajunge la noi și cu IP-ul public al firmei."""
    from . import website
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    a = getattr(a, "ipv4_mapped", None) or a
    return not (a.is_private or a.is_loopback) and str(a) != website.public_ip()


def open_url(local: str, public: dict, ip: str) -> str:
    """Adresa pentru „Deschide în tab nou”: cea din birou sau, din afară, cea publică a aplicației (dacă are)."""
    domain = public.get("domain") if not public.get("pending") else ""
    return url(domain) if domain and from_outside(ip) else local


# ============================================================ la zi
def write_geo():
    from . import geoblock
    nets = geoblock.allowed_nets()
    GEO_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = GEO_FILE.with_suffix(".tmp")
    tmp.write_text(" ".join(nets), encoding="ascii")
    tmp.replace(GEO_FILE)


def _firewall() -> str | None:
    from .settings import firewall_allowed
    return firewall_allowed() if IS_WINDOWS else None


def sync() -> bool:
    """Citește regula din firewall și pregătește lista de țări. True dacă s-a schimbat ceva. Nu dă niciodată eroare."""
    pub, changed = CONFIG.get("public", {}), False
    if not pub.get("active"):
        return False
    with _lock:
        try:
            now = _firewall()
            if now is not None and now != pub.get("allowed"):
                pub["allowed"], changed = now, True
                save_config(CONFIG)
        except Exception as e:  # noqa: BLE001
            log.warning("restricțiile panoului: %r", e)
        try:
            from . import geoblock
            if geoblock.cfg()["restrict"]["enabled"] and not GEO_FILE.exists():
                write_geo()
                changed = True
        except Exception as e:  # noqa: BLE001
            log.warning("lista de țări pentru serverul web: %r", e)
    return changed


def apply():
    """Serverul web preia restricțiile schimbate; aplicațiile află adresa lor de acum."""
    if not CONFIG.get("public", {}).get("active"):
        return
    from . import companion, hubpublic, website
    website.reload()
    hubpublic.sync()
    companion.sync_all()


def set_allowed(value: str):
    """După ce „Permis de la” s-a schimbat din panou."""
    pub = CONFIG.get("public", {})
    if pub.get("active"):
        pub["allowed"] = value
        save_config(CONFIG)
        apply()


def _loop():
    while True:
        time.sleep(600)
        try:
            if sync():
                apply()
        except Exception as e:  # noqa: BLE001
            log.warning("restricțiile pe portul 443: %r", e)


def start_watch():
    threading.Thread(target=_loop, daemon=True, name="webguard").start()
