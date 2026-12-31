"""Verificarea „Backup” din Securitate: toate copiile de siguranță de pe server, nu doar joburile din secțiunea Backup.

AI Hub, Dosare și ARK Manager își fac singure copiile, iar panoul o face pe a lui; aici se vede dacă sunt pornite, dacă au reușit
de curând și dacă stau pe alt disc. Regulile sunt cele din Backup → Reinstalare (reinstall.py), ca cele două să nu se contrazică.
"""
from datetime import datetime
from pathlib import Path

from .config import CONFIG, read_json
from .reinstall import FRESH, _age, _app_row, _ark_rows, _panel_rows, _place, _row, _when, _worst

WEEK = 8 * 86400


def _late(last: str, days) -> bool:
    return _age(last) > (FRESH if len(days or []) == 7 else WEEK)


def _panel() -> list:
    from . import safecopy
    r = {**_panel_rows()[0], "name": "Setările panoului"}
    if r["level"] != "bad" and (safecopy.history() or [{}])[0].get("status") == "error":
        r.update(level="warn", text=r["text"] + " Ultima încercare a eșuat.")
    return [r]


def _app(key: str) -> list:
    from . import appbackup
    b = appbackup.ALL[key]
    r = _app_row(b)
    if r and r["level"] == "bad" and b.read().get("enabled") and b.read().get("warn"):
        r["level"] = "warn"                # copia se face, dar are o lipsă (de ex. nu e criptată)
    return [r] if r else []


def _ark_worlds() -> list:
    return [r for r in _ark_rows() if r["key"] == "arklumi"]


def _db() -> list:
    from . import database
    if not CONFIG.get("db", {}).get("password"):
        return []
    act, b = {"label": "Deschide", "app": "bd"}, database.cfg()["backup"]
    if not b["enabled"]:
        return [_row("db", "Bazele de date", "bad", "Copia automată e oprită.", act)]
    hist = read_json(database.HISTORY_FILE, [])
    good = str(next((h.get("time") for h in hist if h.get("status") == "ok"), "") or "")
    failed = bool(hist) and hist[0].get("status") != "ok"
    lvl, where = _place(b["dest"] or str(database.backup_dest()))
    return [_row("db", "Bazele de date", _worst(lvl, "bad" if not good else "warn" if failed or _late(good, b["days"]) else "ok"),
                 f"Ultima copie reușită: {_when(good)}. {where}." + (" Ultima încercare a eșuat." if failed else ""), act)]


def _folders() -> list:
    from .backup import backups
    act, jobs = {"label": "Deschide", "tab": "dosare"}, backups.jobs()
    if not jobs:
        return [_row("foldere", "Alte foldere", "info", "Niciun job. Dacă ții pe server lucrări sau documente care nu mai sunt și în altă parte, fă-le aici un job.", act)]
    on = [j for j in jobs if j.get("enabled")]
    bad = [j["name"] for j in on if j.get("last_status") not in ("ok", "warning") or _late(j.get("last_run") or "", j.get("days"))]
    same = [j["name"] for j in on if Path(j["source"]).anchor.lower() == Path(j["dest"]).anchor.lower() and not j["dest"].startswith("\\\\")]
    text = f"{len(on) - len(bad)} din {len(on)} joburi pornite au reușit de curând." if on else "Toate joburile sunt oprite."
    return [_row("foldere", "Alte foldere", "warn" if bad or same or not on else "ok",
                 text + (f" De verificat: {', '.join(bad)}." if bad else "") + (f" Pe același disc cu sursa: {', '.join(same)}." if same else ""), act)]


PARTS = (("Setările panoului", _panel), ("AI Hub", lambda: _app("hub")), ("eSurvey Dosare", lambda: _app("dosare")), ("ARK Manager", lambda: _app("ark")),
         ("Lumile ARK", _ark_worlds), ("Bazele de date", _db), ("Alte foldere", _folders))


def check() -> dict:
    rows = []
    for name, fn in PARTS:
        try:
            rows += fn()
        except Exception as e:  # noqa: BLE001 — o copie care nu se poate verifica se arată, nu oprește verificarea sistemului
            rows.append(_row(name, name, "warn", f"Starea copiei nu a putut fi citită: {str(e)[:150]}"))
    real = [r for r in rows if r["level"] != "info"]
    bad = [r["name"] for r in real if r["level"] != "ok"]
    return {"status": _worst(*(r["level"] for r in real)) if real else "bad", "rows": rows, "time": datetime.now().isoformat(timespec="seconds"),
            "detail": f"{len(real) - len(bad)} din {len(real)} copii sunt în regulă" + (f" · de rezolvat: {', '.join(bad)}" if bad else "")}
