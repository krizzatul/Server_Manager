"""Verificări periodice pentru alerte: copii de siguranță, eSurvey AI Hub, eSurvey Dosare, Ollama, certificate și IP-ul public.

alerts.py le rulează la fiecare minut. Fiecare problemă trece prin alerts._cond: anunț la apariție, reamintire la 12 ore,
anunț la rezolvare. O verificare care dă eroare nu le oprește pe celelalte.
"""
import ipaddress
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

from .config import BACKUP_HISTORY_FILE, CONFIG, IS_WINDOWS, read_json, resolve_path

log = logging.getLogger("servermanager")
GRACE = timedelta(hours=2)      # cât poate întârzia un backup programat înainte să fie considerat ratat
CERT_DAYS = 14                  # Let's Encrypt se reînnoiește cu 30 de zile înainte; sub 14 înseamnă că nu reușește


def last_due(days: list, at: str | list, now: datetime) -> datetime | None:
    """Ultima oră la care trebuia să ruleze un program (zile 0–6, HH:MM sau mai multe ore), trecută de cel puțin GRACE."""
    if isinstance(at, list):
        return max(filter(None, (last_due(days, x, now) for x in at)), default=None)
    try:
        hh, mm = map(int, at.split(":"))
    except ValueError:
        return None
    for back in range(8):
        t = (now - timedelta(days=back)).replace(hour=hh, minute=mm, second=0, microsecond=0)
        if t.weekday() in days and t <= now - GRACE:
            return t
    return None


def missed(job: dict, last_run: str | None, now: datetime) -> datetime | None:
    """Ora ratată, dacă ultima rulare e mai veche decât ultima programare. Programările de dinaintea ultimei modificări
    a lucrării nu se numără (altfel mutarea orei ar da o alertă falsă)."""
    if not job.get("enabled") or not (last_run or job.get("changed")):
        return None
    due = last_due(job.get("days") or [], job.get("time") or "", now)
    if not due or (job.get("changed") and due < datetime.fromisoformat(job["changed"])):
        return None
    return due if not last_run or datetime.fromisoformat(last_run) < due else None


def _when(iso: str | None) -> str:
    return iso[:16].replace("T", " ") if iso else "niciodată"


def _backup_items() -> list[dict]:
    """Toate copiile de siguranță, în aceeași formă: cheie, nume, program, ultima rulare și eroarea ei."""
    out = []
    hist = read_json(BACKUP_HISTORY_FILE, [])
    from .backup import backups as mgr
    for j in mgr.jobs():
        h = next((x for x in hist if x.get("job") == j["id"]), {})
        failed = j.get("last_status") == "error"
        out.append({"key": j["id"], "name": f"„{j['name']}”", "job": j, "last": j.get("last_run"), "running": j["running"],
                    "error": (h.get("error") or "vezi istoricul în aplicația Backup") if failed else ""})
    from . import database
    b = database.cfg()["backup"]
    h = next(iter(read_json(database.HISTORY_FILE, [])), {})
    if h or b.get("enabled"):
        bad = [f"{r.get('db')}: {r.get('error')}" for r in h.get("results", []) if r.get("status") != "ok"]
        out.append({"key": "db", "name": "bazelor de date", "job": b, "last": h.get("time"), "running": database._backup_state["running"],
                    "error": "" if h.get("status", "ok") == "ok" else ("; ".join(bad) or "nicio bază de date salvată")})
    from . import safecopy
    c = safecopy.cfg()
    h = next(iter(safecopy.history()), {})
    if h or c["enabled"]:
        out.append({"key": "setari", "name": "setărilor", "job": c, "last": h.get("time"),
                    "error": h.get("error") or "eroare necunoscută" if h.get("status") == "error" else ""})
    from . import appbackup
    return out + [it for it in (x.alert_item() for x in appbackup.ALL.values()) if it]


