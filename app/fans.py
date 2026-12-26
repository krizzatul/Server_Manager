"""Ventilatoarele serverului după temperatura plăcii video.

Tesla T4 nu are ventilator propriu, iar iDRAC nu îi vede temperatura: cu turația normală, sub sarcină AI, placa trece de
75 °C. Panoul citește temperatura plăcii și mută „Fan Speed Offset” din iDRAC între patru trepte. Urcă imediat și coboară
doar după câteva minute de liniște, ca ventilatoarele să nu oscileze. Offsetul doar adaugă turație peste cea calculată de
iDRAC, deci protecțiile iDRAC pentru procesoare, memorie și discuri rămân neatinse.

La nesiguranță răcim mai mult: fără temperatura plăcii, treapta e cel puțin Medium.
"""
import threading
import time
from collections import deque

from . import gpu, idrac, idracssh
from .config import CONFIG, IS_WINDOWS, save_config

LEVELS = [255, 0, 2, 1]             # Oprit, Low, Medium, High (valorile racadm)
SAFE = 2                            # treapta de siguranță: Medium
DEFAULT_THRESHOLDS = [60, 70, 78]   # °C de la care pornesc Low, Medium, High
LIMITS = [(45, 70), (50, 78), (55, 82)]
QUIET = 300                         # secunde de liniște înainte de a coborî
MARGIN = 5                          # °C sub prag, tot timpul de mai sus
STALE = 45                          # temperatura mai veche de atât nu mai e de încredere
REREAD = 3600                       # recitim treapta din iDRAC (poate a schimbat-o cineva de mână)
EVERY = 10

_lock = threading.RLock()           # o singură discuție cu iDRAC odată
_started = False
_state = {"value": None, "temp": None, "error": "", "error_since": 0.0, "next_try": 0.0, "read_at": 0.0, "note": "",
          "failed": False}
_log: deque = deque(maxlen=60)


def valid_thresholds(v) -> list:
    try:
        t = [int(x) for x in v]
    except (TypeError, ValueError):
        raise idrac.IdracError("Praguri invalide.")
    if len(t) != 3 or not t[0] + 3 <= t[1] or not t[1] + 3 <= t[2]:
        raise idrac.IdracError("Pragurile trebuie să crească, cu cel puțin 3 °C între ele.")
    for x, (lo, hi), name in zip(t, LIMITS, ("Low", "Medium", "High")):
        if not lo <= x <= hi:
            raise idrac.IdracError(f"Pragul pentru {name} trebuie să fie între {lo} și {hi} °C.")
    return t


def cfg() -> dict:
    s = CONFIG.get("fans")
    s = s if isinstance(s, dict) else {}
    try:
        thr = valid_thresholds(s.get("thresholds") or DEFAULT_THRESHOLDS)
    except idrac.IdracError:
        thr = list(DEFAULT_THRESHOLDS)
    orig = s.get("original")
    return {"enabled": s.get("enabled") is True, "thresholds": thr, "restore": s.get("restore") is True,
            "original": orig if type(orig) is int and orig in idracssh.VALUES else None}


def _save(**kw):
    CONFIG["fans"] = dict(cfg(), **kw)
    save_config(CONFIG)


# ----------------------------------------------------------------- decizia
class Control:
    """Alege treapta din temperaturi. Fără legătură cu iDRAC, ca să poată fi testată singură."""

    def __init__(self):
        self.hist: deque = deque()
        self.since = None           # de când urmărim fără întrerupere temperatura la treapta de acum
        self.wait = None            # (treapta următoare, secunde rămase), cât timp se pregătește coborârea

    def reset(self):
        self.hist.clear()
        self.since = self.wait = None

    def decide(self, now: float, temp: float, level: int, thr: list) -> int:
        if self.since is None:
            self.since = now
        self.hist.append((now, temp))
        while self.hist[0][0] < now - QUIET:
            self.hist.popleft()
        self.wait = None
        want = sum(temp >= x for x in thr)
        if want >= level:
            return want
        need = lambda t: min(level, sum(t + MARGIN >= x for x in thr))
        if now - self.since >= QUIET:
            down = need(max(t for _, t in self.hist))
            if down < level:
                return down
        if need(temp) < level:      # liniștea se numără de la ultima citire care încă cerea treapta de acum
            hot = max((ts for ts, t in self.hist if need(t) >= level), default=self.since)
            self.wait = (need(temp), max(0, QUIET - (now - max(hot, self.since))))
        return level


