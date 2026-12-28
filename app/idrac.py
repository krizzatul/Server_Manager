"""Citirea stării hardware din iDRAC (placa de administrare a serverelor Dell) prin Redfish.

Windows nu vede temperaturile, ventilatoarele, sursele de alimentare și discurile fizice din spatele controlerului RAID;
iDRAC le are pe toate. Conexiunea folosește HTTPS cu certificatul propriu al iDRAC (autosemnat), așa că la prima
conectare reușită îi păstrăm amprenta (SHA-256) și refuzăm orice alt certificat după aceea (protecție împotriva
interceptării). Parola se păstrează doar în data/config.json, niciodată în git și niciodată trimisă înapoi în browser.
"""
import base64
import hashlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time

from .config import CONFIG, save_config

_lock = threading.Lock()
_cache = {"summary": None, "summary_t": 0, "storage": None, "storage_t": 0, "sel": None, "sel_t": 0, "error": None}
SUMMARY_TTL = 55
SLOW_TTL = 300
_poller_started = False


class IdracError(Exception):
    pass


def cfg() -> dict:
    c = {"enabled": False, "host": "", "user": "", "password": "", "fingerprint": "", "system": "", "chassis": "", "manager": "",
         "ssh_key": ""}
    c.update(CONFIG.get("idrac", {}))
    return c


def public_cfg() -> dict:
    c = cfg()
    return {"enabled": c["enabled"], "host": c["host"], "user": c["user"], "has_password": bool(c["password"]),
            "fingerprint": c["fingerprint"]}


def _split(h: str):
    """„adresă” sau „adresă:port” (implicit 443)."""
    if h.count(":") == 1:
        a, p = h.split(":")
        if p.isdigit() and 0 < int(p) < 65536:
            return a, int(p)
    return h, 443


def _valid_host(h: str) -> bool:
    h = _split(h)[0]
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        import re
        return bool(re.fullmatch(r"[a-zA-Z0-9]([a-zA-Z0-9-]{0,62}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9-]{0,62}[a-zA-Z0-9])?)*", h))


# ----------------------------------------------------------------- HTTP
def _request(c: dict, path: str, timeout=20, pin=True):
    """GET pe Redfish. Întoarce (json, amprenta_certificatului)."""
    host, port = _split(c["host"])
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE     # certificat autosemnat; îl verificăm noi prin amprentă (mai jos)
    conn = http.client.HTTPSConnection(host, port, context=ctx, timeout=timeout)
    try:
        conn.connect()
        der = conn.sock.getpeercert(binary_form=True)
        fp = hashlib.sha256(der).hexdigest()
        if pin and c.get("fingerprint") and fp != c["fingerprint"]:
            raise IdracError("Certificatul iDRAC s-a schimbat față de cel salvat. Dacă ai actualizat iDRAC-ul sau "
                             "i-ai pus alt certificat, apasă „Acceptă certificatul nou” din setările iDRAC; altfel "
                             "cineva ar putea intercepta conexiunea.")
        hdr = {"Accept": "application/json", "OData-Version": "4.0", "User-Agent": "ServerManager"}
        if c.get("user"):    # parola pleacă doar dacă e cerută (rădăcina Redfish nu o cere)
            hdr["Authorization"] = "Basic " + base64.b64encode(f"{c['user']}:{c['password']}".encode()).decode()
        conn.request("GET", path, headers=hdr)
        r = conn.getresponse()
        body = r.read()
        if r.status == 401:
            raise IdracError("iDRAC a refuzat utilizatorul sau parola.")
        if r.status == 404:
            raise FileNotFoundError(path)
        if r.status >= 400:
            raise IdracError(f"iDRAC a răspuns cu eroarea {r.status} pentru {path}.")
        return json.loads(body.decode("utf-8", "replace") or "{}"), fp
    except (socket.timeout, TimeoutError):
        raise IdracError(f"iDRAC ({host}) nu răspunde. Verifică adresa și că portul 443 e accesibil de pe server.")
    except ConnectionRefusedError:
        raise IdracError(f"iDRAC ({host}) a refuzat conexiunea pe portul {port}.")
    except (socket.gaierror, OSError) as e:
        if isinstance(e, (IdracError, FileNotFoundError)):
            raise
        raise IdracError(f"Nu mă pot conecta la iDRAC ({host}): {e}")
    finally:
        conn.close()


def _get(path: str, c: dict | None = None):
    c = c or cfg()
    if not c["enabled"] or not c["host"]:
        raise IdracError("iDRAC nu este configurat.")
    return _request(c, path)[0]


def _members(coll: dict) -> list[str]:
    return [m.get("@odata.id") for m in coll.get("Members", []) if m.get("@odata.id")]


