"""Autentificările greșite din AI Hub și Dosare, pentru blocarea automată din firewall.

Cele două aplicații își scriu fiecare încercare în data\\audit.log (câte un rând JSON: time, user, ip, action, detail, ok).
Panoul doar citește jurnalul; aplicațiile nu au nevoie de nicio modificare. Rândurile sunt scrise de un cont cu drepturi
reduse, așa că aici se ia din ele numai adresa IP (verificată) și ora; restul nu ajunge nicăieri.
"""
import ipaddress
import json
from datetime import datetime, timedelta
from pathlib import Path

from . import dosare, hub

TAIL = 4 * 1024 * 1024          # cât se citește de la capătul jurnalului
APPS = (("AI Hub", lambda: hub.find_dir()), ("Dosare", lambda: dosare.APP.find_dir()))


def _tail(p: Path) -> list[str]:
    with open(p, "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - TAIL))
        rows = f.read(TAIL).decode("utf-8", errors="replace").split("\n")
    return rows[1:] if size > TAIL else rows          # primul rând poate fi tăiat


def read_log(p: Path, window_min: int, now: datetime | None = None) -> dict[str, int]:
    """Câte autentificări greșite are fiecare IP în ultimele window_min minute. O autentificare reușită o ia de la zero,
    ca în aplicație. „Cont blocat temporar” nu se numără: îl primește și cine scrie parola corectă."""
    now = now or datetime.now()
    since = now - timedelta(minutes=window_min)
    try:
        if datetime.fromtimestamp(p.stat().st_mtime) < since:
            return {}
        rows = _tail(p)
    except FileNotFoundError:                          # nu s-a autentificat încă nimeni
        return {}
    out: dict[str, int] = {}
    for row in rows:
        try:
            e = json.loads(row)
            if e["action"] != "login" or not since <= datetime.fromisoformat(e["time"]) <= now + timedelta(minutes=1):
                continue
            ip = str(ipaddress.ip_address(e["ip"]))
            ok, detail = e["ok"], str(e.get("detail", ""))
        except (ValueError, TypeError, KeyError, RecursionError):
            continue
        if ok is True:
            out.pop(ip, None)
        elif not detail.startswith("cont blocat"):
            out[ip] = out.get(ip, 0) + 1
    return out


def failures(window_min: int) -> tuple[dict[str, dict[str, int]], list[dict]]:
    """({aplicație: {ip: câte}}, [{name, error}]) pentru aplicațiile instalate pe server."""
    counts, sources = {}, []
    for name, find in APPS:
        try:
            d = find()
            if not d:
                continue
            counts[name] = read_log(Path(d) / "data" / "audit.log", window_min)
            sources.append({"name": name, "error": None})
        except Exception as e:  # noqa: BLE001 — o aplicație cu probleme nu oprește blocarea pentru restul
            sources.append({"name": name, "error": str(e)[:200]})
    return counts, sources
