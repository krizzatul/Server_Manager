"""Istoricul lung de performanță: un punct pe minut, păstrat 90 de zile (un fișier pe zi în data/perf/).

Fiecare punct are media și maximul procesorului din minutul respectiv, memoria, rețeaua, discul și, dacă iDRAC e
conectat, temperatura cea mai mare, temperatura de intrare a aerului și consumul. Pentru afișare punctele se
grupează (5 minute pentru o zi, 30 de minute pentru o săptămână, 2 ore pentru o lună, 6 ore pentru 90 de zile).
"""
import json
import threading
import time
from datetime import date, datetime, timedelta

from .config import DATA_DIR

DIR = DATA_DIR / "perf"
KEEP_DAYS = 90
_started = False
_lock = threading.Lock()
RANGES = {1: 300, 7: 1800, 30: 7200, 90: 21600}   # zile → secunde pe punct afișat


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _sample() -> dict:
    from .monitor import monitor
    h = monitor.get_history()
    take = lambda k: list(h.get(k, []))[-30:]           # ultimul minut (un eșantion la 2 secunde)
    cpu = take("cpu")
    p = {"t": int(time.time()), "c": _avg(cpu), "cm": max(cpu) if cpu else None, "r": (take("ram") or [None])[-1],
         "rx": _avg(take("rx")), "tx": _avg(take("tx")), "dr": _avg(take("disk_r")), "dw": _avg(take("disk_w"))}
    try:
        from . import idrac
        s = idrac.status().get("summary")
        if s and time.time() - (s.get("time") or 0) < 180:
            temps = s.get("temps") or []
            if temps:
                p["tp"] = max(t["value"] for t in temps)
                inlet = next((t["value"] for t in temps if "inlet" in (t.get("name") or "").lower()), None)
                if inlet is not None:
                    p["ti"] = inlet
            if s.get("power") is not None:
                p["w"] = s["power"]
    except Exception:
        pass
    try:
        from . import gpu
        p.update(gpu.minute_summary())
    except Exception:
        pass
    return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in p.items() if v is not None}


def _cleanup():
    from . import energy
    energy.update()                 # totalurile zilelor se păstrează înainte de a șterge minutele
    limit = (date.today() - timedelta(days=KEEP_DAYS)).isoformat()
    for f in DIR.glob("*.jsonl"):
        if f.stem < limit:
            f.unlink(missing_ok=True)


def start():
    global _started
    if _started:
        return
    _started = True

    def loop():
        DIR.mkdir(parents=True, exist_ok=True)
        time.sleep(65)   # monitorul trebuie să adune întâi un minut de date
        n = 0
        while True:
            try:
                p = _sample()
                with _lock:
                    with open(DIR / f"{date.today().isoformat()}.jsonl", "a", encoding="utf-8") as f:
                        f.write(json.dumps(p, separators=(",", ":")) + "\n")
                n += 1
                if n % 360 == 1:
                    _cleanup()
            except Exception:
                pass
            time.sleep(60 - time.time() % 60 + 0.5)   # la începutul fiecărui minut
    threading.Thread(target=loop, daemon=True, name="perflog").start()


def _clean(p):
    """Păstrează doar valorile numerice; fără „t” valid, punctul e ignorat."""
    if not isinstance(p, dict):
        return None
    t = p.get("t")
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not (946684800 <= t <= 4102444800):
        return None
    out = {"t": int(t)}
    for k, v in p.items():
        if k != "t" and isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf"):
            out[k] = v
    return out


def history(days: int) -> dict:
    days = min(RANGES, key=lambda d: abs(d - days))
    step = RANGES[days]
    now = int(time.time())
    start = now - days * 86400
    start -= start % step
    n = (now - start) // step + 1
    buckets = [[] for _ in range(n)]
    d0 = datetime.fromtimestamp(start).date()
    while d0 <= date.today():
        f = DIR / f"{d0.isoformat()}.jsonl"
        if f.exists():
            with open(f, encoding="utf-8") as fh:
                for line in fh:
                    try:
                        p = json.loads(line)
                    except ValueError:
                        continue
                    p = _clean(p)
                    if p is None:       # linie stricată sau fără oră: o sărim, nu stricăm tot istoricul
                        continue
                    i = (p["t"] - start) // step
                    if 0 <= i < n:
                        buckets[i].append(p)
        d0 += timedelta(days=1)

    def series(key, how="avg"):
        out = []
        for b in buckets:
            vals = [p[key] for p in b if key in p]
            out.append(None if not vals else round(max(vals) if how == "max" else sum(vals) / len(vals), 2))
        return out

    res = {"days": days, "step": step, "start": start, "t": [start + i * step for i in range(n)],
           "cpu": series("c"), "cpu_max": series("cm", "max"), "ram": series("r"), "rx": series("rx"), "tx": series("tx"),
           "disk_r": series("dr"), "disk_w": series("dw"), "temp": series("tp", "max"), "inlet": series("ti"), "power": series("w"),
           "gpu": series("gu"), "gpu_temp": series("gt", "max"), "gpu_power": series("gw"), "gpu_mem": series("gm", "max")}
    allp = [p for b in buckets for p in b]
    peak = max(allp, key=lambda p: p.get("cm", 0), default=None)
    res["summary"] = {
        "points": len(allp),
        "cpu_avg": round(_avg([p.get("c") for p in allp]) or 0, 1) if allp else None,
        "cpu_peak": peak.get("cm") if peak else None, "cpu_peak_t": peak["t"] if peak else None,
        "ram_avg": round(_avg([p.get("r") for p in allp]) or 0, 1) if allp else None,
        "ram_max": max((p.get("r", 0) for p in allp), default=None),
        "rx_total": sum(p.get("rx", 0) * 60 for p in allp), "tx_total": sum(p.get("tx", 0) * 60 for p in allp),
        "temp_max": max((p["tp"] for p in allp if "tp" in p), default=None),
        "power_avg": round(_avg([p.get("w") for p in allp]), 0) if any("w" in p for p in allp) else None,
        "kwh": round(sum(p.get("w", 0) for p in allp) / 60 / 1000, 1) if any("w" in p for p in allp) else None,
        "since": min((p["t"] for p in allp), default=None),
        "gpu_avg": round(_avg([p.get("gu") for p in allp]), 1) if any("gu" in p for p in allp) else None,
        "gpu_temp_max": max((p["gt"] for p in allp if "gt" in p), default=None),
    }
    return res
