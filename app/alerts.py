"""Alerte pe Discord și pe email.

Panoul verifică la fiecare minut starea serverului (spațiu pe disc, procesor, memorie, site, ARK, iDRAC etc.) și
trimite un mesaj când apare o problemă și încă unul când se rezolvă. Pentru o problemă care durează, reamintește la
12 ore. Unele evenimente se trimit pe loc, din alte module (conectare de pe un IP nou, atacator blocat).

Webhook-ul Discord și parola de email sunt secrete: stau doar în data/config.json și nu se trimit înapoi în browser.
"""
import json
import queue
import re
import smtplib
import socket
import threading
import time
import urllib.request
from datetime import datetime
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

import psutil

from .config import CONFIG, DATA_DIR, IS_WINDOWS, read_json, save_config, update_json, write_json

HISTORY_FILE = DATA_DIR / "alerts_history.json"
STATE_FILE = DATA_DIR / "alerts_state.json"
REMIND_HOURS = 12
MAX_PER_HOUR = 30

# id: (titlu, implicit activ, descriere)
EVENTS = {
    "login_new_ip": ("Conectare de pe un IP nou", True, "Cineva s-a conectat la panou de pe o adresă de pe care nu s-a mai conectat niciodată."),
    "login": ("Orice conectare la panou", False, "Fiecare autentificare reușită în panou."),
    "attack_block": ("Atacator blocat automat", True, "Un IP a fost blocat în firewall după prea multe încercări greșite de autentificare."),
    "disk_full": ("Spațiu pe disc", True, "Un volum a trecut de pragul de ocupare."),
    "cpu_high": ("Procesor suprasolicitat", True, "Procesorul a stat peste 95% timp de 10 minute."),
    "ram_high": ("Memorie aproape plină", True, "Memoria a stat peste 95% timp de 10 minute."),
    "server_boot": ("Serverul a pornit", True, "Serverul a repornit (ex: după o pană de curent sau o actualizare)."),
    "panel_crash": ("Panoul a repornit după o eroare", True, "Panoul s-a oprit neașteptat și a fost repornit automat."),
    "site_down": ("Serverul web oprit", True, "Serverul web (site-ul și adresa publică a panoului) nu rulează."),
    "ark_down": ("ARK Manager oprit", True, "Managerul serverelor ARK nu rulează (restarturile și backup-urile automate nu funcționează)."),
    "win_updates": ("Actualizări Windows disponibile", False, "Cel mult un mesaj pe zi cu actualizările în așteptare."),
    "panel_update": ("Versiune nouă a panoului", True, "A apărut o versiune nouă a Server Manager pe GitHub."),
    "idrac_health": ("Hardware: stare iDRAC", True, "iDRAC raportează o problemă (stare Warning sau Critical) la server."),
    "idrac_temp": ("Hardware: temperatură", True, "Un senzor de temperatură a trecut de pragul de avertizare."),
    "idrac_fan_psu": ("Hardware: ventilatoare și surse", True, "Un ventilator sau o sursă de alimentare are o problemă (ex: sursă deconectată)."),
    "idrac_drive": ("Hardware: discuri fizice", True, "Un disc din RAID e defect, prezice o defecțiune sau și-a consumat durata de viață."),
    "idrac_sel": ("Hardware: jurnal de erori", True, "Intrare nouă de tip critic/avertizare în jurnalul hardware iDRAC."),
    "new_port": ("Port nou deschis", True, "Un program a început să asculte pe un port nou, pe toate interfețele (ex: un serviciu instalat sau un program nedorit)."),
    "rdp_login": ("Conectare Remote Desktop din internet", True, "Cineva s-a conectat prin Remote Desktop de pe o adresă din afara rețelei locale."),
    "power": ("Repornire / oprire din panou", True, "Cineva a repornit sau a oprit serverul din panou (sau a programat asta)."),
    "gpu_temp": ("Placa video: temperatură", True, "Placa video (ex. Tesla T4) a stat peste prag 2 minute sau își reduce viteza din cauza căldurii."),
    "fan_control": ("Ventilatoare: control automat", True, "Panoul nu mai poate regla ventilatoarele din iDRAC după temperatura plăcii video."),
    "gpu_lost": ("Placa video nu mai răspunde", True, "nvidia-smi nu mai poate citi placa (driver căzut sau placa a dispărut de pe magistrală)."),
    "backup_fail": ("Backup eșuat sau ratat", True, "O copie de siguranță (dosare, baze de date sau setările panoului) a eșuat ori nu a rulat la ora ei."),
    "hub_down": ("eSurvey AI Hub oprit", True, "Hub-ul nu răspunde de peste 5 minute, deși panoul încearcă să-l repornească."),
    "dosare_down": ("eSurvey Dosare oprit", True, "Tracker-ul dosarelor nu răspunde de peste 5 minute, deși panoul încearcă să-l repornească."),
    "ollama": ("Ollama oprit sau pe procesor", True, "Modelele AI nu rulează ori rulează pe procesor în loc de placa video."),
    "cert_expiry": ("Certificat aproape expirat", True, "Certificatul HTTPS al panoului, al site-ului, al Hub-ului sau al eSurvey Dosare expiră în mai puțin de 14 zile."),
    "ip_changed": ("IP-ul public s-a schimbat", True, "Furnizorul de internet ți-a dat altă adresă; domeniile trebuie actualizate în DNS."),
    "idrac_down": ("iDRAC nu răspunde", False, "Panoul nu se mai poate conecta la iDRAC de peste 10 minute."),
}
# gravitatea: culoarea de pe Discord, semnul (Discord, subiectul emailului, istoricul din panou) și înțelesul ei
SEV = {
    "crit": (0xEF4444, "🔴", "Critic: trebuie făcut ceva acum"),
    "warn": (0xF97316, "🟠", "Avertizare: poate deveni o problemă"),
    "notice": (0xFACC15, "🟡", "De știut: s-a rezolvat singur"),
    "info": (0x3B82F6, "🔵", "Informativ"),
    "ok": (0x22C55E, "🟢", "Rezolvat: a revenit la normal"),
    "routine": (0x6B7280, "⚪", "Obișnuit"),
}

