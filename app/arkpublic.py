"""ARK Manager din internet, prin serverul web al panoului (Caddy): https://ark.esurvey.ro, fără port.

Managerul rămâne pe portul lui, cu certificatul propriu. Caddy primește cererile pe 443, cu certificat Let's Encrypt, și le
trimite la https://127.0.0.1:<port>, verificând certificatul managerului față de autoritatea lui (data\\tls\\ca.crt).
Autoritatea se copiază lângă Caddy: dacă discul managerului lipsește, Caddy tot pornește, cu site-ul și cu panoul.
Conturile, parolele și 2FA sunt ale managerului; adresa reală a vizitatorului o află din X-Forwarded-For, pus de Caddy.
"""
import hashlib
import json
import re
import socket
import ssl
import threading
import time
from http.client import HTTPException, HTTPResponse
from pathlib import Path

from . import ark, publicaccess, webguard, website
from .config import CONFIG, save_config

NAME = "ARK Manager"
PROXY_IP = "127.0.0.1"             # de aici ajung cererile lui Caddy la manager
_st = {"running": False, "step": "", "error": None}
_AWARE = re.compile(r"x-forwarded-for|['\"]trust proxy['\"]\s*,(?!\s*false\b)", re.I)


def cfg() -> dict:
    """{„domain”, „port”, „ca”, „pending”} cât e activ sau în curs de activare."""
    pub = CONFIG.get("public", {})
    return (pub.get("ark") or {}) if pub.get("active") else {}


def url() -> str:
    h = cfg()
    return f"https://{h['domain']}/" if h.get("domain") and not h.get("pending") else ""


def _ca_file(fp: str) -> Path:
    return website.caddy_dir() / f"ark-ca-{fp}.crt"      # amprenta în nume: altfel Caddy nu observă un certificat schimbat


def caddy_block() -> str:
    h = cfg()
    if not h.get("domain") or not h.get("ca") or not _ca_file(h["ca"]).exists():
        return ""                                        # o regulă fără certificat ar opri tot serverul web
    guard = webguard.lines(int(h["port"]), addresses=False)      # „Acces doar din…” îl privește doar dacă portul lui e în listă
    if guard is None:
        return ""
    return f"""
{h['domain']} {{
{guard}\treverse_proxy https://127.0.0.1:{int(h['port'])} {{
\t\t{website.KEEP_HOST}
\t\ttransport http {{
\t\t\ttls_trusted_ca_certs "{_ca_file(h['ca']).as_posix()}"
\t\t\ttls_server_name localhost
\t\t}}
\t}}
}}
"""


# ============================================================ managerul
def _conf(d: str) -> tuple[dict, int]:
    try:
        c = json.loads((Path(d) / "data" / "config.json").read_text(encoding="utf-8-sig"))
        return c, int((c.get("panel") or {}).get("port") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        raise ark.ArkError("Nu pot citi setările ARK Manager.") from None


def _manager() -> dict:
    """Ce trebuie știut despre managerul instalat. Fără parole: doar portul, certificatul și cine nu are 2FA."""
    d = ark.find_dir()
    if not d:
        raise ark.ArkError("Nu găsesc ARK Manager pe acest server.")
    c, port = _conf(d)
    panel = c.get("panel") or {}
    code = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in sorted((Path(d) / "src").glob("*.js")))
    users = [u for u in c.get("users") or [] if isinstance(u, dict)]
    return {"dir": d, "port": port, "https": bool(panel.get("https")), "aware": bool(_AWARE.search(code)),
            "no2fa": [str(u.get("name")) for u in users if not (u["totp"].get("secret") if isinstance(u.get("totp"), dict) else u.get("totp"))]}


def _read_ca(d: str) -> tuple[str, bytes]:
    from cryptography import x509
    p = Path(d) / "data" / "tls" / "ca.crt"
    try:
        raw = p.read_bytes()
        x509.load_pem_x509_certificate(raw)
    except (OSError, ValueError):
        raise ark.ArkError(f"Lipsește sau e deteriorat certificatul {p}.") from None
    return hashlib.sha256(raw).hexdigest()[:12], raw


