"""Alegerea unui dosar de pe server, din orice fereastră a panoului (butonul „Răsfoiește…”). Întoarce doar nume de dosare.

scope „disks”: discurile interne; „roots”: doar locurile permise în Fișiere (acolo cer și funcțiile care primesc calea:
backup, copia setărilor, partajări). write=True ascunde dosarele în care panoul oricum refuză să scrie.
"""
import os
import shutil
from pathlib import Path

import psutil

from . import files, hub
from .config import BASE_DIR, IS_WINDOWS


class FolderError(Exception):
    pass


def fixed_drives() -> list[dict]:
    out = []
    for p in psutil.disk_partitions(all=False):
        if IS_WINDOWS and "fixed" not in p.opts:
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        out.append({"path": p.mountpoint, "free": u.free, "total": u.total})
    return out


def _tops(scope: str) -> list[dict]:
    if scope != "roots":
        return fixed_drives()
    out = []
    for r in files.allowed_roots():
        try:
            u = shutil.disk_usage(r)
            out.append({"path": r, "free": u.free, "total": u.total})
        except OSError:
            continue                      # disc scos sau NAS oprit
    return out


def has_models(p: Path) -> bool:
    return (p / "manifests").is_dir() and (p / "blobs").is_dir()


def _info(p: Path) -> dict:
    try:
        with os.scandir(p) as it:
            empty = next(it, None) is None
    except OSError:
        return {"empty": False, "denied": True}
    return {"empty": empty, "models": has_models(p)}


def browse(path: str = "", scope: str = "disks", write: bool = False) -> dict:
    """Subdosarele unui dosar; fără cale, punctele de pornire."""
    tops = _tops(scope)
    path = str(path or "").strip()
    if not path:
        return {"path": "", "parent": None, "dirs": [{"name": d["path"], **d} for d in tops]}
    p = Path(path)
    real_tops = [Path(os.path.realpath(d["path"])) for d in tops]
    if not p.is_absolute() or ".." in p.parts:
        raise FolderError("Scrie calea completă a dosarului.")
    while not p.is_dir() and p.parent != p:                    # calea scrisă poate să nu existe încă: urcăm până există
        p = p.parent
    p = Path(os.path.realpath(p))
    if not any(p == t or files._inside(p, t) for t in real_tops):
        raise FolderError("Dosarul nu este într-un loc permis." if scope == "roots" else "Dosarul nu este pe un disc intern al serverului.")
    secret = [Path(os.path.realpath(x)) for x in files.secret_dirs()]
    if write:
        secret += [Path(os.path.realpath(x)) for x in (BASE_DIR, *hub.known_dirs(), *files._app_dirs())]

    def shown(x: Path) -> bool:
        real = Path(os.path.realpath(x))
        if real != x or any(real == h or files._inside(real, h) for h in secret):      # și legăturile spre alte locuri
            return False
        if x.parent != Path(x.anchor):
            return True
        if write and files._system_area(real):
            return False
        return not x.name.startswith("$") and not (write and x.name.lower() in files.SYSTEM_ROOT_NAMES)
    if p.parent != p and not shown(p):
        raise FolderError("Acest dosar nu poate fi ales.")
    dirs = []
    try:
        with os.scandir(p) as it:
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False) and not files._attrs(e.stat(follow_symlinks=False)) & (files._HIDDEN | files._SYSTEM) \
                            and shown(p / e.name):
                        dirs.append({"name": e.name, "path": str(p / e.name), **_info(p / e.name)})
                except OSError:
                    continue
    except OSError:
        raise FolderError("Acces interzis la acest dosar.") from None
    dirs.sort(key=lambda d: d["name"].lower())
    top = p in real_tops
    return {"path": str(p), "parent": "" if top or p.parent == p else str(p.parent), "root": p.parent == p, **_info(p), "dirs": dirs[:1000],
            "more": max(0, len(dirs) - 1000)}
