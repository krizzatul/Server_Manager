"""Paza accesului la panou: ce nu se poate face din greșeală și cine repornește serverul web.

Panoul e administrat și din afara rețelei. O acțiune care îi taie accesul nu mai poate fi reparată de acolo, așa că:
- acțiunile care opresc panoul sau îi închid porturile sunt refuzate (unele doar pentru cine e conectat din afară);
- serverul web (Caddy), prin care se ajunge la panou, e urmărit și repornit. Dacă nu mai pornește deloc, panoul revine pe
  portul lui, fără Caddy, ca la o pornire nereușită.
"""
import logging
import socket
import threading
import time

import psutil

from . import alerts, publicaccess, security, website, winops
from .config import CONFIG, IS_WINDOWS
from .winops import WinOpsError

log = logging.getLogger("servermanager")
PANEL_TASK = "servermanager"
# fără ele, serverul pierde rețeaua sau firewall-ul, ori panoul nu mai pornește odată cu Windows-ul
SERVICES = {"bfe", "mpssvc", "dhcp", "nsi", "schedule", "eventlog", "rpcss", "rpceptmapper", "dcomlaunch"}
WEB_EXE = ("caddy", "caddy.exe")


def public_on() -> bool:
    return bool(CONFIG.get("public", {}).get("active"))


def outside(ip: str) -> bool:
    return not security._is_private(ip)


# ============================================================ acțiuni refuzate
def check_block_rule(d: dict, ip: str):
    """O regulă de blocare care ar acoperi porturile panoului pentru toată lumea sau pentru cine o face."""
    if str(d.get("direction")) != "Inbound" or str(d.get("action")) != "Block" or str(d.get("protocol") or "TCP").upper() not in ("TCP", "ANY", "6"):
        return
    prog = str(d.get("program") or "").strip().lower().replace("/", "\\").rsplit("\\", 1)[-1]
    if prog not in ("", "any", "caddy.exe", "python.exe", "pythonw.exe") or not security._opens_panel(str(d.get("localPort") or "Any")):
        return
    from .settings import _covers
    addr = [x.strip() for x in str(d.get("remoteAddress") or "Any").split(",") if x.strip()] or ["Any"]
    if any(security._is_any(x) for x in addr) or _covers(addr, ip):
        raise WinOpsError("Regula ar bloca și porturile panoului, deci ai pierde accesul la el. Alege portul sau adresa pe care vrei s-o blochezi, "
                          "fără 80, 443 și portul panoului.")


def check_rule_enable(name: str, ip: str):
    r = next((x for x in winops.list_firewall_rules(True) if str(x.get("name")).lower() == name.lower()), None)
    if r:
        check_block_rule(r, ip)


def check_process(pid: int):
    me = psutil.Process()
    if pid in {me.pid, *(p.pid for p in me.parents())}:
        raise WinOpsError("Procesul ține panoul pornit. Ca să repornești panoul, folosește Setări → Sistem.")
    if public_on() and psutil.Process(pid).name().lower() in WEB_EXE:
        raise WinOpsError("Prin serverul web (Caddy) se ajunge la panou. Ca să-l repornești, folosește aplicația Site web.")


def check_service(name: str, action: str):
    if name.strip().lower() in SERVICES and action not in ("start", "Automatic"):
        raise WinOpsError("De acest serviciu depind rețeaua serverului și pornirea panoului; nu poate fi oprit din panou.")


def check_task(name: str, action: str):
    n = name.strip().lower()
    if action == "stop" and n == PANEL_TASK:
        raise WinOpsError("Sarcina ține panoul pornit. Ca să repornești panoul, folosește Setări → Sistem.")
    if action == "stop" and public_on() and n == str(website.cfg()["task"]).lower():
        raise WinOpsError("Prin serverul web se ajunge la panou. Ca să-l repornești, folosește aplicația Site web.")


def check_shutdown(ip: str):
    if outside(ip):
        raise WinOpsError("Ești conectat din afara rețelei: un server oprit nu mai poate fi pornit din panou. Poți folosi „Repornește”; oprirea se face din birou.")


def check_public_off(ip: str):
    if outside(ip):
        raise WinOpsError("Ești conectat din afara rețelei, prin această adresă. Dezactiveaz-o din birou, ca să nu pierzi accesul la panou.")


# ============================================================ serverul web
EVERY, MISSES, GIVE_UP = 20, 3, 6            # verificare la 20 s; repornire după un minut; după 6 încercări, panoul pe portul lui
# front: 443 a răspuns de la ultima pornire. Pe unele setări (site oprit, restricții care nu se pot traduce) 443 nu e deschis deloc,
# iar panoul merge doar pe portul lui; atunci lipsa lui 443 nu e o problemă.
_st = {"miss": 0, "tries": 0, "next": 0.0, "front": False}


def _answers(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=3):
            return True
    except OSError:
        return False


def _busy() -> bool:
    """O schimbare pornită de panou oprește și pornește ea însăși serverul web."""
    return bool(website._caddy_install["running"] or publicaccess._resuming or publicaccess._state().get("running"))


def step(now: float) -> str:
    pub = CONFIG.get("public", {})
    if not pub.get("active") or pub.get("pending") or _busy():
        _st.update(miss=0)
        return ""
    port = int(pub["port"])
    alive = website.is_running()
    panel = alive and _answers(port)
    front = alive and _answers(443)
    if panel and (front or not _st["front"]):
        _st["front"] = front
        if _st["tries"]:
            publicaccess._audit("sistem", "serverul web", "răspunde din nou, după repornirea automată")
        _st.update(miss=0, tries=0, next=0.0)
        return ""
    _st["miss"] += 1
    if _st["miss"] < MISSES or now < _st["next"]:
        return ""
    if panel and _st["tries"]:               # repornirea n-a readus 443, dar la panou se ajunge: nu se insistă
        _st["front"] = False
        return ""
    if _st["tries"] >= GIVE_UP:
        reason = "Serverul web (Caddy) nu a mai pornit, nici după mai multe încercări; panoul răspunde direct pe portul lui."
        alerts.notify("site_down", "Panoul a trecut pe portul lui", f"{reason} Intră pe https://{pub['domain']}:{port} și reactivează adresa publică din "
                      "Setări → Acces și securitate. Browserul poate avertiza că certificatul nu e de încredere.", "crit")
        publicaccess.revert_config(reason)
        from . import runtime
        runtime.request_restart(3.0, full=True)
        _st.update(miss=0, tries=0, next=now + 600)
        return "revenire"
    _st["tries"] += 1
    _st["next"] = now + min(60 * _st["tries"], 300)
    try:
        if alive:
            website.control("restart")
        else:
            website.ensure_running()
        result = "repornit automat: " + ("nu răspundea" if alive else "se oprise")
    except Exception as e:  # noqa: BLE001 — se încearcă din nou
        result = f"repornire automată nereușită: {str(e)[:200]}"
    publicaccess._audit("sistem", "serverul web", result)
    return "repornire"


def _loop():
    while True:
        time.sleep(EVERY)
        try:
            step(time.monotonic())
        except Exception as e:  # noqa: BLE001
            log.warning("paza serverului web: %r", e)


def start():
    if IS_WINDOWS:
        threading.Thread(target=_loop, daemon=True, name="paza-web").start()
