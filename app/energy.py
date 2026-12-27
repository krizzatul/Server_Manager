"""Consumul serverului pe zile și pe luni, din istoricul de un minut (perflog), în care iDRAC scrie puterea.

Istoricul pe minute se șterge după 90 de zile. Totalul fiecărei zile încheiate se păstrează însă în data/energy.json,
ca lunile să rămână. Adunăm doar minutele măsurate: cât serverul sau panoul au fost oprite, nu inventăm consum.
"""
import json
import math
import re
import threading
import time
from datetime import date, datetime

from . import idrac, perflog
from .config import CONFIG, DATA_DIR, read_json, save_config, write_json

FILE = DATA_DIR / "energy.json"
HOURS_MONTH = 730                   # ore într-o lună medie
_DAY = re.compile(r"\d{4}-\d\d-\d\d")
_lock = threading.Lock()
_today = {"at": 0.0, "day": "", "value": None}


def _day(path) -> dict | None:
    """Totalul unei zile. Un punct ține un minut; două puncte din același minut se numără o dată."""
    mins: dict = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    p = perflog._clean(json.loads(line))
                except ValueError:
                    continue
                if p and 0 <= p.get("w", -1) < 20000:
                    mins[p["t"] // 60] = (p["w"], p["gw"] if 0 <= p.get("gw", -1) < 5000 else None)
    except OSError:
        return None
    if not mins:
        return None
    w = sorted(x[0] for x in mins.values())
    g = [x[1] for x in mins.values() if x[1] is not None]
    return {"kwh": round(sum(w) / 60000, 3), "gpu": round(sum(g) / 60000, 3) if g else None, "min": len(w),
            "avg": round(sum(w) / len(w)), "idle": round(w[len(w) // 10]), "max": round(w[-1])}


def _stored() -> dict:
    d = read_json(FILE, {})
    return {k: v for k, v in d.items() if isinstance(k, str) and _DAY.fullmatch(k) and isinstance(v, dict)
            and all(isinstance(v.get(x), (int, float)) for x in ("kwh", "min", "avg", "idle", "max"))} if isinstance(d, dict) else {}


def update() -> dict:
    """Adună zilele încheiate care lipsesc. Se cheamă și înainte ca perflog să șteargă zilele vechi."""
    with _lock:
        days, new = _stored(), False
        today = date.today().isoformat()
        for f in sorted(perflog.DIR.glob("*.jsonl")):
            if _DAY.fullmatch(f.stem) and f.stem < today and f.stem not in days:
                v = _day(f)
                if v:
                    days[f.stem], new = v, True
        if new:
            write_json(FILE, dict(sorted(days.items())))
        return days


def price() -> float | None:
    p = (CONFIG.get("energy") or {}).get("price") if isinstance(CONFIG.get("energy"), dict) else None
    return p if isinstance(p, (int, float)) and not isinstance(p, bool) and 0 < p <= 20 else None


def set_price(value, user: str) -> dict:
    if value is not None:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value <= 20:
            raise ValueError("Prețul trebuie să fie între 0 și 20 lei pe kWh.")
        value = round(float(value), 4)
    CONFIG["energy"] = {"price": value}
    save_config(CONFIG)
    from .auth import audit
    audit(user, "consum", f"preț energie: {value} lei/kWh" if value else "preț energie șters")
    return status()


def status() -> dict:
    days = update()
    today = date.today().isoformat()
    if _today["day"] != today or time.time() - _today["at"] > 55:
        _today.update(at=time.time(), day=today, value=_day(perflog.DIR / f"{today}.jsonl"))
    if _today["value"]:
        days[today] = _today["value"]
    months: dict = {}
    for k, v in sorted(days.items()):
        m = months.setdefault(k[:7], {"m": k[:7], "kwh": 0.0, "gpu": None, "min": 0, "days": 0})
        m["kwh"] += v["kwh"]
        m["min"] += v["min"]
        m["days"] += 1
        if v.get("gpu") is not None:
            m["gpu"] = (m["gpu"] or 0) + v["gpu"]
    for m in months.values():
        m["kwh"] = round(m["kwh"], 2)
        m["gpu"] = None if m["gpu"] is None else round(m["gpu"], 2)
        m["avg"] = round(m["kwh"] * 60000 / m["min"]) if m["min"] else None
    # ritmul lunar: puterea medie din ultimele 7 zile, ponderată cu minutele măsurate
    last = [v for k, v in sorted(days.items()) if (date.today() - datetime.strptime(k, "%Y-%m-%d").date()).days < 7]
    mins = sum(v["min"] for v in last)
    avg = sum(v["kwh"] for v in last) * 60000 / mins if mins >= 720 else None
    s = idrac.status()["summary"] or {}
    now = s.get("power") if time.time() - (s.get("time") or 0) < 180 else None
    return {"price": price(), "now": now, "now_at": s.get("time") if now is not None else None, "today": today,
            "days": [{"d": k, **v} for k, v in sorted(days.items())][-90:], "months": list(months.values())[-24:],
            "pace": {"avg": round(avg), "kwh": round(avg * HOURS_MONTH / 1000, 1)} if avg else None,
            "idrac": idrac.cfg()["enabled"]}
