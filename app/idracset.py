"""Setările de alimentare și de răcire din iDRAC, schimbate din panou (Hardware → Alimentare și răcire).

Fiecare setare are o listă fixă de valori, din ghidul RACADM pentru iDRAC 8. Panoul o trimite, apoi o citește înapoi:
„reușit” înseamnă că iDRAC arată valoarea nouă. Ce ar putea opri sau încetini serverul e verificat înainte.
"""
import re
import time

from . import fans, idrac, idracssh

_T, _P = "system.thermalsettings.", "system.power."
_ONOFF = {0: "Oprit", 1: "Pornit"}
SETTINGS = {
    "redundancy": {"obj": [_P + "RedundancyPolicy", "system.serverpwr.PSRedPolicy"], "label": "Politica de redundanță",
                   "values": {0: "Fără redundanță", 1: "Redundanță pe intrare (o sursă ajunge)"}},
    "hotspare": {"obj": [_P + "Hotspare.Enable"], "label": "Hot Spare", "values": _ONOFF},
    "primary": {"obj": [_P + "Hotspare.PrimaryPSU"], "label": "Sursa principală", "values": {1: "PSU1", 2: "PSU2"}},
    "pfc": {"obj": [_P + "PFCEnable", _P + "PFC.Enable"], "label": "Corecția factorului de putere", "values": _ONOFF},
    "cap": {"obj": [_P + "Cap.Enable"], "label": "Limită de consum", "values": _ONOFF},
    "profile": {"obj": [_T + "ThermalProfile"], "label": "Profil termic",
                "values": {0: "Implicit", 1: "Performanță maximă", 2: "Consum minim"}},
    "exhaust": {"obj": [_T + "AirExhaustTemp"], "label": "Limita aerului evacuat",
                "values": {0: "40 °C", 1: "45 °C", 2: "50 °C", 3: "55 °C", 4: "60 °C", 255: "Implicit (70 °C)"}},
    "offset": {"obj": [idracssh.OBJ], "label": "Turație suplimentară", "values": idracssh.VALUES},
    "minfan": {"obj": [_T + "MinimumFanSpeed"], "label": "Turația minimă", "values": None},
}
_WATTS, _WMIN, _WMAX = (_P + "Cap." + x for x in ("Watts", "MinThreshold", "MaxThreshold"))
_cache: dict = {}
TRIES, PAUSE = 8, 2.5            # iDRAC are uneori nevoie de câteva secunde până arată valoarea nouă


def _fields(out: str) -> dict:
    """„#MFSMinimumLimit=12” → {"mfsminimumlimit": "12"}; iDRAC marchează cu # câmpurile care doar se citesc."""
    return {m.group(1).lower(): m.group(2).strip()
            for m in re.finditer(r"^[#!\s]*([A-Za-z][\w.]*)\s*=\s*([^\r\n]*)", out, re.M)}


def _num(raw) -> int | None:
    m = re.match(r"\s*(\d+)", raw or "")
    return int(m.group(1)) if m else None


def parse(key: str, raw: str | None) -> int | None:
    """Valoarea racadm din textul afișat de iDRAC, care poate fi un nume sau un număr."""
    if not raw:
        return None
    t, n = raw.strip().lower(), _num(raw)
    if key == "exhaust":
        n = _num(re.sub(r"^\D+", "", t))
        return {40: 0, 45: 1, 50: 2, 55: 3, 60: 4, 70: 255}.get(n, n if n in SETTINGS[key]["values"] else None)
    if key in ("minfan", "watts"):
        return n
    if n is not None:
        return n if n in SETTINGS[key]["values"] else None
    if key == "redundancy":
        return 0 if t.startswith("not") else 1 if t.startswith(("input", "a/b", "ac")) else None
    if key == "primary":
        return {"psu1": 1, "psu2": 2}.get(t.replace(" ", ""))
    if key == "profile":
        return 0 if t.startswith(("default", "auto")) else 1 if t.startswith("max") else 2 if t.startswith("min") else None
    if key == "offset":
        return next((v for name, v in idracssh._NAMES.items() if t.startswith(name)), None)
    return 1 if t.startswith("enabled") else 0 if t.startswith("disabled") else None


def _single(out: str, short: str) -> str | None:
    """Răspunsul la o singură setare: „Nume=valoare” sau, la grupa de alimentare, doar valoarea pe un rând."""
    f = _fields(out)
    if f:
        return f.get(short, f.get(short.split(".")[-1]))
    if re.search(r"\bERROR\b", out):
        return None
    return next((x.strip() for x in out.splitlines() if x.strip() and not re.match(r"\s*(\[|RAC\d+)", x)), None)