def _save_ca(fp: str, raw: bytes):
    website.caddy_dir().mkdir(parents=True, exist_ok=True)
    _ca_file(fp).write_bytes(raw)


def _drop_ca(keep: str = ""):
    for p in website.caddy_dir().glob("ark-ca-*.crt"):
        if p != _ca_file(keep):
            p.unlink(missing_ok=True)


def _ask(port: int, sni: str, ca: bytes | None = None) -> bool:
    """Răspunde ARK Manager la acest port, pentru acest nume? Cu „ca”, certificatul se verifică exact cum o face Caddy."""
    if ca:
        ctx = ssl.create_default_context(cadata=ca.decode("ascii", "ignore"))
        ctx.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)
    else:                                                # certificatul public a fost deja verificat cu cert_for
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock, ctx.wrap_socket(sock, server_hostname=sni) as s:
        s.sendall(f"GET /api/me HTTP/1.1\r\nHost: {sni}\r\nConnection: close\r\n\r\n".encode())
        r = HTTPResponse(s)
        r.begin()
        try:
            return r.status == 200 and "authed" in json.loads(r.read(65536))
        except (ValueError, TypeError):
            return False


# ============================================================ stare, pornire, oprire
def status() -> dict:
    pub, h = CONFIG.get("public", {}), cfg()
    dom = str(pub.get("domain") or "")
    out = {**_st, "panel": bool(pub.get("active")) and not pub.get("pending"), "domain": h.get("domain", ""), "url": url(), "cert": None,
           "suggest": f"ark.{dom.split('.', 1)[1]}" if dom.count(".") >= 2 else "", "public_ip": "", "proxy_ip": PROXY_IP, "manager": None, "problem": ""}
    try:
        out["public_ip"] = website.public_ip()
    except Exception:  # noqa: BLE001
        pass
    try:
        m = _manager()
        out["manager"] = {k: m[k] for k in ("port", "https", "aware", "no2fa")}
    except ark.ArkError as e:
        out["problem"] = str(e)
    if out["url"]:
        out["cert"] = publicaccess.cert_for(h["domain"], 443)
    return out


def _check_name(domain: str):
    from . import companion
    if not publicaccess.DOMAIN_RE.match(domain):
        raise ark.ArkError("Domeniu invalid (ex: ark.esurvey.ro).")
    used = {**{d: "site-ul firmei" for d in website.names()}, **companion.used_domains()}
    if domain in used:
        raise ark.ArkError(f"Numele acesta e folosit de {used[domain]}. ARK Manager are nevoie de un nume al lui (ex: ark.esurvey.ro).")


def enable(domain: str, user: str):
    from . import companion
    pub = CONFIG.get("public", {})
    if not pub.get("active") or pub.get("pending"):
        raise ark.ArkError("Activează întâi adresa publică a panoului (din Setări): ARK Manager folosește același server web.")
    if publicaccess._state().get("running") or companion.any_public_running():
        raise ark.ArkError("O schimbare este deja în curs.")
    if cfg().get("domain"):
        raise ark.ArkError("Accesul din internet e deja activ. Oprește-l întâi ca să schimbi adresa.")
    domain = publicaccess._clean_domain(domain)
    _check_name(domain)
    m = _manager()
    if not m["https"]:
        raise ark.ArkError("Pornește întâi HTTPS în ARK Manager (Panel settings).")
    if not m["aware"]:
        raise ark.ArkError("Versiunea instalată de ARK Manager nu știe să lucreze în spatele serverului web: ar vedea toți vizitatorii cu aceeași adresă, "
                           "iar câteva parole greșite ale unui străin te-ar bloca și pe tine. Actualizează-l, apoi încearcă din nou.")
    fp, raw = _read_ca(m["dir"])
    try:
        ok, why = _ask(m["port"], "localhost", raw), ""
    except (OSError, HTTPException) as e:
        ok, why = False, f" ({e})"
    if not ok:
        raise ark.ArkError(f"ARK Manager nu răspunde la https://127.0.0.1:{m['port']} cu certificatul lui{why}. Verifică să fie pornit."[:400])
    owner = publicaccess._port_owner(443)
    if owner and owner.lower() not in ("caddy.exe", "caddy"):
        raise ark.ArkError(f"Portul 443 e folosit de „{owner}”.")
    ips, me = companion.Companion._dns(domain), website.public_ip()
    if not ips or (me and me not in ips):
        raise ark.ArkError(f"{domain} " + (f"indică spre {', '.join(ips)}" if ips else "nu există încă în DNS")
                           + f". Fă în ClouDNS o înregistrare A: {domain} → {me or 'IP-ul public al serverului'}, apoi încearcă din nou peste câteva minute.")
    _save_ca(fp, raw)
    pub["ark"] = {"domain": domain, "port": m["port"], "ca": fp, "pending": True}
    save_config(CONFIG)
    try:
        website.reload()
    except Exception as e:  # noqa: BLE001
        _undo()
        raise ark.ArkError(f"Serverul web nu a acceptat configurația: {e}"[:400]) from None
    _st.update(running=True, step=f"Cer certificat Let's Encrypt pentru {domain}… (până la 2 minute)", error=None)
    threading.Thread(target=_finish, args=(domain, user), daemon=True, name="ark-public").start()