_control = Control()


def _level(value) -> int | None:
    if value is None:
        return None
    return LEVELS.index(value) if value in LEVELS else len(LEVELS) - 1     # Max, pus de mână, se tratează ca High


# ----------------------------------------------------------------- iDRAC
def _failed(e: Exception, now: float):
    first = not _state["error"]
    _state.update(error=str(e)[:400], failed=True)
    if first:
        _state["error_since"] = now
    slow = isinstance(e, (idracssh.LoginRefused, idracssh.KeyChanged))
    _state["next_try"] = now + (600 if slow else min(300, max(30, now - _state["error_since"])))


def _worked(value: int, now: float):
    _state.update(value=value, read_at=now)


def _apply(value: int, why: str, now: float):
    old = _state["value"]
    try:
        _worked(idracssh.write(value), now)
    except idrac.IdracError as e:
        _failed(e, now)
        return
    _control.reset()
    _log.appendleft({"time": now, "from": idracssh.VALUES.get(old, "?"), "to": idracssh.VALUES[value], "temp": _state["temp"], "why": why})


def step(now: float, started: float):
    """O trecere. Eroarea se șterge abia după o trecere întreagă reușită: o citire care merge nu ascunde o scriere refuzată."""
    with _lock:
        if now < _state["next_try"]:
            _read_temp(now)
            return
        _state["failed"] = False
        _pass(now, started)
        if not _state["failed"]:
            _state.update(error="", error_since=0.0, next_try=0.0)


def _read_temp(now: float) -> bool:
    temp, at = gpu.hottest()
    fresh = temp is not None and now - at <= STALE
    _state["temp"] = temp if fresh else None
    return fresh


def _pass(now: float, started: float):
    """Citește temperatura, alege treapta și o trimite doar dacă se schimbă."""
    c = cfg()
    fresh = _read_temp(now)
    temp = _state["temp"]
    if not c["enabled"]:
        if c["restore"]:            # oprirea nu a reușit să pună treapta inițială la loc: reîncercăm
            _apply(LEVELS[SAFE] if c["original"] is None else c["original"], "oprirea controlului", now)
            if not _state["failed"]:
                _save(restore=False)
        return
    if _state["value"] is None or _state["error"] or now - _state["read_at"] > REREAD:
        try:
            value = idracssh.read()
        except idrac.IdracError as e:
            _failed(e, now)
            return
        if _state["value"] not in (None, value):
            _log.appendleft({"time": now, "from": idracssh.VALUES[_state["value"]], "to": idracssh.VALUES[value],
                             "temp": _state["temp"], "why": "schimbat din afara panoului"})
        _worked(value, now)
    level = _level(_state["value"])
    if not fresh:
        _control.reset()
        if now - started <= STALE:  # panoul abia a pornit, placa nu a fost citită încă
            return
        _state["note"] = "Nu pot citi temperatura plăcii video; ventilatoarele stau cel puțin pe Medium."
        if level < SAFE:
            _apply(LEVELS[SAFE], "placa video nu poate fi citită", now)
        return
    _state["note"] = ""
    want = _control.decide(now, temp, level, c["thresholds"])
    if want != level:
        _apply(LEVELS[want], "placa s-a încălzit" if want > level else "placa s-a răcit", now)


def start():
    global _started
    if _started or not IS_WINDOWS:
        return
    _started = True

    def loop():
        t0 = time.time()
        while True:
            try:
                step(time.time(), t0)
            except Exception as e:  # noqa: BLE001 — un control oprit pe tăcute ar lăsa placa fără răcire
                _failed(e, time.time())
            time.sleep(EVERY)
    threading.Thread(target=loop, daemon=True, name="fans").start()


