"""Ultima actualizare a fiecărei aplicații instalate din panou (eSurvey AI Hub, eSurvey Dosare), ca să se vadă și după o repornire."""
import threading
from datetime import datetime

from .config import DATA_DIR, read_json, write_json

FILE = DATA_DIR / "app_updates.json"
_lock = threading.Lock()


def last(key: str) -> dict | None:
    r = read_json(FILE, {}).get(key)
    return r if isinstance(r, dict) else None


def record(key: str, old: str, new: str, error: str = ""):
    with _lock:
        d = read_json(FILE, {})
        d[key] = {"status": "failed" if error else "ok", "from": old, "to": new, "error": error[:400],
                  "time": datetime.now().isoformat(timespec="seconds")}
        write_json(FILE, d)