def _discover(c: dict):
    """Află căile sistemului, carcasei și managerului (la Dell: System.Embedded.1 etc.)."""
    if c.get("system") and c.get("chassis") and c.get("manager"):
        return c["system"], c["chassis"], c["manager"]
    sysp = _members(_get("/redfish/v1/Systems", c))
    chp = _members(_get("/redfish/v1/Chassis", c))
    mgp = _members(_get("/redfish/v1/Managers", c))
    pick = lambda lst, pref: next((x for x in lst if pref in x), lst[0] if lst else "")
    s, ch, m = pick(sysp, "System.Embedded"), pick(chp, "System.Embedded"), pick(mgp, "iDRAC.Embedded")
    idr = CONFIG.setdefault("idrac", {})
    idr.update(system=s, chassis=ch, manager=m)
    save_config(CONFIG)
    return s, ch, m


def _health(st: dict | None) -> str:
    st = st or {}
    if st.get("State") in ("Absent", "Disabled", "UnavailableOffline"):
        return st.get("State")
    return st.get("HealthRollup") or st.get("Health") or ""


# ----------------------------------------------------------------- setări
def save(d: dict, user: str) -> dict:
    host = str(d.get("host", "")).strip().removeprefix("https://").removeprefix("http://").split("/")[0]
    if host and not _valid_host(host):
        raise IdracError("Adresă iDRAC invalidă.")
    c = cfg()
    from . import fans
    if fans.cfg()["enabled"] and (host != c["host"] or not d.get("enabled", True)):
        raise IdracError("Controlul ventilatoarelor folosește această conexiune. Oprește-l întâi, în fila „Răcire”.")
    new = dict(c, enabled=bool(d.get("enabled", True)) and bool(host), host=host,
               user=str(d.get("user", c["user"])).strip()[:64])
    if d.get("password"):
        new["password"] = str(d["password"])[:128]
    elif c["password"] and host != c["host"]:
        # parola salvată e a iDRAC-ului vechi: nu ajunge la altă adresă, nici mai târziu, la reactivare
        new["password"] = ""
        if new["enabled"]:
            raise IdracError("Ai schimbat adresa iDRAC: scrie din nou parola. Cea salvată nu se trimite la altă adresă.")
    if host != c["host"]:
        new.update(fingerprint="", system="", chassis="", manager="", ssh_key="")
    if new["enabled"]:
        if not new["user"] or not new["password"]:
            raise IdracError("Completează utilizatorul și parola iDRAC.")
        # test înainte de salvare; la prima conectare fixăm certificatul
        # la prima conectare aflăm amprenta certificatului fără să trimitem parola, o comparăm cu cea dată de tine
        # (dacă ai copiat-o din iDRAC), apoi autentificarea se face doar către exact acel certificat
        expected = re.sub(r"[^0-9a-f]", "", str(d.get("expected_fingerprint", "")).lower())
        try:
            if not new["fingerprint"]:
                _d, fp = _request(dict(new, user="", password=""), "/redfish/v1/", pin=False)
                if expected and expected != fp:
                    raise IdracError("Amprenta certificatului NU corespunde cu cea introdusă. Nu am trimis parola. "
                                     "Verifică adresa sau rețeaua (posibilă interceptare).")
                new["fingerprint"] = fp
            _request(new, "/redfish/v1/Systems", pin=True)   # verifică autentificarea, cu certificatul fixat
        except FileNotFoundError:
            raise IdracError("La această adresă nu răspunde un iDRAC cu Redfish (iDRAC 8 cu firmware 2.40 sau mai nou).")
    CONFIG["idrac"] = new
    save_config(CONFIG)
    with _lock:
        for k in list(_cache):
            _cache[k] = None if not k.endswith("_t") else 0
    from .auth import audit
    audit(user, "iDRAC", f"configurat {host}" if new["enabled"] else "dezactivat")
    return public_cfg()


def accept_new_cert(user: str) -> dict:
    c = cfg()
    _d, fp = _request(dict(c, fingerprint="", user="", password=""), "/redfish/v1/", pin=False)   # fără parolă
    _request(dict(c, fingerprint=fp), "/redfish/v1/Systems", pin=True)
    CONFIG.setdefault("idrac", {})["fingerprint"] = fp
    save_config(CONFIG)
    from .auth import audit
    audit(user, "iDRAC", "certificat nou acceptat " + fp[:16])
    return public_cfg()


