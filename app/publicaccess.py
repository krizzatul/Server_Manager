"""Adresa publică a panoului (ex: https://panou.esurvey.ro) cu certificat Let's Encrypt.

Caddy preia portul panoului (ex: 8443) și portul 443 și obține certificatul; panoul ascultă doar intern (127.0.0.1:8444+).

Trecerea e făcută ca o mică „mașină de stări” salvată în configurație, ca să supraviețuiască repornirii panoului:
  1. enable(): verifică, instalează Caddy, salvează configurația nouă cu public.pending=True, repornește panoul
  2. resume() (la pornirea noului proces): pornește Caddy, așteaptă certificatul real până la 150 s
     → reușit: pending=False   → eșuat: revert_config() + repornire pe configurația veche
Plase de siguranță suplimentare: preflight() și main.run() revin dacă panoul nu poate porni pe portul intern;
la fiecare pornire cu adresa publică activă se verifică că serverul web rulează (altfel îl pornește sau revine).
"""
import ipaddress
import re
import os
import socket
import ssl
import threading
import time
from datetime import datetime

import psutil

from . import runtime, webguard, website
from .config import CONFIG, DATA_DIR, IS_WINDOWS, read_json, save_config, write_json

DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
STATE_FILE = DATA_DIR / "public_state.json"
CERT_WAIT = 150
_lock = threading.Lock()
_resuming = False


class PublicError(Exception):
    pass


# ============================================================ stare (păstrată pe disc, peste reporniri)
def _state() -> dict:
    return read_json(STATE_FILE, {"running": False, "step": "", "error": None, "time": None})


def _set_state(**kw):
    st = _state()
    st.update(kw, time=datetime.now().isoformat(timespec="seconds"))
    write_json(STATE_FILE, st)


def _audit(user, action, detail):
    try:
        from .auth import audit
        audit(user or "sistem", action, detail, "")
    except Exception:
        pass


# ============================================================ utilitare
def lan_ips() -> list[str]:
    out = []
    for addrs in psutil.net_if_addrs().values():
        for a in addrs:
            if a.family == socket.AF_INET:
                try:
                    ip = ipaddress.ip_address(a.address)
                except ValueError:
                    continue
                if ip.is_private and not ip.is_loopback and not ip.is_link_local:
                    out.append(a.address)
    return sorted(set(out))


def _port_owner(port: int) -> str | None:
    try:
        conns = psutil.net_connections(kind="tcp")
    except psutil.Error:
        return None
    for c in conns:
        if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == port:
            try:
                return psutil.Process(c.pid).name() if c.pid else "Sistem"
            except psutil.Error:
                return "?"
    return None