# ----------------------------------------------------------------- din panou
def _ready() -> dict:
    c = idrac.cfg()
    if not c["enabled"] or not c["host"]:
        raise idrac.IdracError("Conectează întâi panoul la iDRAC, în fila „Conexiune”.")
    return c


def check() -> dict:
    """Primul pas: amprenta cheii SSH, fără să trimitem parola."""
    c = _ready()
    fp = idracssh.fingerprint(c)
    return {"fingerprint": fp, "known": bool(c.get("ssh_key")), "changed": bool(c.get("ssh_key")) and fp != c["ssh_key"]}


def enable(d: dict, user: str) -> dict:
    thr = valid_thresholds(d.get("thresholds") or cfg()["thresholds"])
    fp = str(d.get("fingerprint", "")).lower()
    if len(fp) != 64 or set(fp) - set("0123456789abcdef"):
        raise idrac.IdracError("Lipsește amprenta cheii SSH a iDRAC-ului.")
    if not gpu.hottest()[1]:
        raise idrac.IdracError("Panoul nu citește nicio placă video, deci nu are după ce să regleze ventilatoarele.")
    with _lock:
        c = dict(_ready(), ssh_key=fp)
        now = time.time()
        value = idracssh.read(c)
        idracssh.write(value, c)        # aceeași valoare: nu schimbă nimic, dar arată dacă avem dreptul să scriem
        old = cfg()
        CONFIG.setdefault("idrac", {})["ssh_key"] = fp
        # treapta ta de dinainte; dacă o oprire anterioară nu a apucat s-o pună la loc, o păstrăm pe aceea
        keep = old["original"] if old["original"] is not None and (old["enabled"] or old["restore"]) else value
        _save(enabled=True, thresholds=thr, original=keep, restore=False)
        _control.reset()
        _worked(value, now)
        _state.update(error="", error_since=0.0, next_try=0.0, note="")
    from .auth import audit
    audit(user, "ventilatoare", f"control automat pornit ({'/'.join(map(str, thr))} °C)")
    return status()


def set_thresholds(d: dict, user: str) -> dict:
    thr = valid_thresholds(d.get("thresholds"))
    with _lock:
        _save(thresholds=thr)
        _control.reset()
    from .auth import audit
    audit(user, "ventilatoare", f"praguri {'/'.join(map(str, thr))} °C")
    return status()


def disable(user: str) -> dict:
    with _lock:
        c = cfg()
        if c["enabled"]:
            _save(enabled=False, restore=True)
            _state["next_try"] = 0.0
            now = time.time()
            step(now, now)              # pune la loc treapta de dinainte; dacă nu merge, bucla reîncearcă
            _state["note"] = ""
    from .auth import audit
    audit(user, "ventilatoare", "control automat oprit")
    return status()


def status() -> dict:
    c = cfg()
    v = _state["value"]
    s = idrac.status()["summary"] or {}
    rpm = [f["rpm"] for f in s.get("fans", []) if f.get("rpm")]
    w = _control.wait if c["enabled"] and not _state["error"] else None
    return {"next": {"level": idracssh.VALUES[LEVELS[w[0]]], "seconds": round(w[1])} if w else None,
            "rpm": round(sum(rpm) / len(rpm)) if rpm else None, "power": s.get("power"), "sensors_at": s.get("time"),
            "enabled": c["enabled"], "restoring": c["restore"], "thresholds": c["thresholds"], "limits": LIMITS,
            "original": idracssh.VALUES.get(c["original"]), "level": idracssh.VALUES.get(v), "temp": _state["temp"],
            "error": _state["error"], "error_since": _state["error_since"], "note": _state["note"],
            "quiet_minutes": QUIET // 60, "log": list(_log), "idrac": idrac.cfg()["enabled"]}
