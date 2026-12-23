"""Copiile de siguranță pe care și le fac singure eSurvey AI Hub și eSurvey Dosare, văzute din panou (doar citire).

Ambele aplicații scriu la fel: data\\backup_history.json (istoricul, cea mai nouă prima) și data\\config.json → backup (programul).
Panoul citește starea ca să avertizeze când datele nu sunt salvate și ca să nu oprească o aplicație în timpul unei copii.
"""
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

STALE = 12 * 3600            # o copie „în curs” mai veche de atât a rămas scrisă de o aplicație oprită la mijloc


def _json(p: Path, kind):
    try:
        d = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return kind()
    return d if isinstance(d, kind) else kind()


def _num(x) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _history(d: str) -> list:
    return [x for x in _json(Path(d) / "data" / "backup_history.json", list) if isinstance(x, dict)]


@dataclass(frozen=True)
class AppBackup:
    key: str
    name: str
    copies_from: str         # versiunea de la care aplicația își face singură copia
    state_from: str          # versiunea de la care scrie și starea ei
    where: str               # unde se setează, în aplicație
    time: str                # ora implicită
    auto: str                # cum notează o copie pornită de program
    tries: int               # un eșec se anunță de la a câta încercare la rând…
    retry: int               # …sau dacă au trecut atâtea secunde fără reluare

    def find_dir(self) -> str | None:
        if self.key == "hub":
            from . import hub
            return hub.find_dir()
        from .dosare import APP
        return APP.find_dir()

    def copying(self) -> bool:
        """Aplicația scrie sau restaurează chiar acum o copie, deci nu trebuie oprită."""
        d = self.find_dir()
        h = _history(d)[:1] if d else []
        return bool(h) and h[0].get("status") == "running" and time.time() - _num(h[0].get("ts")) < STALE

    def read(self) -> dict:
        """Starea copiei. Din setările aplicației se iau doar câmpurile de mai jos: parolele nu se citesc mai departe de aici."""
        from .updater import newer
        d = self.find_dir()
        if not d:
            return {"key": self.key, "name": self.name, "found": False}
        try:
            version = (Path(d) / "VERSION").read_text(encoding="utf-8").strip()
        except OSError:
            version = ""
        b = _json(Path(d) / "data" / "config.json", dict).get("backup")
        b = b if isinstance(b, dict) else {}
        supported = bool(version) and not newer(self.state_from, version)
        times = [t for t in (b.get("times") if isinstance(b.get("times"), list) else [b.get("time")]) if re.fullmatch(r"\d\d:\d\d", str(t))]
        days = [x for x in b["days"] if type(x) is int and 0 <= x <= 6] if isinstance(b.get("days"), list) else []
        out = {"key": self.key, "name": self.name, "found": True, "version": version, "supported": supported, "where": self.where,
               "enabled": supported and b.get("enabled") is True, "times": sorted(times) or [self.time], "days": days or list(range(7)),
               "dest": str(b.get("dest") or ""), "keep": int(_num(b.get("keep"))), "changed": _num(b.get("changed")),
               "last": None, "last_ok": "", "running": False, "error": "", "warn": ""}
        copies = [x for x in _history(d) if x.get("kind") == "copie"] if supported else []
        good = next((x for x in copies if x.get("status") == "ok"), {})
        if copies:
            c = copies[0]
            fresh = time.time() - _num(c.get("ts")) < STALE
            out["last"] = {**{k: str(c.get(k) or "") for k in ("time", "status", "error", "file")}, "size": _num(c.get("size"))}
            out["last_ok"] = str(good.get("time") or "")
            out["running"] = c.get("status") == "running" and fresh
            if c.get("status") == "running" and not fresh:
                out["last"].update(status="error", error="Întreruptă: aplicația sau serverul s-a oprit între timp.")
                out["error"] = out["last"]["error"]
            else:
                out["error"] = self._error([x for x in copies if x.get("status") != "running"], out["running"])
        out["warn"] = self._warn(version, out, good)
        return out

    def _warn(self, version: str, s: dict, good: dict) -> str:
        from .updater import newer
        if not version or newer(self.copies_from, version):
            return (f"Datele {self.name} nu sunt salvate: versiunea instalată ({version or 'necunoscută'}) nu își face singură copia completă, iar "
                    f"panoul nu o mai face. Actualizează aplicația la {self.state_from} sau mai nou, apoi pornește copia din {self.where}.")
        if not s["supported"]:
            return (f"Panoul nu vede copiile {self.name} făcute de versiunea {version} și nu poate anunța un eșec. "
                    f"Actualizează aplicația la {self.state_from} sau mai nou.")
        if not s["enabled"]:
            return f"Datele {self.name} nu sunt salvate automat: copia nu e pornită. O pornești din {self.where}."
        if str(good.get("file") or "").endswith(".json.gz"):       # eSurvey Dosare fără parolă aleasă
            return f"Copiile {self.name} nu sunt criptate și nu cuprind conturile și setările. Alege parola copiilor în {self.where}."
        return ""

    def _error(self, done: list, running: bool) -> str:
        """Motivul ultimului eșec, dacă a rămas eșec: la primele reluări făcute singure de aplicație nu se anunță nimic."""
        if not done or done[0].get("status") != "error":
            return ""
        x = done[0]
        fails = 0
        for y in done:                     # fiecare reluare are linia ei (AI Hub) sau toate stau pe una, numărate în tries (eSurvey Dosare)
            if y.get("status") == "ok":
                break
            fails += max(1, int(_num(y.get("tries"))))
        if x.get("trigger") == self.auto and fails < self.tries and (running or time.time() - _num(x.get("ts")) < self.retry):
            return ""
        return str(x.get("error") or "eroare necunoscută")

    def alert_item(self) -> dict | None:
        """Copia aplicației în forma cerută de alerts_services._backup_items."""
        s = self.read()
        if not s.get("enabled"):
            return None
        changed = datetime.fromtimestamp(s["changed"]).isoformat(timespec="seconds") if s["changed"] else ""
        return {"key": self.key, "name": self.name, "last": (s["last"] or {}).get("time") or None, "running": s["running"], "error": s["error"],
                "job": {"enabled": True, "days": s["days"], "time": s["times"], "changed": changed}, "where": self.where,
                "patience": 10}      # după o repornire a serverului, aplicația recuperează singură ora ratată în câteva minute


# AI Hub reia un eșec de cel mult două ori, din oră în oră; eSurvey Dosare la 15 minute, până reușește
HUB = AppBackup("hub", "eSurvey AI Hub", "0.11.0", "0.11.0", "eSurvey AI Hub → Administrare → Setări → Copie de siguranță",
                "02:30", "programat", 3, 75 * 60)
DOSARE = AppBackup("dosare", "eSurvey Dosare", "1.3.0", "1.3.1", "eSurvey Dosare → Administrare → Copii de siguranță",
                   "20:00", "program", 3, 25 * 60)
ALL = {x.key: x for x in (HUB, DOSARE)}