def _undo():
    CONFIG.get("public", {}).pop("ark", None)
    save_config(CONFIG)
    try:
        website.reload()
        _drop_ca()                                       # doar după ce Caddy nu-l mai folosește
    except Exception:  # noqa: BLE001
        pass


def _reaches(domain: str) -> bool:
    for _ in range(3):
        try:
            if _ask(443, domain):
                return True
        except (OSError, HTTPException):
            pass
        time.sleep(3)
    return False


def _finish(domain: str, user: str):
    err = None
    try:
        end = time.time() + publicaccess.CERT_WAIT
        while not (real := publicaccess.cert_for(domain, 443).get("real")) and time.time() < end:
            time.sleep(5)
        if not real:
            tail = publicaccess._caddy_log_tail()
            err = f"Nu am obținut certificat pentru {domain}; accesul din internet a rămas oprit." + (f" Mesaj Caddy: {tail}" if tail else "")
        elif not _reaches(domain):
            err = f"Certificatul pentru {domain} e bun, dar serverul web nu ajunge la ARK Manager; accesul din internet a rămas oprit."
        else:
            CONFIG["public"]["ark"]["pending"] = False
            save_config(CONFIG)
            publicaccess._audit(user, f"{NAME}: acces din internet activat", f"https://{domain}")
    except Exception as e:  # noqa: BLE001
        err = f"Activarea nu a reușit: {e}"
    if err:
        _undo()
        publicaccess._audit(user, f"{NAME}: acces din internet neactivat", err[:300])
    _st.update(running=False, step="", error=err and err[:900])


def disable(user: str):
    if _st["running"]:
        raise ark.ArkError("O schimbare este deja în curs.")
    dom = cfg().get("domain")
    if not dom:
        raise ark.ArkError("Accesul din internet nu este activ.")
    _undo()
    _st.update(error=None)
    publicaccess._audit(user, f"{NAME}: acces din internet oprit", dom)


# ============================================================ urmărire
def refresh() -> bool:
    """Managerul și-a schimbat portul sau autoritatea (după o restaurare, de exemplu): regula se rescrie singură."""
    h = cfg()
    if not h.get("domain") or h.get("pending") or _st["running"]:
        return False
    d = ark.find_dir()
    try:
        port, (fp, raw) = _conf(d)[1] if d else 0, _read_ca(d or "")
    except ark.ArkError:
        return False                                     # dosarul lipsește acum: rămâne ce mergea
    if not port or ((port, fp) == (h.get("port"), h.get("ca")) and _ca_file(fp).exists()):
        return False
    _save_ca(fp, raw)
    h.update(port=port, ca=fp)
    save_config(CONFIG)
    website.reload()
    _drop_ca(fp)
    return True


def _loop():
    if cfg().get("pending"):                             # activare întreruptă de repornirea panoului
        _undo()
    while True:
        try:
            refresh()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(60)


def start_watch():
    threading.Thread(target=_loop, daemon=True, name="ark-public-watch").start()