def _group(s: idracssh.Session, g: str) -> dict:
    try:
        return _fields(s.get(g))
    except idracssh.LoginRefused:
        raise
    except idrac.IdracError:
        return {}


def _one(s: idracssh.Session, objs, groups: dict | None = None):
    """(obiectul care a răspuns, textul lui, eroarea). Caută în grupă, care are mereu numele setărilor, apoi separat.

    Fără `groups`, grupa se citește acum: așa verificăm o schimbare."""
    err = ""
    for o in objs:
        g, short = o.rsplit(".", o.count(".") - 1)[0], o.split(".", 2)[2].lower()
        group = _group(s, g) if groups is None else groups.get(g, {})
        if short in group:
            return o, group[short], ""
        try:
            out = s.get(o)
        except idracssh.LoginRefused:
            raise
        except idrac.IdracError as e:
            err = str(e)
            continue
        raw = _single(out, short)
        if raw is not None:
            return o, raw, ""
        err = "iDRAC nu a dat valoarea setării. Răspuns: " + (" ".join(out.split())[:200] or "nimic")
    return None, None, err


def psu_load(out: str) -> dict:
    """„PS1 Current 1   Ok   0.6Amps” → {"amps": {"1": 0.6}, ...}, plus starea redundanței surselor."""
    red = re.search(r"PS Redundancy[ \t]+(\S[^\r\n]*)", out)
    return {"amps": {m.group(1): float(m.group(2)) for m in re.finditer(r"^\s*PS(\d)\s+Current\s+\d+\s+.*?(\d+(?:\.\d+)?)\s*Amps", out, re.M)},
            "redundancy": re.split(r"\s{2,}", red.group(1).strip())[0][:60] if red else None}


def _load(s: idracssh.Session) -> dict:
    try:
        return psu_load(s.sensors())
    except idracssh.LoginRefused:
        raise
    except idrac.IdracError:        # doar informativ: setările rămân utilizabile și fără el
        return {"amps": {}, "redundancy": None}


def _read(s: idracssh.Session, load: bool = True) -> dict:
    groups = {g: _group(s, g) for g in idracssh.GROUPS[:2]}         # a treia e doar pentru numele nou al redundanței
    items = {}
    for key, d in SETTINGS.items():
        obj, raw, err = _one(s, d["obj"], groups)
        items[key] = {"obj": obj, "raw": raw, "value": parse(key, raw), "error": err}
    lim = {}
    for name, obj in (("watts", _WATTS), ("watts_min", _WMIN), ("watts_max", _WMAX)):
        lim[name] = _num(_one(s, [obj], groups)[1])
    th = groups["system.thermalsettings"]
    lim["fan_min"], lim["fan_max"] = _num(th.get("mfsminimumlimit")), _num(th.get("mfsmaximumlimit"))
    return {"time": time.time(), "items": items, "limits": lim, "load": _load(s) if load else {}}


def _public(d: dict) -> dict:
    f = fans.cfg()
    return {"need_key": False, "time": d["time"], "limits": d["limits"], "load": d["load"], "fans_auto": f["enabled"] or f["restore"],
            "items": {k: {"label": SETTINGS[k]["label"], "raw": v["raw"], "value": v["value"], "error": v["error"],
                          "values": [[n, t] for n, t in (SETTINGS[k]["values"] or {}).items()]} for k, v in d["items"].items()}}


def get(refresh: bool = False) -> dict:
    c = fans._ready()
    if not c.get("ssh_key"):
        return {"need_key": True}
    if refresh or not _cache or _cache.get("host") != c["host"]:
        with idracssh.Session(c) as s:
            d = _read(s)
        _cache.clear()
        _cache.update(d, host=c["host"])
    return _public(_cache)


def trust(d: dict, user: str) -> dict:
    """Confirmă cheia SSH. O păstrăm doar dacă și conectarea reușește."""
    from .auth import audit
    from .config import CONFIG, save_config
    fp = str(d.get("fingerprint", "")).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", fp):
        raise idrac.IdracError("Lipsește amprenta cheii SSH a iDRAC-ului.")
    c = dict(fans._ready(), ssh_key=fp)
    with idracssh.Session(c):
        pass
    CONFIG.setdefault("idrac", {})["ssh_key"] = fp
    save_config(CONFIG)
    audit(user, "idrac", "cheie SSH confirmată")
    return get(True)


# ----------------------------------------------------------------- schimbarea
def _psus_ok():
    """Redundanța și Hot Spare au sens doar cu două surse bune; altfel o schimbare ar putea lăsa serverul pe una defectă."""
    p = idrac.summary(True)["psus"]
    bad = [x["name"] or "o sursă" for x in p if x.get("health") not in (None, "OK")]
    if len(p) < 2 or bad:
        raise idrac.IdracError("Nu schimb nimic: " + (f"{', '.join(bad)} nu e în stare bună." if bad else "iDRAC nu vede două surse de alimentare.")
                               + " Verifică întâi cablurile și sursele.")