_q: "queue.Queue" = queue.Queue()
_lock = threading.Lock()
_sent_times: list[float] = []
_suppressed = 0
_started = False


class AlertError(Exception):
    pass


# ----------------------------------------------------------------- configurare
def cfg() -> dict:
    c = {"discord": {"enabled": False, "webhook": ""},
         "email": {"enabled": False, "host": "", "port": 587, "security": "starttls", "user": "", "password": "", "from": "", "to": ""},
         "events": {}, "disk_threshold": 90, "gpu_threshold": 85}
    saved = CONFIG.get("alerts", {})
    for k in ("discord", "email"):
        c[k].update(saved.get(k, {}))
    c["events"] = {k: saved.get("events", {}).get(k, v[1]) for k, v in EVENTS.items()}
    c["disk_threshold"] = int(saved.get("disk_threshold", 90))
    c["gpu_threshold"] = int(saved.get("gpu_threshold", 85))
    return c


def _mask_webhook(u: str) -> str:
    m = re.match(r"(https://(?:\w+\.)?discord(?:app)?\.com/api/webhooks/\d+)/", u or "")
    return (m.group(1) + "/••••••") if m else ""


def public_cfg() -> dict:
    c = cfg()
    e = dict(c["email"])
    e["has_password"] = bool(e.pop("password"))
    return {"discord": {"enabled": c["discord"]["enabled"], "webhook_masked": _mask_webhook(c["discord"]["webhook"]),
                        "configured": bool(c["discord"]["webhook"])},
            "email": e, "events": c["events"], "disk_threshold": c["disk_threshold"], "gpu_threshold": c["gpu_threshold"],
            "catalog": [{"id": k, "title": v[0], "desc": v[2]} for k, v in EVENTS.items()]}


def needs_code(d: dict) -> bool:
    """Schimbarea destinațiilor (webhook, email) cere codul 2FA; bifarea evenimentelor nu."""
    c = cfg()
    dd, de = d.get("discord") or {}, d.get("email") or {}
    if dd.get("webhook") or de.get("password"):
        return True
    if dd and bool(dd.get("enabled")) != c["discord"]["enabled"]:
        return True
    for k in ("enabled", "host", "port", "security", "user", "from", "to"):
        if k in de and str(de[k]) != str(c["email"][k]):
            return True
    return False


