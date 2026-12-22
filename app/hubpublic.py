"""eSurvey AI Hub din internet, prin serverul web al panoului (Caddy): https://ai.esurvey.ro:8443.

Hub-ul rămâne pe portul lui, deschis în firewall doar pentru rețeaua biroului. Caddy, care ascultă deja portul public al
panoului, trimite spre el (127.0.0.1) cererile venite pe numele ales. Nu se deschide niciun port nou.
Hub-ul acceptă cererile venite prin Caddy doar după ce primește numele în data\\public.json, scris aici abia după ce
certificatul Let's Encrypt e obținut. Din internet, Hub-ul cere mereu parolă și cod 2FA.
"""
import json
import os
import socket
import threading
import time
from pathlib import Path

from . import hub, publicaccess, website
from .config import CONFIG, save_config

MIN_HUB = "0.6.0"                  # prima versiune care cere 2FA la accesul din internet
_st = {"running": False, "step": "", "error": None}


def cfg() -> dict:
    """{„domain”, „port”, „https”, „pending”} cât e activ sau în curs de activare."""
    pub = CONFIG.get("public", {})
    return (pub.get("hub") or {}) if pub.get("active") else {}


def caddy_block() -> str:
    h = cfg()
    if not h.get("domain"):
        return ""
    https = h.get("https", True)
    skip = "\n\t\ttransport http {\n\t\t\ttls_insecure_skip_verify\n\t\t}" if https else ""
    return f"""
{h['domain']}:{int(CONFIG['public']['port'])} {{
\treverse_proxy {'https' if https else 'http'}://127.0.0.1:{int(h['port'])} {{
\t\tflush_interval -1{skip}
\t}}
}}
"""


def _tell_hub(domain: str):
    """Scrie (sau șterge) numele public pentru Hub; el îl citește la următoarea cerere, fără repornire."""
    d = hub.find_dir()
    if not d:
        return
    p = Path(d) / "data" / "public.json"
    if not domain:
        p.unlink(missing_ok=True)
        return
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"domain": domain, "port": int(CONFIG["public"]["port"])}), encoding="utf-8")
    os.replace(tmp, p)


def sync():
    """Hub-ul află exact ce e activ acum."""
    h = cfg()
    try:
        _tell_hub(h["domain"] if h.get("domain") and not h.get("pending") else "")
    except OSError:
        pass


def resume():
    """La pornirea panoului: o activare întreruptă de repornire se anulează; altfel doar reamintim Hub-ului starea."""
    if cfg().get("pending"):
        _undo()
    else:
        sync()


def _dns(domain: str) -> list:
    try:
        return sorted({a[4][0] for a in socket.getaddrinfo(domain, None, socket.AF_INET)})
    except OSError:
        return []


def status() -> dict:
    pub, h, d = CONFIG.get("public", {}), cfg(), hub.find_dir()
    name = hub._cfg(d)["name"] if d else ""
    base = name.split(".", 1)[1] if name.count(".") >= 2 else ""
    out = {**_st, "panel": bool(pub.get("active")) and not pub.get("pending"), "domain": h.get("domain", ""), "port": pub.get("port"),
           "suggest": f"ai.{base}" if base else "", "cert": None, "public_ip": ""}
    try:
        out["public_ip"] = website.public_ip()
    except Exception:  # noqa: BLE001
        pass
    if h.get("domain"):
        out["url"] = f"https://{h['domain']}:{pub['port']}/"
        if not h.get("pending"):
            out["cert"] = publicaccess.cert_for(h["domain"], int(pub["port"]))
    return out