def backups(st: dict, cond):
    now = datetime.now()
    keys = set()
    for it in _backup_items():
        k = f"backup:{it['key']}"
        keys |= {k, k + ":ratat"}
        cond(st, k, bool(it["error"]), "backup_fail", f"Backup-ul {it['name']} a eșuat",
             f"Ultima încercare: {_when(it['last'])}. Motiv: {it['error'][:400]}", "crit",
             resolved=f"Backup-ul {it['name']} a reușit din nou.")
        due = None if it.get("running") else missed(it["job"], it["last"], now)
        cond(st, k + ":ratat", _count(st, k + ":n", bool(due), it.get("patience", 1)), "backup_fail", f"Backup-ul {it['name']} nu a rulat",
             (f"Trebuia să ruleze la {due:%Y-%m-%d %H:%M}, dar ultima rulare: {_when(it['last'])}. "
              f"Serverul era poate oprit la ora aceea; îl poți porni manual din {it.get('where') or 'aplicația Backup'}.") if due else "",
             resolved=f"Backup-ul {it['name']} a rulat din nou.")
    for k in [k for k in st["active"] if k.startswith("backup:") and k not in keys]:
        st["active"].pop(k)     # lucrarea a fost ștearsă


def _count(st: dict, key: str, down: bool, need: int) -> bool:
    """True după `need` verificări la rând cu problema prezentă (o repornire scurtă nu dă alertă)."""
    st[key] = st.get(key, 0) + 1 if down else 0
    return st[key] >= need


def ai_hub(st: dict, cond):
    from . import hub
    if hub.busy():
        return
    o = hub.overview()
    if not o.get("found"):
        return
    cond(st, "hub", _count(st, "hub_down", not o.get("running"), 6), "hub_down", "eSurvey AI Hub nu răspunde",
         "Hub-ul nu răspunde de peste 5 minute, deși panoul încearcă să-l repornească. Motivul e de obicei la finalul "
         f"jurnalului {o.get('dir')}\\data\\hub.log.", "crit", resolved="eSurvey AI Hub răspunde din nou.")


def dosare_app(st: dict, cond):
    from .dosare import APP
    if APP.busy():
        return
    o = APP.overview()
    if not o.get("found"):
        return
    cond(st, "dosare", _count(st, "dosare_down", not o.get("running"), 6), "dosare_down", "eSurvey Dosare nu răspunde",
         "Tracker-ul dosarelor nu răspunde de peste 5 minute, deși panoul încearcă să-l repornească. Motivul e de obicei la "
         f"finalul jurnalului {o.get('dir')}\\data\\dosare.log.", "crit", resolved="eSurvey Dosare răspunde din nou.")


def ollama(st: dict, cond):
    from . import ai, storage
    if not IS_WINDOWS or not ai._exe().exists() or ai._install.get("running") or storage.busy():
        return
    up = ai.running()
    cond(st, "ollama", _count(st, "ollama_down", not up, 6), "ollama", "Ollama nu rulează",
         "Modelele AI nu sunt disponibile (nici în eSurvey AI Hub). Pornește-l din eSurvey AI Hub → Ollama.",
         "crit", resolved="Ollama rulează din nou.")
    cpu = up and ai.driver_ok() and ai.compute_info().get("compute_gpu") is False
    cond(st, "ollama_cpu", _count(st, "ollama_on_cpu", bool(cpu), 10), "ollama", "Ollama rulează pe procesor, nu pe placa video",
         "Răspunsurile AI vor fi de zeci de ori mai lente. Cauza și butoanele de reparare sunt în eSurvey AI Hub → Ollama.",
         resolved="Ollama folosește din nou placa video.")