def save(d: dict, user: str) -> dict:
    c = cfg()
    saved = CONFIG.setdefault("alerts", {})
    dd = d.get("discord")
    if dd is not None:
        wh = str(dd.get("webhook") or "").strip()
        if wh:
            if not re.fullmatch(r"https://(?:(?:canary|ptb)\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+", wh):
                raise AlertError("Adresa webhook Discord nu e validă (trebuie să înceapă cu https://discord.com/api/webhooks/…).")
            c["discord"]["webhook"] = wh
        c["discord"]["enabled"] = bool(dd.get("enabled")) and bool(c["discord"]["webhook"])
        if dd.get("remove"):
            c["discord"] = {"enabled": False, "webhook": ""}
        saved["discord"] = c["discord"]
    de = d.get("email")
    if de is not None:
        e = c["email"]
        where = (e["host"], e["port"], e["security"])
        for k in ("host", "user", "from", "to"):
            if k in de:
                e[k] = str(de[k]).strip()[:200]
        if "port" in de:
            try:
                e["port"] = int(de["port"])
            except (TypeError, ValueError):
                raise AlertError("Port SMTP invalid.")
        if de.get("security") in ("starttls", "ssl", "none"):
            e["security"] = de["security"]
        if de.get("password"):
            e["password"] = str(de["password"])[:200]
        elif e["password"] and (e["host"], e["port"], e["security"]) != where:
            # parola salvată e pentru serverul vechi: nu ajunge singură la altul și nici pe o conexiune necriptată
            e["password"] = ""
            if de.get("enabled"):
                raise AlertError("Ai schimbat serverul de email: scrie din nou parola. Cea salvată nu se trimite la alt server.")
        e["enabled"] = bool(de.get("enabled"))
        if e["enabled"]:
            if not e["host"] or not e["to"]:
                raise AlertError("Completează serverul SMTP și adresa destinatarului.")
            for a in [x.strip() for x in e["to"].split(",") if x.strip()] + ([e["from"]] if e["from"] else []):
                if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", a):
                    raise AlertError(f"Adresă de email invalidă: {a}")
        saved["email"] = e
    if "events" in d:
        saved["events"] = {k: bool(d["events"].get(k, c["events"][k])) for k in EVENTS}
    if "gpu_threshold" in d:
        saved["gpu_threshold"] = max(60, min(95, int(d["gpu_threshold"])))
    if "disk_threshold" in d:
        saved["disk_threshold"] = max(50, min(99, int(d["disk_threshold"])))
    save_config(CONFIG)
    from .auth import audit
    audit(user, "alerte", "setări notificări modificate")
    return public_cfg()


# ----------------------------------------------------------------- trimitere
def _host() -> str:
    return socket.gethostname()


