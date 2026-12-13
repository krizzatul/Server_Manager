"""Istoricul traficului pe zile: cât a primit și cât a trimis serverul în fiecare zi (ultimele 120 de zile).

La fiecare minut se citesc contoarele tuturor plăcilor de rețea și diferența față de citirea anterioară se adună la
ziua curentă. Dacă un contor o ia de la zero (repornire, placă resetată), se numără doar valoarea nouă.
"""
import threading
import time
from datetime import date

import psutil

from .config import DATA_DIR, read_json, write_json

FILE = DATA_DIR / "traffic_daily.json"
KEEP_DAYS = 120
_lock = threading.Lock()
_started = False


def _skip(name: str) -> bool:
    n = name.lower()
    return n.startswith("lo") or "loopback" in n or "pseudo" in n


def _totals() -> dict:
    return {k: (v.bytes_recv, v.bytes_sent) for k, v in psutil.net_io_counters(pernic=True).items() if not _skip(k)}


def _tick(st: dict):
    now = _totals()
    prev = st.get("last") or {}
    rx = tx = 0
    for nic, (r, t) in now.items():
        pr, pt = prev.get(nic, (r, t))
        rx += r - pr if r >= pr else r
        tx += t - pt if t >= pt else t
    st["last"] = now
    day = date.today().isoformat()
    d = st.setdefault("days", {}).setdefault(day, {"rx": 0, "tx": 0})
    d["rx"] += rx
    d["tx"] += tx
    for k in sorted(st["days"])[:-KEEP_DAYS]:
        st["days"].pop(k, None)


def start():
    global _started
    if _started:
        return
    _started = True

    def loop():
        st = read_json(FILE, {})
        st["last"] = None   # după o repornire a panoului nu știm ce s-a întâmplat între timp: pornim de la valorile de acum
        _tick(st)
        while True:
            time.sleep(60)
            try:
                with _lock:
                    _tick(st)
                    write_json(FILE, {"days": st["days"]})
            except Exception:
                pass
    threading.Thread(target=loop, daemon=True, name="traffic-daily").start()


def daily(days: int = 30) -> list:
    st = read_json(FILE, {})
    out = [{"day": k, **v} for k, v in sorted(st.get("days", {}).items())]
    return out[-days:]