# ----------------------------------------------------------------- date
def summary(force=False) -> dict:
    """Stare generală, temperaturi, ventilatoare, consum și surse (interogat la ~1 minut)."""
    with _lock:
        if not force and _cache["summary"] and time.time() - _cache["summary_t"] < SUMMARY_TTL:
            return _cache["summary"]
    c = cfg()
    try:
        s, ch, m = _discover(c)
        sysd = _get(s, c)
        out = {
            "model": sysd.get("Model"), "maker": sysd.get("Manufacturer"), "service_tag": sysd.get("SKU") or sysd.get("SerialNumber"),
            "bios": sysd.get("BiosVersion"), "power_state": sysd.get("PowerState"), "health": _health(sysd.get("Status")),
            "hostname": sysd.get("HostName"), "temps": [], "fans": [], "psus": [], "power": None, "power_cap": None,
            "subsystems": {},
        }
        for key, name in (("ProcessorSummary", "Procesoare"), ("MemorySummary", "Memorie")):
            if sysd.get(key, {}).get("Status"):
                out["subsystems"][name] = _health(sysd[key]["Status"])
        try:
            th = _get(ch + "/Thermal", c)
            for t in th.get("Temperatures", []):
                if t.get("ReadingCelsius") is None or (t.get("Status") or {}).get("State") == "Absent":
                    continue
                out["temps"].append({"name": t.get("Name"), "value": t.get("ReadingCelsius"),
                                     "warn": t.get("UpperThresholdNonCritical"), "crit": t.get("UpperThresholdCritical"),
                                     "health": _health(t.get("Status"))})
            for f in th.get("Fans", []):
                if (f.get("Status") or {}).get("State") == "Absent":
                    continue
                out["fans"].append({"name": f.get("FanName") or f.get("Name"), "rpm": f.get("Reading") if f.get("ReadingUnits", "RPM") == "RPM" else None,
                                    "pct": f.get("Reading") if f.get("ReadingUnits") == "Percent" else None,
                                    "min": f.get("LowerThresholdCritical") or f.get("MinReadingRange"), "health": _health(f.get("Status"))})
            out["subsystems"]["Răcire"] = _health(th.get("Status")) or _worst([x["health"] for x in out["fans"]])
        except FileNotFoundError:
            pass
        try:
            pw = _get(ch + "/Power", c)
            pc = (pw.get("PowerControl") or [{}])[0]
            out["power"] = pc.get("PowerConsumedWatts")
            out["power_cap"] = pc.get("PowerCapacityWatts")
            met = pc.get("PowerMetrics") or {}
            out["power_avg"], out["power_max"] = met.get("AverageConsumedWatts"), met.get("MaxConsumedWatts")
            for p in pw.get("PowerSupplies", []):
                if (p.get("Status") or {}).get("State") == "Absent":
                    continue
                out["psus"].append({"name": p.get("Name"), "watts": p.get("PowerCapacityWatts"), "model": p.get("Model"),
                                    "input_v": p.get("LineInputVoltage"), "output_w": p.get("LastPowerOutputWatts") or p.get("PowerOutputWatts"),
                                    "firmware": p.get("FirmwareVersion"), "health": _health(p.get("Status"))})
            out["volts"] = [{"name": v.get("Name"), "value": v.get("ReadingVolts"), "health": _health(v.get("Status"))}
                            for v in pw.get("Voltages", []) if v.get("ReadingVolts") is not None]
            out["subsystems"]["Alimentare"] = _worst([x["health"] for x in out["psus"]])
        except FileNotFoundError:
            pass
        try:
            mg = _get(m, c)
            out["idrac_fw"] = mg.get("FirmwareVersion")
            out["idrac_model"] = mg.get("Model")
        except (FileNotFoundError, IdracError):
            pass
        out["time"] = time.time()
        with _lock:
            _cache.update(summary=out, summary_t=time.time(), error=None)
        return out
    except IdracError as e:
        with _lock:
            _cache["error"] = str(e)
            _cache["summary_t"] = time.time()
        raise


def _worst(hs: list) -> str:
    order = {"Critical": 3, "Warning": 2, "OK": 1}
    hs = [h for h in hs if h]
    return max(hs, key=lambda h: order.get(h, 0)) if hs else ""