def _put(s: idracssh.Session, objs, key: str, value: int, name: str):
    """Scrie și citește înapoi. Dacă iDRAC nu reține valoarea sub primul nume al setării, îl încearcă pe următorul."""
    why = []
    for o in objs:
        obj, raw, err = _one(s, [o])
        if obj is None:
            why.append(f"{o}: {err}")
            continue
        if parse(key, raw) == value:
            return
        try:
            s.set(obj, value)
        except idracssh.LoginRefused:
            raise
        except idrac.IdracError as e:
            why.append(f"{o}: {e}")
            continue
        for _ in range(TRIES):
            raw = _one(s, [obj])[1]
            if parse(key, raw) == value:
                return
            time.sleep(PAUSE)
        why.append(f"{o}: iDRAC a răspuns că a primit valoarea, dar arată în continuare „{raw or 'nimic'}”")
    raise idrac.IdracError(f"„{name}” nu s-a schimbat. " + "; ".join(why))


def _check(key: str, value: int, lim: dict):
    if key == "minfan":
        lo, hi = lim["fan_min"], lim["fan_max"]
        if value != 255 and not (lo is not None and hi is not None and lo <= value <= min(hi, 100)):
            raise idrac.IdracError(f"Turația minimă trebuie să fie între {lo} și {hi}%." if hi else "iDRAC nu spune limitele turației minime.")
    elif key == "cap":
        lo, hi = lim["watts_min"], lim["watts_max"]
        if value and not (lo and hi and lo <= value <= hi):
            raise idrac.IdracError(f"Limita de consum trebuie să fie între {lo} și {hi} W." if lo and hi else
                                   "iDRAC nu spune limitele recomandate de consum, deci nu pornesc limitarea.")
    elif value not in SETTINGS[key]["values"]:
        raise idrac.IdracError("Valoare invalidă.")


def _cap(s: idracssh.Session, watts: int):
    """Limita veche din iDRAC poate fi sub consumul normal: scriem întâi valoarea bună și abia apoi pornim limitarea."""
    objs = SETTINGS["cap"]["obj"]
    if not watts:
        return _put(s, objs, "cap", 0, "Limită de consum")
    on = parse("cap", _one(s, objs)[1]) == 1
    try:
        _put(s, [_WATTS], "watts", watts, "Limită de consum")
    except idrac.IdracError as e:
        if on or isinstance(e, idracssh.LoginRefused):
            raise
        raise idrac.IdracError(f"iDRAC nu primește valoarea cât timp limitarea e oprită, iar pornirea ei cu valoarea veche ar "
                               f"încetini serverul. Pune-o din pagina iDRAC-ului. ({e})")
    _put(s, objs, "cap", 1, "Limită de consum")


def change(d: dict, user: str) -> dict:
    key, value = d.get("key"), d.get("value")
    if key not in SETTINGS or type(value) is not int:
        raise idrac.IdracError("Setare invalidă.")
    from .auth import audit
    c = fans._ready()
    if key in ("redundancy", "hotspare", "primary"):
        _psus_ok()
    with fans._lock:                # controlul ventilatoarelor nu pornește și nu scrie în timpul schimbării
        f = fans.cfg()
        if key == "offset" and (f["enabled"] or f["restore"]):
            raise idrac.IdracError("Turația suplimentară e reglată automat. Oprește întâi controlul din fila „Răcire”.")
        with idracssh.Session(c) as s:
            before = _read(s, False)
            _check(key, value, before["limits"])
            try:
                _cap(s, value) if key == "cap" else _put(s, SETTINGS[key]["obj"], key, value, SETTINGS[key]["label"])
            except idrac.IdracError as e:
                audit(user, "idrac", str(e)[:500], ok=False)
                raise
            finally:
                _cache.clear()      # și după o eroare, fila trebuie să arate ce e acum în iDRAC
            after = _read(s)
        if key == "offset":
            fans._worked(value, time.time())
    _cache.update(after, host=c["host"])
    got = after["items"][key]
    if got["value"] != (int(value > 0) if key == "cap" else value):
        msg = f"„{SETTINGS[key]['label']}”: iDRAC a confirmat valoarea, apoi a revenit singur la „{got['raw']}”."
        audit(user, "idrac", msg, ok=False)
        raise idrac.IdracError(msg)
    old = before["items"][key]["raw"]
    audit(user, "idrac", f"{SETTINGS[key]['label']}: {old} → {after['items'][key]['raw']}" + (f" ({value} W)" if key == "cap" and value else ""))
    return _public(_cache)