def enable(domain: str, user: str):
    from .updater import newer
    pub = CONFIG.get("public", {})
    if not pub.get("active") or pub.get("pending"):
        raise hub.HubError("Activează întâi adresa publică a panoului (din Setări): Hub-ul folosește același server web.")
    if _st["running"] or publicaccess._state().get("running"):
        raise hub.HubError("O schimbare este deja în curs.")
    if cfg().get("domain"):
        raise hub.HubError("Accesul din internet e deja activ. Oprește-l întâi ca să schimbi adresa.")
    domain = publicaccess._clean_domain(domain)
    if not publicaccess.DOMAIN_RE.match(domain):
        raise hub.HubError("Domeniu invalid (ex: ai.esurvey.ro).")
    if domain in [pub["domain"], *pub.get("extra", [])]:
        raise hub.HubError("Numele acesta e folosit de panou. Hub-ul are nevoie de un nume al lui (ex: ai.esurvey.ro).")
    from . import companion
    other = {k: v for k, v in companion.used_domains().items() if v not in ("panou", "eSurvey AI Hub")}
    if domain in other:
        raise hub.HubError(f"Numele acesta e folosit de {other[domain]}. Hub-ul are nevoie de un nume al lui (ex: ai.esurvey.ro).")
    if companion.any_public_running():
        raise hub.HubError("O schimbare este deja în curs.")
    d = hub.find_dir()
    if not d:
        raise hub.HubError("Nu găsesc eSurvey AI Hub pe acest server.")
    ver = (Path(d) / "VERSION").read_text(encoding="utf-8").strip()
    if newer(MIN_HUB, ver):
        raise hub.HubError(f"Actualizează întâi Hub-ul: accesul din internet cere versiunea {MIN_HUB} (instalată: {ver}).")
    c = hub._cfg(d)
    if domain == c["name"].lower():
        raise hub.HubError(f"{domain} e adresa din birou. Alege alt nume pentru internet (ex: ai.esurvey.ro), ca să rămână și ea valabilă.")
    # versiunea care chiar rulează, nu doar cea de pe disc: una veche nu ar cere 2FA
    run = (hub._health(c["port"], c["https"]) or {}).get("version")
    if not run:
        raise hub.HubError("Hub-ul nu răspunde acum; pornește-l și încearcă din nou.")
    if newer(MIN_HUB, str(run)):
        raise hub.HubError(f"Hub-ul rulează încă versiunea {run}; repornește-l după actualizare și încearcă din nou.")
    ips, me = _dns(domain), website.public_ip()
    if not ips or (me and me not in ips):
        raise hub.HubError(f"{domain} " + (f"indică spre {', '.join(ips)}" if ips else "nu există încă în DNS")
                           + f". Fă în ClouDNS o înregistrare A: {domain} → {me or 'IP-ul public al serverului'}, apoi încearcă din nou peste câteva minute.")
    pub["hub"] = {"domain": domain, "port": c["port"], "https": c["https"], "pending": True}
    save_config(CONFIG)
    try:
        website.reload()
    except Exception as e:  # noqa: BLE001
        _undo()
        raise hub.HubError(f"Serverul web nu a acceptat configurația: {e}"[:400]) from None
    _st.update(running=True, step=f"Cer certificat Let's Encrypt pentru {domain}… (până la 2 minute)", error=None)
    threading.Thread(target=_finish, args=(domain, user), daemon=True, name="hub-public").start()


def _undo():
    CONFIG.get("public", {}).pop("hub", None)
    save_config(CONFIG)
    sync()
    try:
        website.reload()
    except Exception:  # noqa: BLE001
        pass


def _finish(domain: str, user: str):
    err = None
    try:
        port, end = int(CONFIG["public"]["port"]), time.time() + publicaccess.CERT_WAIT
        while not (real := publicaccess.cert_for(domain, port).get("real")) and time.time() < end:
            time.sleep(5)
        if real:
            CONFIG["public"]["hub"]["pending"] = False
            save_config(CONFIG)
            _tell_hub(domain)
            publicaccess._audit(user, "AI Hub: acces din internet activat", f"https://{domain}:{port}")
        else:
            tail = publicaccess._caddy_log_tail()
            err = f"Nu am obținut certificat pentru {domain}; accesul din internet a rămas oprit." + (f" Mesaj Caddy: {tail}" if tail else "")
    except Exception as e:  # noqa: BLE001
        err = f"Activarea nu a reușit: {e}"
    if err:
        _undo()
        publicaccess._audit(user, "AI Hub: acces din internet neactivat", err[:300])
    _st.update(running=False, step="", error=err and err[:900])


def disable(user: str):
    if _st["running"]:
        raise hub.HubError("O schimbare este deja în curs.")
    dom = cfg().get("domain")
    if not dom:
        raise hub.HubError("Accesul din internet nu este activ.")
    _undo()                            # întâi Hub-ul refuză, apoi numele dispare și din serverul web
    _st.update(error=None)
    publicaccess._audit(user, "AI Hub: acces din internet oprit", dom)