def _can_bind(port: int) -> bool:
    """Încercăm efectiv să ocupăm portul: pe Windows, Hyper-V/WSL/Docker rezervă blocuri de porturi
    (netsh int ipv4 show excludedportrange) în care nimic nu ascultă, dar nici nu se poate porni ceva."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name != "nt":   # pe Linux, TIME_WAIT ar da fals negativ; pe Windows opțiunea are alt sens
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def _free_internal_port() -> int:
    try:  # portul AI Hub-ului rămâne al lui, chiar dacă Hub-ul e oprit în acest moment
        from . import hub
        d = hub.find_dir()
        hub_port = hub._cfg(d)["port"] if d else hub.DEFAULT_PORT
    except Exception:  # noqa: BLE001
        hub_port = None
    try:  # la fel porturile celorlalte aplicații ale firmei (eSurvey Dosare: 8700)
        from . import companion
        taken = companion.ports()
    except Exception:  # noqa: BLE001
        taken = set()
    for p in list(range(8444, 8500)) + list(range(18444, 18500)) + list(range(28444, 28500)):
        if p != hub_port and p not in taken and _port_owner(p) is None and _can_bind(p):
            return p
    raise PublicError("Nu am găsit un port intern liber pentru panou.")


def cert_for(domain: str, port: int) -> dict:
    try:
        from cryptography import x509
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with socket.create_connection(("127.0.0.1", port), timeout=3) as sock:
            with ctx.wrap_socket(sock, server_hostname=domain) as s:
                der = s.getpeercert(binary_form=True)
        c = x509.load_der_x509_certificate(der)
        org = next((a.value for a in c.issuer if a.oid.dotted_string == "2.5.4.10"), c.issuer.rfc4514_string())
        exp = c.not_valid_after_utc if hasattr(c, "not_valid_after_utc") else c.not_valid_after
        real = any(k in str(org) for k in ("Let's Encrypt", "ZeroSSL", "Google Trust"))
        return {"ok": True, "issuer": str(org), "expires": exp.strftime("%Y-%m-%d"), "real": real}
    except Exception as e:
        return {"ok": False, "error": str(e)[:160]}


def _caddy_log_tail(n=6) -> str:
    p = website.caddy_dir() / "logs" / "caddy.log"
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
    except OSError:
        return ""
    errs = [l for l in lines if '"error"' in l or "challenge" in l.lower()]
    out = []
    for l in errs[-n:]:
        m = re.search(r'"(?:error|msg)":"([^"]{0,300})', l)
        out.append(m.group(1) if m else l[:300])
    return " | ".join(out)


# ============================================================ starea pentru interfață
def status() -> dict:
    pub = CONFIG.get("public", {})
    st = _state()
    out = {"active": bool(pub.get("active")), "pending": bool(pub.get("pending")), "domain": pub.get("domain", ""),
           "port": pub.get("port", CONFIG["port"]), "state": st, "caddy": website.caddy_install_state(),
           "windows": IS_WINDOWS, "lan_ips": lan_ips(), "public_ip": None, "dns": None, "cert": None,
           "last_domain": st.get("domain", "")}
    dom = pub.get("domain") or st.get("domain")
    if dom:
        try:
            out["dns"] = sorted({a[4][0] for a in socket.getaddrinfo(dom, None, socket.AF_INET)})
        except OSError:
            out["dns"] = []
    try:
        out["public_ip"] = website.public_ip()
    except Exception:
        pass
    if pub.get("active"):
        out["cert"] = cert_for(pub["domain"], int(pub["port"]))
        out["url"] = webguard.url(pub["domain"])
        out["extra"] = []
        for d in pub.get("extra", []):
            try:
                dns = sorted({a[4][0] for a in socket.getaddrinfo(d, None, socket.AF_INET)})
            except OSError:
                dns = []
            out["extra"].append({"domain": d, "dns": dns, "cert": cert_for(d, int(pub["port"])), "url": webguard.url(d)})
    return out


# ============================================================ domenii suplimentare (ex: www.esurvey.ro:8443)
def _clean_domain(d: str) -> str:
    return (d or "").strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0].split(":")[0]


def set_extra(text: str, user: str):
    """Schimbă lista de domenii suplimentare pe care răspunde panoul, fără repornirea lui (doar Caddy se reîncarcă).
    Pentru fiecare domeniu nou se cere certificat; dacă nu vine în 2 minute, domeniul e scos la loc."""
    pub = CONFIG.get("public", {})
    if not pub.get("active") or pub.get("pending"):
        raise PublicError("Activează întâi adresa publică principală.")
    if _state().get("running"):
        raise PublicError("O schimbare este deja în curs.")
    new = []
    for d in re.split(r"[\s,;]+", text or ""):
        d = _clean_domain(d)
        if not d or d == pub["domain"] or d in new:
            continue
        if not DOMAIN_RE.match(d):
            raise PublicError(f"Domeniu invalid: {d}")
        if d == (pub.get("hub") or {}).get("domain"):
            raise PublicError(f"{d} e folosit de eSurvey AI Hub.")
        from . import companion
        other = {k: v for k, v in companion.used_domains().items() if v not in ("panou", "eSurvey AI Hub")}
        if d in other:
            raise PublicError(f"{d} e folosit de {other[d]}.")
        new.append(d)
    if len(new) > 10:
        raise PublicError("Cel mult 10 domenii suplimentare.")
    old = list(pub.get("extra", []))
    added = [d for d in new if d not in old]
    pub["extra"] = new
    save_config(CONFIG)
    try:
        website.reload()
    except Exception as e:
        pub["extra"] = old
        save_config(CONFIG)
        website.reload()
        raise PublicError(f"Serverul web nu a acceptat configurația: {e}")
    _audit(user, "adresă publică: domenii suplimentare", ", ".join(new) or "(niciunul)")
    if added:
        _set_state(running=True, step=f"Cer certificat Let's Encrypt pentru {', '.join(added)}…", error=None)
        threading.Thread(target=_check_extra, args=(added, int(pub["port"]), user), daemon=True).start()
    else:
        _set_state(running=False, step="", error=None)


def _check_extra(added: list, port: int, user):
    try:
        deadline = time.time() + CERT_WAIT
        pending = list(added)
        while pending and time.time() < deadline:
            time.sleep(5)
            pending = [d for d in pending if not (cert_for(d, port).get("real"))]
        if not pending:
            _set_state(running=False, step="Gata.", error=None)
            return
        pub = CONFIG.get("public", {})
        pub["extra"] = [d for d in pub.get("extra", []) if d not in pending]
        save_config(CONFIG)
        try:
            website.reload()
        except Exception:
            pass
        tail = _caddy_log_tail()
        reason = (f"Nu am obținut certificat pentru {', '.join(pending)} și l-am scos din listă. Verifică să indice spre "
                  f"IP-ul public al serverului (înregistrare A în DNS)." + (f" Mesaj Caddy: {tail}" if tail else ""))
        _set_state(running=False, step="", error=reason[:900])
        _audit(user, "adresă publică: domeniu scos automat", ", ".join(pending))
    except Exception as e:
        _set_state(running=False, step="", error=f"Eroare la domeniile suplimentare: {e}"[:500])


# ============================================================ activare
def enable(domain: str, user: str):
    if not IS_WINDOWS:
        raise PublicError("Disponibil doar pe Windows.")
    domain = (domain or "").strip().lower().removeprefix("https://").split("/")[0].split(":")[0]
    if not DOMAIN_RE.match(domain):
        raise PublicError("Domeniu invalid (ex: esrv.go.ro).")
    if CONFIG.get("public", {}).get("active"):
        raise PublicError("Adresa publică este deja activă. Dezactiveaz-o întâi ca s-o schimbi.")
    if _state().get("running"):
        raise PublicError("O schimbare este deja în curs.")
    owner = _port_owner(80)
    if owner and owner.lower() not in ("caddy.exe", "caddy"):
        raise PublicError(f"Portul 80 e folosit de „{owner}”. Let's Encrypt are nevoie de el ca să verifice domeniul.")
    owner = _port_owner(443)
    if owner and owner.lower() not in ("caddy.exe", "caddy"):
        raise PublicError(f"Portul 443 e folosit de „{owner}”. Serverul web al panoului are nevoie de el.")
    _set_state(running=True, step="Pregătesc…", error=None, domain=domain)
    threading.Thread(target=_enable_prepare, args=(domain, user), daemon=True).start()


def _enable_prepare(domain: str, user: str):
    try:
        if not website.caddy_exe().exists():
            _set_state(step="Instalez serverul web (Caddy)…")
            website.install_caddy(wait=True)
        internal = _free_internal_port()
        prev = {"host": CONFIG["host"], "port": CONFIG["port"], "tls": CONFIG["tls"]}
        CONFIG["public"] = {"active": True, "pending": True, "domain": domain, "port": int(CONFIG["port"]),
                            "internal_port": internal, "lan_ips": lan_ips(), "prev": prev, "user": user,
                            "since": datetime.now().isoformat(timespec="seconds")}
        CONFIG.update(host="127.0.0.1", port=internal, tls=False)
        try:
            website.write_caddyfile()
            website._run([str(website.caddy_exe()), "validate", "--config", "Caddyfile", "--adapter", "caddyfile"])
        except Exception:
            CONFIG.pop("public", None)
            CONFIG.update(prev)
            website.write_caddyfile()
            raise
        save_config(CONFIG)
        _set_state(step="Repornesc panoul pe portul intern…")
        _audit(user, "adresă publică: trecere pornită", f"https://{domain}:{prev['port']} (intern {internal})")
        runtime.request_restart(1.0, full=True)
    except Exception as e:
        _set_state(running=False, step="", error=str(e)[:500])


def resume():
    """Rulează la fiecare pornire a panoului."""
    from . import companion, hubpublic
    if IS_WINDOWS:
        threading.Thread(target=hubpublic.resume, daemon=True).start()
        threading.Thread(target=companion.resume_all, daemon=True).start()
    global _resuming
    pub = CONFIG.get("public", {})
    if not pub.get("active") or not IS_WINDOWS:
        if _state().get("running") and not pub.get("active"):
            _set_state(running=False, step="")
        return
    with _lock:
        if _resuming:
            return
        _resuming = True
    threading.Thread(target=_resume_run, args=(dict(pub),), daemon=True).start()


def _resume_run(pub: dict):
    global _resuming
    from . import companion, hubpublic
    port, domain = int(pub["port"]), pub["domain"]
    if not pub.get("pending") and _state().get("running"):
        _set_state(running=False, step="")   # o verificare de domenii suplimentare întreruptă de repornire
    try:
        # portul public trebuie eliberat de vechiul proces al panoului
        for _ in range(60):
            owner = _port_owner(port)
            if owner is None or owner.lower() in ("caddy.exe", "caddy"):
                break
            time.sleep(1)
        if pub.get("pending"):
            _set_state(running=True, step="Pornesc serverul web și cer certificatul de la Let's Encrypt…")
        webguard.sync()                      # restricțiile din firewall, înainte să deschidem numele pe 443
        website.ensure_running()
        hubpublic.sync()
        companion.sync_all()
        deadline = time.time() + (CERT_WAIT if pub.get("pending") else 90)
        last = None
        while time.time() < deadline:
            time.sleep(5)
            last = cert_for(domain, port)
            if last.get("ok") and (last.get("real") or not pub.get("pending")):
                if pub.get("pending"):
                    cur = CONFIG.get("public", {})
                    cur["pending"] = False
                    save_config(CONFIG)
                    _set_state(running=False, step="Gata.", error=None)
                    _audit(pub.get("user"), "adresă publică activată", f"{webguard.url(domain)} ({last['issuer']})")
                return
        if not pub.get("pending") and website.is_running():
            return   # pornire obișnuită: Caddy rulează, certificatul se reînnoiește singur
        reason = ("Certificatul nu a putut fi obținut în 2 minute." if pub.get("pending") else
                  "Serverul web (Caddy) nu răspunde pe portul public după pornire.")
        tail = _caddy_log_tail()
        if pub.get("pending"):
            reason += (" Verifică: portul 80 redirecționat în router spre acest server și domeniul să indice spre IP-ul "
                       "public al serverului.")
        if tail:
            reason += f" Mesaj Caddy: {tail}"
        elif last and not last.get("ok"):
            reason += f" ({last.get('error')})"
        revert_config(reason)
        runtime.request_restart(1.0, full=True)
    except Exception as e:
        revert_config(f"Eroare la trecerea pe adresa publică: {e}")
        runtime.request_restart(1.0, full=True)
    finally:
        _resuming = False


# ============================================================ revenire / dezactivare
def revert_config(reason: str | None):
    """Readuce panoul pe configurația de dinainte și eliberează portul public (fără repornire)."""
    pub = CONFIG.get("public", {})
    prev = pub.get("prev") or {"host": "0.0.0.0", "port": int(pub.get("port", 8443)), "tls": True}
    CONFIG.pop("public", None)
    CONFIG.update(host=prev["host"], port=int(prev["port"]), tls=prev["tls"])
    save_config(CONFIG)
    from . import companion, hubpublic
    hubpublic.sync()                 # fără adresa publică, nici Hub-ul nu mai răspunde din internet
    companion.sync_all()
    try:
        website.write_caddyfile()
        if website.is_running():
            if website.cfg().get("enabled"):
                website.reload()
            else:
                website.control("stop")
    except Exception:
        pass
    for _ in range(20):          # așteptăm să se elibereze portul public
        owner = _port_owner(int(prev["port"]))
        if owner is None or owner.lower().startswith("python"):
            break
        time.sleep(1)
    if reason:
        _set_state(running=False, step="", error=reason[:900])
        _audit(pub.get("user"), "adresă publică: revenit automat", reason[:300])
    else:
        _set_state(running=False, step="", error=None)


def disable(user: str):
    if not CONFIG.get("public", {}).get("active"):
        raise PublicError("Adresa publică nu este activă.")
    _audit(user, "adresă publică dezactivată", CONFIG["public"].get("domain", ""))
    _set_state(running=True, step="Revin la adresa internă…", error=None)

    def run():
        revert_config(None)
        runtime.request_restart(1.0, full=True)
    threading.Thread(target=run, daemon=True).start()


def preflight():
    """Înainte de pornirea serverului web: dacă portul intern e ocupat de alt program, revenim imediat."""
    pub = CONFIG.get("public", {})
    if not pub.get("active"):
        return
    port = int(CONFIG["port"])
    owner = _port_owner(port)
    if owner and not owner.lower().startswith("python"):
        revert_config(f"Portul intern {port} e folosit de „{owner}”.")
    elif not owner and not _can_bind(port):
        revert_config(f"Portul intern {port} nu poate fi folosit (e rezervat de Windows, de ex. pentru Hyper-V).")
