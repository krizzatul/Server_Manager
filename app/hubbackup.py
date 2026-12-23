"""Copia de siguranță a eSurvey AI Hub, văzută din panou (doar citire).

De la versiunea 0.11.0 Hub-ul își face singur copia (Administrare → Setări → Copie de siguranță). Panoul îi citește starea din
dosarul data, ca să avertizeze când datele nu sunt salvate și ca să nu oprească Hub-ul în timpul unei copii.
"""
import json
import time
from datetime import datetime
from pathlib import Path

from . import hub

MIN_HUB = "0.11.0"
STALE = 12 * 3600            # o copie „în curs” mai veche de atât a rămas scrisă de un Hub oprit la mijloc
RETRIES, RETRY = 3, 75 * 60  # Hub-ul reia singur un eșec de cel mult două ori, din oră în oră
WHERE = "eSurvey AI Hub → Administrare → Setări → Copie de siguranță"


def _json(p: Path, kind):
    try:
        d = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return kind()
    return d if isinstance(d, kind) else kind()


def _ts(x) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _history(d: str) -> list:
    return [x for x in _json(Path(d) / "data" / "backup_history.json", list) if isinstance(x, dict)]


def copying() -> bool:
    """Hub-ul scrie sau restaurează chiar acum o copie, deci nu trebuie oprit."""
    d = hub.find_dir()
    h = _history(d)[:1] if d else []
    return bool(h) and h[0].get("status") == "running" and time.time() - _ts(h[0].get("ts")) < STALE


def read() -> dict:
    """Starea copiei. Din setările Hub-ului se iau doar câmpurile de mai jos: parolele nu se citesc mai departe de aici."""
    from .updater import newer
    d = hub.find_dir()
    if not d:
        return {"found": False}
    try:
        version = (Path(d) / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        version = ""
    b = _json(Path(d) / "data" / "config.json", dict).get("backup")
    b = b if isinstance(b, dict) else {}
    supported = bool(version) and not newer(MIN_HUB, version)
    out = {"found": True, "version": version, "supported": supported, "enabled": supported and b.get("enabled") is True,
           "time": str(b.get("time") or "02:30"), "dest": str(b.get("dest") or ""), "keep": b.get("keep") or 14, "changed": _ts(b.get("changed")),
           "last": None, "last_ok": "", "running": False, "error": "", "warn": ""}
    copies = [x for x in _history(d) if x.get("kind") == "copie"] if supported else []
    if copies:
        c = copies[0]
        fresh = time.time() - _ts(c.get("ts")) < STALE
        out["last"] = {**{k: c.get(k) or "" for k in ("time", "status", "error", "file")}, "size": c.get("size") or 0}
        out["last_ok"] = next((str(x.get("time") or "") for x in copies if x.get("status") == "ok"), "")
        out["running"] = c.get("status") == "running" and fresh
        if c.get("status") == "running" and not fresh:
            out["last"].update(status="error", error="Întreruptă: Hub-ul sau serverul s-a oprit între timp.")
            out["error"] = out["last"]["error"]
        else:
            out["error"] = _error([x for x in copies if x.get("status") != "running"], out["running"])
    if not supported:
        out["warn"] = (f"Datele eSurvey AI Hub nu sunt salvate: versiunea instalată ({version or 'necunoscută'}) nu își face singură copia, iar panoul "
                       f"nu o mai face. Actualizează Hub-ul la {MIN_HUB} sau mai nou, apoi pornește copia din {WHERE}.")
    elif not out["enabled"]:
        out["warn"] = f"Datele eSurvey AI Hub nu sunt salvate zilnic: copia lui nu e pornită. O pornești din {WHERE}."
    return out


def _error(done: list, running: bool) -> str:
    """Motivul ultimului eșec, dacă a rămas eșec: cât timp Hub-ul mai încearcă singur, nu se anunță nimic."""
    if not done or done[0].get("status") != "error":
        return ""
    fails = next((i for i, x in enumerate(done) if x.get("status") == "ok"), len(done))
    if done[0].get("trigger") == "programat" and fails < RETRIES and (running or time.time() - _ts(done[0].get("ts")) < RETRY):
        return ""
    return str(done[0].get("error") or "eroare necunoscută")


def alert_item() -> dict | None:
    """Copia Hub-ului în forma cerută de alerts_services._backup_items."""
    s = read()
    if not s.get("enabled"):
        return None
    changed = datetime.fromtimestamp(s["changed"]).isoformat(timespec="seconds") if s["changed"] else ""
    return {"key": "hub", "name": "eSurvey AI Hub", "last": (s["last"] or {}).get("time") or None, "running": s["running"], "error": s["error"],
            "job": {"enabled": True, "days": list(range(7)), "time": s["time"], "changed": changed}, "where": WHERE,
            "patience": 10}      # după o repornire a serverului, Hub-ul recuperează singur ora ratată în câteva minute