def _discord(c: dict, title: str, text: str, sev: str, fields: list | None = None):
    color, sign, _ = SEV.get(sev, SEV["info"])
    emb = {"title": f"{sign} {title}"[:250], "description": text[:3900], "color": color,
           "timestamp": datetime.utcnow().isoformat() + "Z", "footer": {"text": f"Server Manager · {_host()}"}}
    if fields:
        emb["fields"] = [{"name": str(n)[:250], "value": str(v)[:1000] or "—", "inline": True} for n, v in fields[:20]]
    body = json.dumps({"username": "Server Manager", "embeds": [emb], "allowed_mentions": {"parse": []}}).encode()
    req = urllib.request.Request(c["discord"]["webhook"], data=body, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "ServerManager (esurvey, 1.0)"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()
    except urllib.error.HTTPError as e:
        raise AlertError(f"Discord a răspuns cu eroarea {e.code}" + (" (webhook șters sau invalid)" if e.code in (401, 404) else ""))
    except OSError as e:
        raise AlertError(f"Nu pot trimite pe Discord: {e}")


def _email(c: dict, title: str, text: str, sev: str, fields: list | None = None):
    e = c["email"]
    msg = EmailMessage()
    msg["Subject"] = f"{SEV.get(sev, SEV['info'])[1]} [{_host()}] {title}"
    msg["From"] = e["from"] or e["user"]
    msg["To"] = e["to"]
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid()
    lines = [text, ""] + [f"{n}: {v}" for n, v in (fields or [])] + ["", f"— Server Manager pe {_host()}, {datetime.now():%Y-%m-%d %H:%M}"]
    msg.set_content("\n".join(lines))
    from .netssl import client_context
    ctx = client_context()
    try:
        if e["security"] == "ssl":
            s = smtplib.SMTP_SSL(e["host"], e["port"], timeout=30, context=ctx)
        else:
            s = smtplib.SMTP(e["host"], e["port"], timeout=30)
            if e["security"] == "starttls":
                s.starttls(context=ctx)
        with s:
            if e["user"]:
                s.login(e["user"], e["password"])
            s.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise AlertError("Serverul de email a refuzat utilizatorul sau parola (la Gmail e nevoie de o „parolă de aplicație”).")
    except (smtplib.SMTPException, OSError) as ex:
        raise AlertError(f"Nu pot trimite emailul: {ex}")


def _deliver(item: dict, channels=None) -> dict:
    c = cfg()
    res = {}
    if (channels is None or "discord" in channels) and c["discord"]["enabled"] and c["discord"]["webhook"]:
        try:
            _discord(c, item["title"], item["text"], item["sev"], item.get("fields"))
            res["discord"] = "ok"
        except AlertError as e:
            res["discord"] = str(e)
    if (channels is None or "email" in channels) and c["email"]["enabled"]:
        try:
            _email(c, item["title"], item["text"], item["sev"], item.get("fields"))
            res["email"] = "ok"
        except AlertError as e:
            res["email"] = str(e)
    return res


def _worker():
    global _suppressed
    while True:
        item = _q.get()
        now = time.time()
        with _lock:
            _sent_times[:] = [t for t in _sent_times if now - t < 3600]
            over = len(_sent_times) >= MAX_PER_HOUR
            if not over:
                _sent_times.append(now)
        if over:   # protecție anti-spam: nu trimitem mai mult de 30 de mesaje pe oră
            _suppressed += 1
            _log(item, {"suprimat": "limita de 30 mesaje/oră"})
            continue
        if _suppressed:
            item = dict(item, text=item["text"] + f"\n\n({_suppressed} alerte nu au fost trimise în ultima oră din cauza limitei.)")
            _suppressed = 0
        res = _deliver(item)
        if any(v != "ok" for v in res.values()):
            time.sleep(30)
            retry = [k for k, v in res.items() if v != "ok"]
            res.update(_deliver(item, retry))
        _log(item, res)


def _log(item: dict, res: dict):
    h = read_json(HISTORY_FILE, [])
    h.insert(0, {"time": datetime.now().isoformat(timespec="seconds"), "event": item["event"], "title": item["title"],
                 "text": item["text"][:500], "sev": item["sev"], "result": res})
    write_json(HISTORY_FILE, h[:300])


def notify(event: str, title: str, text: str, sev: str = "warn", fields: list | None = None):
    """Trimite o alertă (în fundal), dacă evenimentul e activ și există cel puțin un canal."""
    c = cfg()
    if not c["events"].get(event):
        return
    if not ((c["discord"]["enabled"] and c["discord"]["webhook"]) or c["email"]["enabled"]):
        return
    _q.put({"event": event, "title": title, "text": text, "sev": sev, "fields": fields or []})


def test(channel: str) -> dict:
    item = {"event": "test", "title": "Test Server Manager", "sev": "ok",
            "text": "Dacă primești acest mesaj, notificările funcționează.", "fields": [["Server", _host()]]}
    res = _deliver(item, [channel])
    if not res:
        raise AlertError("Canalul nu e activat sau nu e configurat.")
    _log(item, res)
    if res.get(channel) != "ok":
        raise AlertError(res[channel])
    return res


def history() -> list:
    out = []
    for h in read_json(HISTORY_FILE, [])[:100]:
        _, sign, label = SEV.get(h.get("sev"), SEV["info"])
        out.append({**h, "sign": sign, "label": label})
    return out


# ----------------------------------------------------------------- verificări periodice
def _cond(st: dict, key: str, active: bool, event: str, title: str, text: str, sev="warn", fields=None,
          resolved: str | None = None):
    """Trimite la apariția unei probleme, reamintește la 12 h și anunță rezolvarea."""
    now = time.time()
    cur = st["active"].get(key)
    if active:
        if not cur:
            st["active"][key] = {"since": now, "last": now}
            notify(event, title, text, sev, fields)
        elif now - cur["last"] > REMIND_HOURS * 3600:
            cur["last"] = now
            notify(event, title + " (încă activ)", text, sev, fields)
    elif cur:
        st["active"].pop(key, None)
        if resolved:
            notify(event, "Rezolvat: " + title, resolved, "ok")


def _check(st: dict):
    from . import monitor as _m
    c = cfg()
    snap = _m.monitor.snapshot()
    hist = _m.monitor.get_history()
    # disc
    thr = c["disk_threshold"]
    for d in snap["disks"]:
        if d["total"] < 1e9:
            continue
        _cond(st, "disk:" + d["mount"], d["percent"] >= thr, "disk_full", f"Volumul {d['mount']} e ocupat {d['percent']:.0f}%",
              f"Pe {d['mount']} mai sunt liberi {(d['total'] - d['used']) / 1024 ** 3:.1f} GB din {d['total'] / 1024 ** 3:.0f} GB.",
              "crit" if d["percent"] >= 97 else "warn", resolved=f"Volumul {d['mount']} a coborât sub {thr}%.")
    # procesor / memorie, susținut 10 minute (istoricul are un punct la câteva secunde)
    step = CONFIG.get("sample_seconds", 2) or 2
    n = max(1, int(600 / step))
    cpu, ram = list(hist.get("cpu", []))[-n:], list(hist.get("ram", []))[-n:]
    full = len(cpu) >= n * 0.9
    _cond(st, "cpu", full and min(cpu) > 95, "cpu_high", "Procesorul e la peste 95% de 10 minute",
          f"Utilizare medie {sum(cpu) / max(1, len(cpu)):.0f}%. Vezi aplicația Procese pentru ce îl încarcă.", resolved="Procesorul a revenit la normal.")
    _cond(st, "ram", full and min(ram) > 95, "ram_high", "Memoria e plină de 10 minute",
          f"Folosită {snap['ram_used'] / 1024 ** 3:.1f} GB din {snap['ram_total'] / 1024 ** 3:.0f} GB.", resolved="Memoria a revenit la normal.")
    # server web
    try:
        from . import website
        wanted = CONFIG.get("site", {}).get("enabled") or CONFIG.get("public", {}).get("active")
        if wanted and IS_WINDOWS and website.caddy_exe().exists():
            down = not website.is_running()
            st["web_down"] = st.get("web_down", 0) + 1 if down else 0
            _cond(st, "web", st["web_down"] >= 3, "site_down", "Serverul web nu rulează",
                  "Site-ul și adresa publică a panoului nu sunt accesibile. " + ("Panoul încearcă singur să-l repornească." if CONFIG.get("public", {}).get("active")
                                                                                else "Pornește-l din aplicația Site web."), "crit",
                  resolved="Serverul web rulează din nou.")
    except Exception:
        pass
    # ARK Manager
    try:
        from . import ark
        o = ark.overview({p["pid"]: p for p in _m.monitor.get_processes()})
        if o.get("found"):
            down = not o.get("manager")
            st["ark_down"] = st.get("ark_down", 0) + 1 if down else 0
            _cond(st, "ark", st["ark_down"] >= 3, "ark_down", "ARK Manager nu rulează",
                  "Restarturile programate, backup-urile automate și repornirea după crash ale serverelor ARK nu funcționează.",
                  resolved="ARK Manager rulează din nou.")
    except Exception:
        pass
    _check_ports(st)
    _check_rdp(st)
    _check_idrac(st)
    _check_gpu(st)
    _check_fans(st)
    from . import alerts_services
    alerts_services.check(st)


def _check_gpu(st: dict):
    from . import gpu
    s = gpu.status()
    if s["available"] is None:
        return
    st.setdefault("gpu_seen", False)
    if s["gpus"]:
        st["gpu_seen"] = True
    stale = st["gpu_seen"] and (not s["gpus"] or time.time() - (s["time"] or 0) > 120)
    _cond(st, "gpu_lost", bool(stale), "gpu_lost", "Placa video nu mai răspunde", s.get("error") or "nvidia-smi nu mai citește placa.",
          "crit", resolved="Placa video răspunde din nou.")
    thr = cfg()["gpu_threshold"]
    from . import fans
    f = fans.status()
    advice = (f"Ventilatoarele sunt reglate automat, acum pe {f['level']}." if f["enabled"] and f["level"] else
              "Mărește turația ventilatoarelor din iDRAC (Hardware → Fans → Setup → Fan Speed Offset).")
    for g in s["gpus"]:
        i = int(g.get("index") or 0)
        t = g.get("temperature.gpu")
        hot_key = f"gpu_hot_since:{i}"
        if t is not None and t >= thr:
            st[hot_key] = st.get(hot_key) or time.time()
        else:
            st[hot_key] = 0
        hot = bool(st[hot_key]) and time.time() - st[hot_key] >= 120
        thermal = any(r["key"] in ("sw_thermal", "hw_thermal", "hw_slowdown") for r in g.get("reasons", []))
        _cond(st, f"gpu_temp:{i}", hot or thermal, "gpu_temp",
              f"Placa video {g.get('name') or i}: {t:.0f} °C" + (" (își reduce viteza)" if thermal else ""),
              f"Prag {thr} °C. Încărcare {g.get('utilization.gpu') or 0:.0f}%, consum {g.get('power.draw') or 0:.0f} W. {advice}", "crit" if (t or 0) >= thr + 5 or thermal else "warn",
              resolved=f"Placa video a revenit la {t:.0f} °C." if t is not None else "Placa video s-a răcit.")


def _check_fans(st: dict):
    from . import fans
    s = fans.status()
    if not s["enabled"] and not s["restoring"]:
        st["active"].pop("fan_control", None)
        return
    bad = bool(s["error"]) and time.time() - s["error_since"] >= 120
    _cond(st, "fan_control", bad, "fan_control", "Ventilatoarele nu mai pot fi reglate automat",
          f"{s['error']} Ultima treaptă cunoscută: {s['level'] or 'necunoscută'}. Până se rezolvă, pune de mână Medium din iDRAC "
          "(Hardware → Fans → Setup → Fan Speed Offset).", "crit", resolved="Panoul reglează din nou ventilatoarele.")


def _check_ports(st: dict):
    """Porturi TCP noi pe care se ascultă pe toate interfețele (cele dinamice, 49152+, se ignoră)."""
    cur = {}
    for c in psutil.net_connections(kind="tcp"):
        if c.status != psutil.CONN_LISTEN or not c.laddr:
            continue
        ip, port = c.laddr.ip, c.laddr.port
        if port >= 49152 or ip.startswith("127.") or ip == "::1":
            continue
        try:
            name = psutil.Process(c.pid).name() if c.pid else "System"
        except Exception:
            name = "?"
        cur[str(port)] = name
    known = st.get("ports_known")
    if known is None:
        st["ports_known"] = cur   # prima rulare: doar învățăm porturile existente
        return
    for port, name in cur.items():
        if port not in known:
            known[port] = name
            notify("new_port", f"Port nou deschis: {port} ({name})",
                   f"Programul {name} ascultă acum pe portul {port}, pe toate interfețele. Dacă nu știi de unde vine, verifică-l în Procese "
                   f"și în Firewall → Deschis spre internet.", "warn", [["Port", port], ["Program", name]])


_RDP_SCRIPT = r"""
$since = (Get-Date).AddMinutes(-[int]$env:SM_MIN)
$ev = Get-WinEvent -FilterHashtable @{ LogName = 'Security'; Id = 4624; StartTime = $since } -ErrorAction SilentlyContinue
@($ev | ForEach-Object {
  $x = [xml]$_.ToXml(); $d = @{}; foreach ($n in $x.Event.EventData.Data) { $d[$n.Name] = $n.'#text' }
  if ($d.LogonType -eq '10') { [pscustomobject]@{ id = $_.RecordId; time = $_.TimeCreated.ToString('s'); user = $d.TargetUserName; ip = $d.IpAddress } }
}) | ConvertTo-Json -Compress
"""


def _check_rdp(st: dict):
    if not IS_WINDOWS or not cfg()["events"].get("rdp_login"):
        return
    import ipaddress
    from .winops import _as_list, ps
    try:
        items = _as_list(ps(_RDP_SCRIPT, {"MIN": 5}, timeout=60))
    except Exception:
        return
    seen = set(st.get("rdp_seen", []))
    for e in items:
        if not e or e.get("id") in seen:
            continue
        seen.add(e.get("id"))
        ip = e.get("ip") or ""
        try:
            a = ipaddress.ip_address(ip)
            if a.is_private or a.is_loopback or a.is_link_local:
                continue
        except ValueError:
            continue
        cc = ""
        try:
            from . import geoip
            cc = geoip.country(ip) or ""
        except Exception:
            pass
        notify("rdp_login", f"Conectare Remote Desktop din internet: {e.get('user')}",
               f"Utilizatorul {e.get('user')} s-a conectat prin Remote Desktop de pe {ip}{' (' + cc + ')' if cc else ''}. "
               "Dacă nu ai fost tu, deconectează sesiunea, schimbă parola și restrânge RDP din Firewall.",
               "warn", [["Utilizator", e.get("user")], ["IP", ip], ["Țară", cc or "—"], ["Ora", e.get("time")]])
    st["rdp_seen"] = list(seen)[-500:]


def _check_idrac(st: dict):
    from . import idrac
    if not idrac.cfg()["enabled"]:
        return
    s = idrac.status()
    err, sm = s["error"], s["summary"]
    if err:
        st["idrac_err"] = st.get("idrac_err") or time.time()
    else:
        st["idrac_err"] = 0
    _cond(st, "idrac_down", bool(st["idrac_err"]) and time.time() - st["idrac_err"] > 600, "idrac_down",
          "iDRAC nu răspunde", err or "", resolved="Conexiunea cu iDRAC funcționează din nou.")
    if not sm or err:
        return
    bad = lambda h: h in ("Warning", "Critical")
    sev = lambda h: "crit" if h == "Critical" else "warn"
    _cond(st, "idrac_health", bad(sm.get("health")), "idrac_health", f"iDRAC raportează starea {sm.get('health')}",
          "Componente: " + ", ".join(f"{k}: {v}" for k, v in sm.get("subsystems", {}).items() if v),
          sev(sm.get("health")), resolved="Starea hardware e din nou OK.")
    for t in sm.get("temps", []):
        hot = (t.get("warn") and t["value"] >= t["warn"]) or bad(t.get("health"))
        _cond(st, "temp:" + str(t["name"]), bool(hot), "idrac_temp", f"Temperatură ridicată: {t['name']} {t['value']} °C",
              f"Prag de avertizare {t.get('warn')} °C, critic {t.get('crit')} °C.", "crit" if t.get("crit") and t["value"] >= t["crit"] else "warn",
              resolved=f"{t['name']} a revenit la {t['value']} °C.")
    for f in sm.get("fans", []):
        _cond(st, "fan:" + str(f["name"]), bad(f.get("health")), "idrac_fan_psu", f"Problemă la ventilatorul {f['name']}",
              f"Stare {f.get('health')}, {f.get('rpm') or '?'} RPM.", sev(f.get("health")), resolved=f"Ventilatorul {f['name']} e din nou OK.")
    for p in sm.get("psus", []):
        _cond(st, "psu:" + str(p["name"]), bad(p.get("health")), "idrac_fan_psu", f"Problemă la sursa de alimentare {p['name']}",
              f"Stare {p.get('health')}. Verifică dacă e conectată la curent. Tensiune intrare: {p.get('input_v') or '—'} V.",
              sev(p.get("health")), resolved=f"Sursa {p['name']} e din nou OK.")
    # discuri fizice și jurnal: mai rar (interogări lente)
    now = time.time()
    if now - st.get("idrac_slow", 0) > 900:
        st["idrac_slow"] = now
        try:
            stg = idrac.storage(force=True)
            for ctl in stg["controllers"]:
                for d in ctl["drives"]:
                    worn = d.get("life_left") is not None and d["life_left"] <= 10
                    problem = bad(d.get("health")) or d.get("failure_predicted") or worn
                    why = "defect" if d.get("health") == "Critical" else "defecțiune prezisă" if d.get("failure_predicted") else \
                        f"durată de viață rămasă {d.get('life_left')}%" if worn else str(d.get("health"))
                    _cond(st, "drive:" + str(d.get("serial") or d["name"]), bool(problem), "idrac_drive", f"Disc cu probleme: {d['name']}",
                          f"{d.get('model') or ''} ({d.get('serial') or ''}): {why}. Înlocuiește-l cât mai curând.",
                          "crit" if d.get("health") == "Critical" else "warn", resolved=f"Discul {d['name']} e din nou OK.")
                for v in ctl["volumes"]:
                    _cond(st, "vol:" + str(v["name"]), bad(v.get("health")), "idrac_drive", f"Volumul RAID {v['name']} e degradat",
                          f"Tip {v.get('raid') or '—'}, stare {v.get('health')}. Un disc din matrice are probleme.", sev(v.get("health")),
                          resolved=f"Volumul RAID {v['name']} e din nou OK.")
        except Exception:
            pass
        try:
            entries = idrac.sel(force=True)
            last = st.get("sel_last")
            new = [e for e in entries if e.get("severity") in ("Critical", "Warning") and (last is None or (e.get("time") or "") > last)]
            if entries:
                st["sel_last"] = max(e.get("time") or "" for e in entries)
            if last is not None:
                for e in new[:5]:
                    notify("idrac_sel", f"Jurnal hardware: {e.get('severity')}", e.get("message") or "", sev(e.get("severity")),
                           [["Ora", e.get("time")], ["Cod", e.get("code")]])
        except Exception:
            pass


def _startup_events(st: dict):
    up = time.time() - psutil.boot_time()
    if up < 900 and st.get("boot") != int(psutil.boot_time()):
        notify("server_boot", "Serverul a pornit", f"Serverul {_host()} a pornit acum {int(up / 60)} minute.", "info")
    st["boot"] = int(psutil.boot_time())
    crash = DATA_DIR / "crash.log"
    size = crash.stat().st_size if crash.exists() else 0
    if size > st.get("crash_size", size):
        tail = crash.read_text(encoding="utf-8", errors="replace")[-800:]
        notify("panel_crash", "Panoul a repornit după o eroare", "Ultimele linii din jurnal:\n```" + tail[-700:] + "```", "warn")
    st["crash_size"] = size


def daily(st: dict):
    """O dată pe zi: actualizări Windows și versiune nouă a panoului."""
    now = time.time()
    if now - st.get("daily", 0) < 86400:
        return
    st["daily"] = now
    try:
        from . import updater
        u = updater.status()
        if u.get("update") and st.get("panel_ver") != u.get("available"):
            st["panel_ver"] = u.get("available")
            notify("panel_update", f"Versiune nouă: {u.get('available')}", f"Versiunea instalată: {u.get('current')}. Instalează din Setări → Actualizări.", "info")
    except Exception:
        pass
    if IS_WINDOWS:
        try:
            from . import winupdate
            n = winupdate.count_available()
            if n:
                notify("win_updates", f"{n} actualizări Windows disponibile", "Le poți instala din aplicația Windows Update.", "info")
        except Exception:
            pass


def _save_state(st: dict):
    """Starea verificărilor, fără „seen_ips”: pe acelea le scrie on_login, din alt fir. (Înainte, bucla le rescria cu
    lista veche din memorie, iar alerta „IP nou” se pierdea sau se repeta.)"""
    update_json(STATE_FILE, {}, lambda disk: {**st, "seen_ips": disk.get("seen_ips", {})})


def start():
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_worker, daemon=True, name="alerts-send").start()

    def loop():
        st = read_json(STATE_FILE, {})
        st.setdefault("active", {})
        try:
            _startup_events(st)
        except Exception:
            pass
        time.sleep(90)   # lăsăm monitorul să adune date
        while True:
            try:
                _check(st)
                daily(st)
            except Exception:
                pass
            _save_state(st)
            time.sleep(60)
    threading.Thread(target=loop, daemon=True, name="alerts").start()


# ----------------------------------------------------------------- evenimente din alte module
def on_login(user: str, ip: str):
    known = read_json(STATE_FILE, {}).get("seen_ips", {}).get(user, [])
    if ip not in known:
        def add(st):
            st.setdefault("seen_ips", {})[user] = (known + [ip])[-200:]
        update_json(STATE_FILE, {}, add)
        if known:
            notify("login_new_ip", f"Conectare de pe un IP nou: {user}",
                   f"Utilizatorul {user} s-a conectat la panou de pe {ip}. Dacă nu ai fost tu, schimbă parola și închide sesiunile din Securitate.",
                   "warn", [["Utilizator", user], ["IP", ip]])
            return
    notify("login", f"Conectare la panou: {user}", f"De pe {ip}.", "routine" if ip in known else "info", [["Utilizator", user], ["IP", ip]])


def on_block(ip: str, reason: str):
    notify("attack_block", f"Atacator blocat: {ip}", f"Motiv: {reason}. IP-ul a fost blocat în firewall.", "notice", [["IP", ip]])
