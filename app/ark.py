"""Integrare cu ARK Server Manager (ICE_ARK_Manager, Node.js) care rulează pe același server.

Server Manager NU controlează serverele ARK (asta face ARK Manager, care le oprește corect cu SaveWorld/DoExit).
Aici doar citim configurația lui (fără parole sau webhook-uri) și starea proceselor, și deschidem panoul lui.
"""
import json
import os
import threading
import time
from pathlib import Path

import psutil

from .config import CONFIG, IS_WINDOWS, save_config

CANDIDATES = [r"C:\ArkManager\panel", r"C:\ArkManager\ark-manager", r"C:\ArkManager\manager", r"D:\ArkManager\panel",
              r"C:\ICE_ARK_Manager", r"D:\ICE_ARK_Manager"]
TASK = "ARK Ascended Manager"


class ArkError(Exception):
    pass


def _valid(d) -> bool:
    return bool(d) and (Path(d) / "src" / "index.js").exists() and (Path(d) / "package.json").exists()


_detect_cache = {"t": 0, "dir": None}


def find_dir() -> str | None:
    saved = CONFIG.get("ark", {}).get("dir")
    if _valid(saved):
        return saved
    if time.time() - _detect_cache["t"] < 300:
        return _detect_cache["dir"]
    found = None
    # 1) procesul Node care rulează src\index.js
    for p in _procs_named(("node",)):
        info = _details(p, ("cmdline", "cwd"))
        if info and any("index.js" in (a or "") for a in info.get("cmdline") or []) and _valid(info.get("cwd")):
            found = info["cwd"]
            break
    # 2) sarcina Windows a managerului ARK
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
    _detect_cache.update(t=time.time(), dir=found)
    return found


def _procs_named(prefixes: tuple) -> list:
    """Doar numele proceselor (sigur și rapid); detaliile le citim apoi numai pentru cele care ne interesează.
    Citirea dosarului de lucru/liniei de comandă pentru TOATE procesele poate bloca sau prăbuși procesul pe Windows."""
    out = []
    for p in psutil.process_iter(["name"]):
        n = (p.info.get("name") or "").lower()
        if n.startswith(prefixes):
            out.append(p)
    return out


def _details(p, attrs: tuple) -> dict | None:
    try:
        return p.as_dict(attrs=list(attrs))
    except (psutil.Error, OSError):
        return None


def set_dir(d: str):
    d = (d or "").strip().strip('"')
    if d and not _valid(d):
        raise ArkError("În acest dosar nu am găsit ARK Server Manager (lipsesc src\\index.js / package.json).")
    CONFIG["ark"] = {"dir": d}
    save_config(CONFIG)
    _detect_cache["t"] = 0
    _ov_cache["v"] = None


def _version(d: Path) -> str:
    try:
        v = (d / "version.txt").read_text(encoding="utf-8").strip()
        if v.startswith("$Format"):
            return ""
        parts = v.split("|")
        return f"{parts[0][:7]} ({parts[1][:10]})" if len(parts) >= 2 else v[:20]
    except OSError:
        return ""


_ov_lock = threading.Lock()
_ov_cache = {"t": 0.0, "v": None}


def overview(proc_stats: dict[int, dict]) -> dict:
    with _ov_lock:
        if _ov_cache["v"] is not None and time.time() - _ov_cache["t"] < 3:
            return _ov_cache["v"]
        v = _overview(proc_stats)
        _ov_cache.update(t=time.time(), v=v)
        return v


def _overview(proc_stats: dict[int, dict]) -> dict:
    d = find_dir()
    if not d:
        return {"found": False}
    root = Path(d)
    try:
        cfg = json.loads((root / "data" / "config.json").read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        cfg = {}
    panel = cfg.get("panel", {})
    clusters = cfg.get("clusters", {})

    # managerul (Node) rulează?
    manager = None
    exes = {}
    for p in _procs_named(("node", "arkascendedserver", "arkascendedserv")):
        name = (p.info.get("name") or "").lower()
        if name.startswith("node"):
            i = _details(p, ("pid", "cmdline", "cwd", "create_time"))
            if i and any("index.js" in (a or "") for a in i.get("cmdline") or []) and i.get("cwd") \
                    and os.path.normcase(i["cwd"]) == os.path.normcase(str(root)):
                manager = {"pid": i["pid"], "started": i["create_time"], "service": "--service" in (i.get("cmdline") or [])}
        else:
            i = _details(p, ("pid", "exe", "create_time"))
            if i and i.get("exe"):
                exes[os.path.normcase(i["exe"])] = i

    servers = []
    for s in cfg.get("servers", []):
        exe = os.path.normcase(str(Path(s.get("installDir", "")) / "ShooterGame" / "Binaries" / "Win64" / "ArkAscendedServer.exe"))
        pr = exes.get(exe)
        st = proc_stats.get(pr["pid"], {}) if pr else {}
        servers.append({   # doar câmpuri inofensive: fără parole de admin/server, fără webhook-uri
            "id": s.get("id"), "name": s.get("name"), "session": s.get("sessionName"), "map": s.get("map"),
            "cluster": (clusters.get(s.get("clusterId") or "", {}) or {}).get("name", ""), "port": s.get("port"),
            "max_players": s.get("maxPlayers"), "mods": len(s.get("mods") or []),
            "running": bool(pr), "pid": pr["pid"] if pr else None, "started": pr["create_time"] if pr else None,
            "cpu": st.get("cpu", 0.0), "mem": st.get("mem", 0),
        })
    return {
        "found": True, "dir": str(root), "version": _version(root),
        "manager": manager, "panel": {"port": panel.get("port", 8080), "https": bool(panel.get("https")),
                                      "lan": panel.get("host", "0.0.0.0") != "127.0.0.1"},
        "servers": servers, "running": sum(1 for s in servers if s["running"]),
    }


def panel_port() -> int | None:
    d = find_dir()
    if not d:
        return None
    try:
        return int(json.loads((Path(d) / "data" / "config.json").read_text(encoding="utf-8-sig")).get("panel", {}).get("port", 8080))
    except (OSError, ValueError, json.JSONDecodeError):
        return 8080
