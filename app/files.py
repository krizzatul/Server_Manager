"""Manager de fișiere limitat la dosarele permise din config (file_roots)."""
import os
import shutil
from datetime import datetime
from pathlib import Path

from .config import CONFIG


class FileError(Exception):
    pass


def allowed_roots() -> list[str]:
    """Dosarele din config + dosarul site-ului web (ca să poată fi editat din panou)."""
    from .website import root_dir
    out = list(CONFIG["file_roots"])
    site = str(root_dir())
    if Path(site).exists() and not any(_inside(Path(os.path.realpath(site)), Path(os.path.realpath(r))) for r in out):
        out.append(site)
    return out


def _inside(p: Path, root: Path) -> bool:
    try:
        p.relative_to(root)
        return True
    except ValueError:
        return False


def roots() -> list[dict]:
    out = []
    for r in allowed_roots():
        p = Path(r)
        if p.exists():
            try:
                u = shutil.disk_usage(p)
                out.append({"path": str(p), "total": u.total, "free": u.free})
            except OSError:
                out.append({"path": str(p), "total": 0, "free": 0})
    return out


def safe_path(p: str) -> Path:
    if not p:
        raise FileError("Cale lipsă")
    path = Path(os.path.realpath(p))
    for r in allowed_roots():
        if _inside(path, Path(os.path.realpath(r))):
            return path
    raise FileError("Calea nu este într-un dosar permis.")


# Elemente de sistem care nu pot fi șterse sau redenumite din panou
SYSTEM_ROOT_NAMES = {"windows", "program files", "program files (x86)", "programdata", "users", "$recycle.bin",
                     "system volume information", "recovery", "boot", "bootmgr", "efi", "documents and settings",
                     "pagefile.sys", "hiberfil.sys", "swapfile.sys", "dumpstack.log.tmp", "$windows.~bt", "$windows.~ws",
                     "$winreagent", "config.msi", "msocache", "perflogs"}
_HIDDEN, _SYSTEM = 0x2, 0x4


def _attrs(st) -> int:
    return getattr(st, "st_file_attributes", 0) or 0


def is_protected(p: Path, st=None) -> str:
    """Întoarce motivul pentru care elementul e protejat sau '' dacă se poate modifica."""
    from .config import BASE_DIR
    rp = Path(os.path.realpath(p))
    name = rp.name.lower()
    if rp.parent == Path(rp.anchor) and (name in SYSTEM_ROOT_NAMES or name.startswith("$")):
        return "element de sistem Windows"
    try:
        st = st or os.stat(rp, follow_symlinks=False)
        if _attrs(st) & _SYSTEM:
            return "fișier/dosar de sistem"
    except OSError:
        pass
    base = Path(os.path.realpath(BASE_DIR))
    if rp == base or _inside(base, rp) or (_inside(rp, base) and rp.name in ("app", "data", "static", ".venv", "caddy")):
        return "folosit de Server Manager"
    return ""


def list_dir(p: str) -> dict:
    path = safe_path(p)
    if not path.is_dir():
        raise FileError("Nu este un dosar.")
    items = []
    try:
        it = list(os.scandir(path))
    except PermissionError:
        raise FileError("Acces interzis la acest dosar.")
    for e in it:
        try:
            st = e.stat(follow_symlinks=False)
            is_dir = e.is_dir(follow_symlinks=False)
            a = _attrs(st)
            items.append({
                "name": e.name,
                "dir": is_dir,
                "size": 0 if is_dir else st.st_size,
                "modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="minutes"),
                "hidden": bool(a & (_HIDDEN | _SYSTEM)) or e.name.startswith("$"),
                "protected": is_protected(Path(e.path), st),
            })
        except OSError:
            items.append({"name": e.name, "dir": False, "size": 0, "modified": "", "error": True})
    items.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    parent = None
    try:
        parent_path = safe_path(str(path.parent))
        if parent_path != path:
            parent = str(parent_path)
    except FileError:
        pass
    return {"path": str(path), "parent": parent, "items": items}


def _child(folder: str, name: str) -> Path:
    if not name or name in (".", "..") or any(c in name for c in '\\/:*?"<>|'):
        raise FileError("Nume invalid.")
    return safe_path(str(Path(folder) / name))


def make_dir(folder: str, name: str):
    p = _child(folder, name)
    p.mkdir(exist_ok=False)
    return p


def rename(path: str, new_name: str):
    src = safe_path(path)
    if why := is_protected(src):
        raise FileError(f"Nu se poate redenumi: {why}.")
    dst = _child(str(src.parent), new_name)
    if dst.exists():
        raise FileError("Există deja un element cu acest nume.")
    src.rename(dst)
    return dst


def delete(path: str):
    p = safe_path(path)
    if any(Path(os.path.realpath(r)) == p for r in allowed_roots()):
        raise FileError("Nu poți șterge un dosar rădăcină.")
    if why := is_protected(p):
        raise FileError(f"Nu se poate șterge: {why}.")
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    else:
        p.unlink()


def upload_target(folder: str, filename: str) -> Path:
    name = Path(filename).name
    p = _child(folder, name)
    if p.exists():
        stem, suf = p.stem, p.suffix
        i = 1
        while p.exists():
            p = p.with_name(f"{stem} ({i}){suf}")
            i += 1
    return p


TEXT_EXT = {".html", ".htm", ".css", ".js", ".json", ".txt", ".md", ".xml", ".csv", ".ini", ".cfg", ".conf", ".log",
            ".ps1", ".bat", ".cmd", ".py", ".lsp", ".svg", ".yml", ".yaml", ""}


def read_text(path: str) -> dict:
    p = safe_path(path)
    if not p.is_file():
        raise FileError("Nu este un fișier.")
    if p.suffix.lower() not in TEXT_EXT and p.name != "Caddyfile":
        raise FileError("Doar fișierele text pot fi editate.")
    if p.stat().st_size > 2 * 1024 * 1024:
        raise FileError("Fișier prea mare pentru editor (max 2 MB).")
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "cp1250", "latin-1"):
        try:
            return {"path": str(p), "text": raw.decode(enc), "encoding": "utf-8" if enc == "utf-8-sig" else enc,
                    "bom": raw.startswith(b"\xef\xbb\xbf"), "modified": p.stat().st_mtime}
        except UnicodeDecodeError:
            continue
    raise FileError("Codificare necunoscută.")


def write_text(path: str, text: str, encoding: str = "utf-8", bom: bool = False, expected_mtime: float | None = None):
    p = safe_path(path)
    if not p.is_file():
        raise FileError("Nu este un fișier.")
    if expected_mtime and abs(p.stat().st_mtime - expected_mtime) > 0.001:
        raise FileError("Fișierul a fost modificat între timp de altcineva. Redeschide-l.")
    if encoding not in ("utf-8", "cp1250", "latin-1"):
        encoding = "utf-8"
    data = text.encode(encoding)
    if bom and encoding == "utf-8":
        data = b"\xef\xbb\xbf" + data
    tmp = p.with_name(p.name + ".sm-tmp")
    tmp.write_bytes(data)
    os.replace(tmp, p)
    return p.stat().st_mtime