def _pem_days(path: Path) -> int | None:
    from cryptography import x509
    try:
        c = x509.load_pem_x509_certificate(path.read_bytes())
    except (OSError, ValueError):
        return None
    return int((c.not_valid_after_utc.timestamp() - time.time()) // 86400)


def _cert_list() -> list[tuple]:
    """(cheie, ce certificat, zile rămase, ce e de făcut)"""
    from . import arkpublic, hub, publicaccess, website
    out = []
    le = ("Reînnoirea automată nu reușește: verifică în router că portul 80 e redirecționat spre server și că domeniul "
          "trimite spre IP-ul public actual.")
    pub = CONFIG.get("public", {})
    if pub.get("active"):
        c = publicaccess.cert_for(pub["domain"], int(pub["port"]))
        if c.get("ok"):
            days = (datetime.fromisoformat(c["expires"]) - datetime.now()).days
            out.append(("panou", f"panoului ({pub['domain']})", days, le))
    elif CONFIG.get("tls"):
        out.append(("panou", "panoului", _pem_days(resolve_path(CONFIG["cert_file"])),
                    "Generează unul nou din Setări → Acces și securitate."))
    if CONFIG.get("site", {}).get("enabled"):
        c = website.cert_info()
        if c.get("ok"):
            out.append(("site", f"site-ului ({website.cfg()['domain']})", c["days"], le))
    if arkpublic.url():
        c = publicaccess.cert_for(arkpublic.cfg()["domain"], 443)
        if c.get("ok"):
            out.append(("ark", f"ARK Manager ({arkpublic.cfg()['domain']})", (datetime.fromisoformat(c["expires"]) - datetime.now()).days, le))
    d = hub.find_dir()
    if d:
        out.append(("hub", "eSurvey AI Hub", _pem_days(Path(d) / "data" / "cert.pem"),
                    "Hub-ul îl reînnoiește singur la pornire: repornește sarcina „eSurveyAIHub” din Sarcini programate."))
    from .dosare import APP
    dd = APP.find_dir()
    if dd:
        out.append(("dosare", "eSurvey Dosare", _pem_days(Path(dd) / "data" / "cert.pem"),
                    "Aplicația îl reînnoiește singură la pornire: repornește sarcina „eSurveyDosare” din Sarcini programate."))
    return [x for x in out if x[2] is not None]


def certificates(st: dict, cond):
    if time.time() - st.get("cert_check", 0) < 3600:
        return
    st["cert_check"] = time.time()
    for key, what, days, todo in _cert_list():
        when = f"expiră în {days} zile" if days > 0 else "a expirat" if days < 0 else "expiră azi"
        cond(st, f"cert:{key}", days < CERT_DAYS, "cert_expiry", f"Certificatul {what} {when}", todo,
             "crit" if days < 4 else "warn", resolved=f"Certificatul {what} a fost reînnoit; mai e valabil {days} zile.")


def public_ip(st: dict, notify):
    """IP-ul public se schimbă la unii furnizori după o pană; domeniile trebuie atunci actualizate în DNS."""
    from . import website
    if website.cfg().get("public_ip"):       # trecut manual în setări: nu îl măsurăm
        return
    try:
        ip = str(ipaddress.ip_address(website.public_ip()))
    except ValueError:
        return                               # fără internet sau răspuns neașteptat
    old, st["public_ip"] = st.get("public_ip"), ip
    if old and old != ip:
        pub, site = CONFIG.get("public", {}), CONFIG.get("site", {})
        names = ([pub["domain"]] if pub.get("active") else []) + ([website.cfg()["domain"]] if site.get("enabled") else [])
        todo = f" Actualizează înregistrările A în DNS pentru: {', '.join(names)}." if names else ""
        notify("ip_changed", f"IP-ul public s-a schimbat: {ip}", f"Adresa veche era {old}.{todo}", "crit" if names else "warn",
               [["IP nou", ip], ["IP vechi", old]])


def check(st: dict):
    from .alerts import _cond, notify
    for fn, how in ((backups, _cond), (ai_hub, _cond), (dosare_app, _cond), (ollama, _cond), (certificates, _cond), (public_ip, notify)):
        try:
            fn(st, how)
        except Exception as e:  # noqa: BLE001
            log.warning("verificarea %s pentru alerte a eșuat: %r", fn.__name__, e)
