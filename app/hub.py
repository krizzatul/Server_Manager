"""Integrare cu eSurvey AI Hub, aplicația AI a firmei care rulează pe același server.

Server Manager NU administrează conturile sau conversațiile Hub-ului (au conturi proprii, separate de ale panoului).
Aici doar găsim dosarul lui, citim portul din data\\config.json (fără secrete), verificăm dacă răspunde și
deschidem Hub-ul într-un tab nou.
"""
import json
import ssl
import time
import urllib.request
from pathlib import Path

import psutil

from .config import CONFIG, IS_WINDOWS, save_config

CANDIDATES = [r"C:\eSurveyAIHub", r"D:\eSurveyAIHub", r"C:\ESRV-AI-HUB", r"D:\ESRV-AI-HUB"]
TASK = "eSurveyAIHub"
DEFAULT_PORT = 8444


class HubError(Exception):
    pass


def _valid(d) -> bool:
    return bool(d) and (Path(d) / "app" / "main.py").exists() and (Path(d) / "VERSION").exists() \
        and "eSurvey AI Hub" in (Path(d) / "app" / "main.py").read_text(encoding="utf-8", errors="ignore")[:400]


_detect = {"t": 0.0, "dir": None}


def find_dir() -> str | None:
    saved = CONFIG.get("hub", {}).get("dir")
    if _valid(saved):
        return saved
    if time.time() - _detect["t"] < 300:
        return _detect["dir"]
    found = None
    # 1) procesul Python care rulează „-m app.main” dintr-un dosar al Hub-ului
    for p in psutil.process_iter(["name"]):
        try:
            if not (p.info["name"] or "").lower().startswith("python"):
                continue
            cmd = " ".join(p.cmdline())
            if "app.main" in cmd and _valid(p.cwd()):
                found = p.cwd()
                break
        except (psutil.Error, OSError):
            continue
    # 2) sarcina Windows a Hub-ului
    if not found and IS_WINDOWS:
        try:
            from .winops import ps
            wd = ps("$t = Get-ScheduledTask -TaskName $env:SM_T -ErrorAction SilentlyContinue; if ($t) { [string]$t.Actions[0].WorkingDirectory }",
                    {"T": TASK}, timeout=30)
            if isinstance(wd, str) and _valid(wd.strip()):
                found = wd.strip()
        except Exception:
            pass
    # 3) locuri obișnuite
    if not found:
        found = next((c for c in CANDIDATES if _valid(c)), None)
    _detect.update(t=time.time(), dir=found)
    return found


def known_dirs() -> list:
    """Dosarele Hub-ului cunoscute acum, fără căutări lente (pentru protecția din Fișiere)."""
    out = []
    for d in [CONFIG.get("hub", {}).get("dir"), _detect.get("dir"), *CANDIDATES]:
        if d and Path(d).exists() and d not in out:
            out.append(d)
    return out


def set_dir(d: str):
    d = (d or "").strip().strip('"')
    if d and not _valid(d):
        raise HubError("În acest dosar nu am găsit eSurvey AI Hub (lipsesc app\\main.py / VERSION).")
    CONFIG["hub"] = {"dir": d}
    save_config(CONFIG)
    _detect["t"] = 0


def _cfg(d: str) -> dict:
    try:
        c = json.loads((Path(d) / "data" / "config.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        c = {}
    return {"port": int(c.get("port") or DEFAULT_PORT), "https": c.get("tls", True) is not False}


def _health(port: int, https: bool) -> dict | None:
    """Întrebăm Hub-ul local (127.0.0.1) dacă răspunde. Certificatul lui e autosemnat, deci nu-l verificăm:
    cererea nu iese de pe server și nu trimite nimic secret."""
    url = f"{'https' if https else 'http'}://127.0.0.1:{port}/api/health"
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        with urllib.request.urlopen(url, timeout=3, context=ctx if https else None) as r:  # noqa: S310 — adresă locală fixă
            d = json.loads(r.read(4096))
            return d if d.get("app") == "eSurvey AI Hub" else None
    except Exception:
        return None


def overview() -> dict:
    d = find_dir()
    if not d:
        return {"found": False}
    c = _cfg(d)
    h = _health(c["port"], c["https"])
    try:
        ver = (Path(d) / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        ver = ""
    return {"found": True, "dir": d, "port": c["port"], "https": c["https"], "running": bool(h),
            "version": (h or {}).get("version") or ver}
