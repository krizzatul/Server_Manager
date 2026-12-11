"""Adresa publică a panoului (ex: https://esrv.go.ro:8443) cu certificat Let's Encrypt.

Caddy preia portul public (8443) și obține certificatul; panoul ascultă doar intern pe 127.0.0.1:8444.
Trecerea are plasă de siguranță: dacă în 150 de secunde Caddy nu servește certificatul real, revenim automat.
"""
import ipaddress
import re
import socket
import ssl
import threading
import time
from datetime import datetime

import psutil

from . import runtime, website
from .config import CONFIG, IS_WINDOWS, save_config

INTERNAL_PORT = 8444
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
_state = {"running": False, "step": "", "error": None, "result": None}


class PublicError(Exception):
    pass


def lan_ips() -> list[str]:
    out = []
    for nic, addrs in psutil.net_if_addrs().items():
        for a in addrs:
            if a.family == socket.AF_INET:
                try:
                    ip = ipaddress.ip_address(a.address)
                except ValueError:
                    continue
                if ip.is_private and not ip.is_loopback and not ip.is_link_local:
                    out.append(a.address)
    return sorted(set(out))


def status() -> dict:
    pub = CONFIG.get("public", {})
    out = {"active": bool(pub.get("active")), "domain": pub.get("domain", ""), "port": pub.get("port", CONFIG["port"]),
           "state": dict(_state), "caddy": website.caddy_install_state(), "windows": IS_WINDOWS,
           "lan_ips": lan_ips(), "public_ip": None, "dns": None, "cert": None}
    if pub.get("domain"):
        try:
            out["dns"] = sorted({a[4][0] for a in socket.getaddrinfo(pub["domain"], None, socket.AF_INET)})
        except OSError:
            out["dns"] = []
    try:
        out["public_ip"] = website.public_ip()
    except Exception:
        pass
    if pub.get("active"):
        out["cert"] = cert_for(pub["domain"], int(pub["port"]))
    return out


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


def _port_owner(port: int) -> str | None:
    for c in psutil.net_connections(kind="tcp"):
        if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == port:
            try:
                return psutil.Process(c.pid).name() if c.pid else "Sistem"
            except psutil.Error:
                return "?"
    return None


def enable(domain: str, user: str):
    """Pornește trecerea în fundal; starea se citește din status()."""
    if not IS_WINDOWS:
        raise PublicError("Disponibil doar pe Windows.")
    domain = (domain or "").strip().lower().removeprefix("https://").split("/")[0].split(":")[0]
    if not DOMAIN_RE.match(domain):
        raise PublicError("Domeniu invalid (ex: esrv.go.ro).")
    if CONFIG.get("public", {}).get("active"):
        raise PublicError("Adresa publică este deja activă. Dezactiveaz-o întâi ca s-o schimbi.")
    if _state["running"]:
        raise PublicError("O schimbare este deja în curs.")
    for port in (80,):
        owner = _port_owner(port)
        if owner and owner.lower() not in ("caddy.exe", "caddy"):
            raise PublicError(f"Portul {port} e folosit de „{owner}”. Let's Encrypt are nevoie de el ca să verifice domeniul.")
    _state.update(running=True, step="Pregătesc…", error=None, result=None)
    threading.Thread(target=_enable_run, args=(domain, user), daemon=True).start()


def _audit(user, action, detail):
    try:
        from .auth import audit
        audit(user, action, detail, "")
    except Exception:
        pass


def _enable_run(domain: str, user: str):
    st = _state
    prev = {"host": CONFIG["host"], "port": CONFIG["port"], "tls": CONFIG["tls"]}
    public_port = int(CONFIG["port"])
    switched = False
    try:
        if not website.caddy_exe().exists():
            st["step"] = "Instalez serverul web (Caddy)…"
            website.install_caddy(wait=True)
        st["step"] = "Mut panoul în spatele serverului web…"
        CONFIG["public"] = {"active": True, "domain": domain, "port": public_port, "lan_ips": lan_ips(), "prev": prev,
                            "since": datetime.now().isoformat(timespec="seconds")}
        CONFIG.update(host="127.0.0.1", port=INTERNAL_PORT, tls=False)
        save_config(CONFIG)
        website.write_caddyfile()
        website._run([str(website.caddy_exe()), "validate", "--config", "Caddyfile", "--adapter", "caddyfile"])
        switched = True
        runtime.request_restart(1.0)          # panoul repornește pe 127.0.0.1:8444 și eliberează portul public
        for _ in range(60):
            time.sleep(1)
            if _port_owner(public_port) is None:
                break
        st["step"] = "Pornesc serverul web și cer certificatul de la Let's Encrypt…"
        website.ensure_running()
        deadline = time.time() + 150
        last = None
        while time.time() < deadline:
            time.sleep(5)
            last = cert_for(domain, public_port)
            if last.get("ok") and last.get("real"):
                st.update(step="Gata.", result={"cert": last})
                _audit(user, "adresă publică activată", f"https://{domain}:{public_port} ({last['issuer']})")
                return
        raise PublicError("Certificatul nu a putut fi obținut în 2 minute. Verifică: portul 80 redirecționat în router spre "
                          "acest server și domeniul să indice spre IP-ul public al serverului." +
                          (f" Ultimul răspuns: {last.get('error') or last.get('issuer')}" if last else ""))
    except Exception as e:
        st["error"] = str(e)[:500]
        if switched:
            st["step"] = "Revin la configurația anterioară…"
            _revert(prev)
        else:
            CONFIG.pop("public", None)
            save_config(CONFIG)
        _audit(user, "adresă publică: eșuat, revenit automat", str(e)[:300])
    finally:
        st["running"] = False


def _revert(prev: dict):
    CONFIG.pop("public", None)
    CONFIG.update(host=prev["host"], port=prev["port"], tls=prev["tls"])
    save_config(CONFIG)
    try:
        website.write_caddyfile()
        if website.is_running():
            if website.cfg().get("enabled"):
                website.reload()          # eliberează portul public
            else:
                website.control("stop")
    except Exception:
        pass
    for _ in range(30):
        if _port_owner(prev["port"]) in (None, "python.exe", "python"):
            break
        time.sleep(1)
    runtime.request_restart(1.0)


def disable(user: str):
    pub = CONFIG.get("public", {})
    if not pub.get("active"):
        raise PublicError("Adresa publică nu este activă.")
    prev = pub.get("prev") or {"host": "0.0.0.0", "port": pub.get("port", 8443), "tls": True}
    prev["port"] = int(pub.get("port", prev["port"]))
    _audit(user, "adresă publică dezactivată", pub.get("domain", ""))
    threading.Thread(target=_revert, args=(prev,), daemon=True).start()