def storage(force=False) -> dict:
    """Controlere RAID, discuri fizice (stare, tip, durată de viață rămasă) și volumele RAID."""
    with _lock:
        if not force and _cache["storage"] and time.time() - _cache["storage_t"] < SLOW_TTL:
            return _cache["storage"]
    c = cfg()
    s, _ch, _m = _discover(c)
    ctrls = []
    try:
        coll = _get(s + "/Storage", c)
    except FileNotFoundError:
        raise IdracError("Firmware-ul iDRAC nu oferă informații despre discuri prin Redfish (e nevoie de iDRAC 8 cu firmware 2.60 sau mai nou).")
    for cp in _members(coll):
        st = _get(cp, c)
        ctrl = {"name": st.get("Name") or st.get("Id"), "health": _health(st.get("Status")), "drives": [], "volumes": []}
        sc = (st.get("StorageControllers") or [{}])[0]
        ctrl["model"], ctrl["firmware"] = sc.get("Model") or sc.get("Name"), sc.get("FirmwareVersion")
        for d in st.get("Drives", []):
            try:
                dd = _get(d["@odata.id"], c)
            except (FileNotFoundError, IdracError):
                continue
            ctrl["drives"].append({
                "name": dd.get("Name"), "model": dd.get("Model"), "maker": dd.get("Manufacturer"), "serial": dd.get("SerialNumber"),
                "size": dd.get("CapacityBytes"), "media": dd.get("MediaType"), "protocol": dd.get("Protocol"),
                "rpm": dd.get("RotationSpeedRPM"), "life_left": dd.get("PredictedMediaLifeLeftPercent"),
                "failure_predicted": dd.get("FailurePredicted"), "firmware": dd.get("Revision"),
                "health": _health(dd.get("Status")), "state": (dd.get("Status") or {}).get("State"),
                "hotspare": dd.get("HotspareType") not in (None, "None"),
            })
        try:
            vols = _get(cp + "/Volumes", c)
            for vp in _members(vols):
                v = _get(vp, c)
                ctrl["volumes"].append({"name": v.get("Name"), "raid": v.get("VolumeType") or v.get("RAIDType"),
                                        "size": v.get("CapacityBytes"), "health": _health(v.get("Status"))})
        except (FileNotFoundError, IdracError):
            pass
        if ctrl["drives"] or ctrl["volumes"] or "RAID" in (ctrl["name"] or ""):
            ctrls.append(ctrl)
    out = {"controllers": ctrls, "time": time.time()}
    with _lock:
        _cache.update(storage=out, storage_t=time.time())
    return out


def memory() -> list:
    """Modulele de memorie, cu starea raportată de iDRAC pentru fiecare."""
    c = cfg()
    s, _ch, _m = _discover(c)
    try:
        coll = _get(s + "/Memory", c)
    except FileNotFoundError:
        raise IdracError("Firmware-ul iDRAC nu oferă starea modulelor de memorie prin Redfish.")
    out = []
    for p in _members(coll):
        try:
            m = _get(p, c)
        except (FileNotFoundError, IdracError):
            continue
        if (m.get("Status") or {}).get("State") == "Absent" or not m.get("CapacityMiB"):
            continue
        out.append({"slot": m.get("DeviceLocator") or m.get("Name") or m.get("Id"), "size_mib": m.get("CapacityMiB"),
                    "speed": m.get("OperatingSpeedMhz"), "maker": m.get("Manufacturer"), "part": (m.get("PartNumber") or "").strip(),
                    "serial": m.get("SerialNumber"), "health": _health(m.get("Status"))})
    out.sort(key=lambda x: str(x["slot"]))
    return out


def sel(force=False) -> list:
    """Jurnalul de evenimente hardware (System Event Log), cele mai noi primele."""
    with _lock:
        if not force and _cache["sel"] is not None and time.time() - _cache["sel_t"] < SLOW_TTL:
            return _cache["sel"]
    c = cfg()
    _s, _ch, m = _discover(c)
    data = None
    for p in (m + "/LogServices/Sel/Entries", m + "/Logs/Sel"):
        try:
            data = _get(p, c)
            break
        except FileNotFoundError:
            continue
    if data is None:
        raise IdracError("Jurnalul hardware nu e disponibil prin Redfish pe acest iDRAC.")
    out = []
    for e in data.get("Members", []):
        out.append({"id": e.get("Id"), "time": e.get("Created"), "severity": e.get("Severity") or e.get("EntryType"),
                    "message": e.get("Message"), "code": e.get("MessageId") or e.get("SensorType")})
    out.sort(key=lambda x: x.get("time") or "", reverse=True)
    with _lock:
        _cache.update(sel=out, sel_t=time.time())
    return out


def status() -> dict:
    """Ce știm fără să întrebăm iDRAC-ul (pentru Dashboard și alerte)."""
    with _lock:
        return {"configured": cfg()["enabled"], "summary": _cache["summary"], "error": _cache["error"]}


def start_poller():
    """Citește starea la fiecare minut, ca alertele și Dashboard-ul să aibă date proaspete."""
    global _poller_started
    if _poller_started:
        return
    _poller_started = True

    def loop():
        while True:
            if cfg()["enabled"]:
                try:
                    summary(force=True)
                except Exception:
                    pass
            time.sleep(60)
    threading.Thread(target=loop, daemon=True, name="idrac").start()
