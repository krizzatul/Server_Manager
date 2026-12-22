"""Unde stau modelele AI (Ollama) și documentele eSurvey AI Hub: alegerea dosarului și mutarea fișierelor.

Regula de bază: originalele se șterg abia după ce serviciul a pornit și lucrează din dosarul nou. La orice eroare se
revine la dosarul vechi. O copiere întreruptă lasă în dosarul nou fișierul MARKER, ca să poată fi reluată curat.
"""
import json
import os
import re
import shutil
import sqlite3
import threading
import time
from pathlib import Path

import psutil

from . import ai, files, hub, safecopy
from .config import BASE_DIR, IS_WINDOWS

MARKER = ".mutare_server_manager"
RESERVE = 2 * 1024 ** 3            # cât trebuie să rămână liber pe discul nou
MIN_HUB = "0.3.1"                  # prima versiune a Hub-ului care știe de docs_dir
SUGGEST = {"models": r"D:\AI\ollama\models", "docs": r"D:\AI\Documente"}
_lock = threading.Lock()
_state = {"running": False, "what": "", "step": "", "done": 0, "total": 0, "error": "", "msg": ""}


class StorageError(Exception):
    pass


def busy() -> bool:
    return _state["running"]


# ============================================================ starea
def _size(folder: Path, only: tuple = ()) -> int:
    total = 0
    for base in ([folder / o for o in only] if only else [folder]):
        if base.is_file():
            total += base.stat().st_size
        for root, _dirs, names in os.walk(base):
            for n in names:
                try:
                    total += os.stat(os.path.join(root, n), follow_symlinks=False).st_size
                except OSError:
                    pass
    return total


def _free(p: Path):
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return None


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


def _hub_version(d: str) -> str:
    try:
        return (Path(d) / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def status() -> dict:
    from .updater import newer
    m = Path(ai.cfg()["models_dir"])
    out = {"models": {"dir": str(m), "size": _size(m, ("blobs", "manifests")), "free": _free(m), "suggest": SUGGEST["models"]},
           "docs": None, "drives": fixed_drives(), "state": dict(_state)}
    d = hub.find_dir()
    if d:
        r, v = hub.docs_root(d), _hub_version(d)
        out["docs"] = {"dir": str(r), "default": r == Path(d) / "data", "size": _size(r, ("documente", "documente.db")), "free": _free(r),
                       "suggest": SUGGEST["docs"], "why": f"Actualizează întâi eSurvey AI Hub la {MIN_HUB} sau mai nou." if newer(MIN_HUB, v) else ""}
    return out


# ============================================================ alegerea dosarului (doar nume de dosare, doar discuri interne)
def _info(p: Path) -> dict:
    try:
        with os.scandir(p) as it:
            empty = next(it, None) is None
    except OSError:
        return {"empty": False, "denied": True}
    return {"empty": empty, "models": _has_models(p)}


def browse(path: str = "") -> dict:
    """Subdosarele unui dosar. Fără cale: discurile interne. Dosarele de sistem, ale panoului și ale Hub-ului nu apar."""
    drives = fixed_drives()
    if not str(path or "").strip():
        return {"path": "", "parent": None, "dirs": [{"name": d["path"], "path": d["path"], "free": d["free"], "total": d["total"]} for d in drives]}
    p = Path(str(path).strip())
    if not p.is_absolute() or ".." in p.parts or (IS_WINDOWS and p.anchor.upper() not in [d["path"].upper() for d in drives]):
        raise StorageError("Alege un dosar de pe un disc intern al serverului.")
    hidden = [Path(os.path.realpath(x)) for x in (BASE_DIR, *hub.known_dirs(), *(hub.docs_root(h) for h in hub.known_dirs()))]

    def shown(x: Path) -> bool:
        real = Path(os.path.realpath(x))
        if real != x or any(real == h or files._inside(real, h) for h in hidden):      # și legăturile spre alte locuri
            return False
        return not (len(x.parts) == 2 and (x.name.lower() in files.SYSTEM_ROOT_NAMES or x.name.startswith("$")))
    while not p.is_dir() and p.parent != p:                    # calea propusă poate să nu existe încă: urcăm până există
        p = p.parent
    if p.parent != p and not shown(p):
        raise StorageError("Acest dosar nu poate fi ales.")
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
        raise StorageError("Acces interzis la acest dosar.") from None
    dirs.sort(key=lambda d: d["name"].lower())
    return {"path": str(p), "parent": "" if p.parent == p else str(p.parent), "root": p.parent == p, **_info(p), "dirs": dirs[:1000]}


# ============================================================ verificarea dosarului ales
def check_target(text: str, src: Path) -> Path:
    t = str(text or "").strip().strip('"').rstrip("\\/")
    # doar caractere simple: calea ajunge și în fișierul .cmd care pornește Ollama
    if IS_WINDOWS and not re.fullmatch(r"[A-Za-z]:(\\[A-Za-z0-9 ._()\-]{1,80}){1,10}", t):
        raise StorageError("Scrie calea completă a unui dosar de pe server, ex. D:\\AI\\Documente (litere fără diacritice, cifre, spații, . _ -).")
    p = Path(t)
    if not p.is_absolute() or len(p.parts) < 2 or any(x in ("..", ".") or x != x.strip(" ") or x.endswith(".") for x in p.parts[1:]):
        raise StorageError("Dosar invalid. Alege un dosar, nu direct rădăcina discului.")
    if Path(os.path.realpath(p)) != p:
        raise StorageError("Calea trece printr-o legătură (junction) spre alt loc. Scrie direct locul real.")
    if p.parts[1].lower() in files.SYSTEM_ROOT_NAMES:
        raise StorageError("Alege un dosar în afara dosarelor de sistem Windows.")
    if IS_WINDOWS:
        disk = p.anchor.upper()
        if disk not in [d["path"].upper() for d in fixed_drives()]:
            raise StorageError(f"{disk} nu este un disc intern al serverului.")
    if p.exists() and not p.is_dir():
        raise StorageError("La calea aceasta există deja un fișier.")

    def clash(a: Path, b: Path) -> bool:
        a, b = Path(os.path.realpath(a)), Path(os.path.realpath(b))
        return a == b or files._inside(a, b) or files._inside(b, a)
    if Path(os.path.realpath(src)) == p:
        raise StorageError("Acesta este deja dosarul folosit.")
    others = [src, BASE_DIR, Path(ai.cfg()["models_dir"]), Path(ai.cfg()["install_dir"])]
    for h in hub.known_dirs():
        others += [Path(h), hub.docs_root(h)]
    for o in others:
        if clash(p, o):
            raise StorageError(f"Dosarul se suprapune cu {o}. Alege unul separat.")
    return p


def _empty(p: Path) -> bool:
    return not p.exists() or not any(p.iterdir())


def _prepare(p: Path, mark: bool = True):
    """Dosarul nou trebuie să fie gol; resturile unei copieri întrerupte (cu MARKER) se curăță. mark=False la mutarea pe
    același disc: acolo ajung chiar originalele, deci dosarul nu are voie să fie considerat vreodată „rest de șters”."""
    if (p / MARKER).is_file():
        shutil.rmtree(p)
    if not _empty(p):
        raise StorageError(f"Dosarul {p} nu este gol. Alege unul gol sau unul care nu există încă.")
    p.mkdir(parents=True, exist_ok=True)
    if mark:
        (p / MARKER).write_text("Copiere în curs din Server Manager.", encoding="utf-8")


def _space(p: Path, need: int):
    free = _free(p)
    if free is not None and free < need + RESERVE:
        raise StorageError(f"Pe discul ales sunt {free / 1024 ** 3:.1f} GB liberi; trebuie {(need + RESERVE) / 1024 ** 3:.1f} GB.")


def _copy_tree(src: Path, dst: Path, skip=lambda rel: False):
    """Copiază și verifică mărimea fiecărui fișier, cu progresul în _state."""
    for root, _dirs, names in os.walk(src):
        for n in names:
            s = Path(root) / n
            rel = s.relative_to(src)
            if skip(rel):
                continue
            d = dst / rel
            d.parent.mkdir(parents=True, exist_ok=True)
            with open(s, "rb") as fi, open(d, "wb") as fo:
                while b := fi.read(8 * 1024 * 1024):
                    fo.write(b)
                    _state["done"] += len(b)
                fo.flush()
                os.fsync(fo.fileno())
            if d.stat().st_size != s.stat().st_size:
                raise StorageError(f"Copierea fișierului {n} nu s-a făcut complet.")


def _rm(p: Path):
    """Ștergere fără erori: ce nu se poate șterge rămâne pe disc și e doar loc ocupat."""
    if p.is_dir():
        shutil.rmtree(p, ignore_errors=True)
    else:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


def _rmdir_if_empty(p: Path):
    try:
        p.rmdir()
    except OSError:
        pass


# ============================================================ pornire
def _start(what: str, fn, *a):
    with _lock:
        if _state["running"]:
            raise StorageError("O mutare rulează deja.")
        _state.update(running=True, what=what, step="Pregătesc…", done=0, total=0, error="", msg="")

    def run():
        try:
            _state["msg"] = fn(*a)
        except Exception as e:  # noqa: BLE001 — motivul trebuie să ajungă la utilizator
            import logging
            logging.getLogger("servermanager").warning("mutarea (%s) a eșuat: %r", what, e)
            _state["error"] = str(e)[:500] or type(e).__name__
        finally:
            _state.update(running=False, step="")
    threading.Thread(target=run, daemon=True, name="mutare-date").start()


# ============================================================ modelele Ollama
def _has_models(p: Path) -> bool:
    return (p / "manifests").is_dir() and (p / "blobs").is_dir()


def move_models(target: str, adopt: bool = False):
    src = Path(ai.cfg()["models_dir"])
    p = check_target(target, src)
    if ai._install["running"] or any(not x["done"] for x in ai._pulls.values()):
        raise StorageError("Se instalează Ollama sau se descarcă un model; încearcă după ce termină.")
    if adopt:
        if not _has_models(p):
            raise StorageError("În acest dosar nu sunt modele Ollama (lipsesc blobs și manifests).")
    elif _has_models(p) and not (p / MARKER).exists():
        raise StorageError("În acest dosar sunt deja modele Ollama. Bifează „folosește modelele de acolo”, ca să nu fie nimic suprascris.")
    elif not _empty(p) and not (p / MARKER).is_file():
        raise StorageError(f"Dosarul {p} nu este gol. Alege unul gol sau unul care nu există încă.")
    need = 0 if adopt else _size(src, ("blobs", "manifests"))
    same_disk = src.anchor.lower() == p.anchor.lower() and IS_WINDOWS
    if not adopt and not same_disk:
        _space(p, need)
    _start("models", _do_models, src, p, adopt, need, same_disk)


def _names() -> set:
    return {m.get("name") for m in ai.api("/api/tags", timeout=20).get("models") or []}


def _do_models(src: Path, dst: Path, adopt: bool, need: int, same_disk: bool) -> str:
    was = ai.running()
    before = _names() if was else set()
    old_cfg = dict(ai.cfg())
    parts = [] if adopt else [n for n in ("blobs", "manifests") if (src / n).is_dir()]
    moved: list = []

    def use(folder: Path):
        ai._save({**old_cfg, "models_dir": str(folder)})
        if IS_WINDOWS and ai._exe().exists():
            ai.register_task()
        if was:
            ai.start_service()
    _state.update(step="Opresc Ollama…", total=need)
    if was:
        ai.stop_service()
    try:
        if was and ai.running():
            raise StorageError("Ollama nu s-a oprit.")
        if not adopt:
            _prepare(dst, mark=not same_disk)
            _state["step"] = "Mut modelele…" if same_disk else "Copiez modelele…"
            for n in parts:
                if same_disk:
                    os.rename(src / n, dst / n)
                    moved.append(n)
                else:
                    _copy_tree(src / n, dst / n)
        _state["step"] = "Pornesc Ollama din dosarul nou…"
        use(dst)
        if was and not adopt and (lost := before - _names()):
            raise StorageError(f"Ollama nu vede în dosarul nou: {', '.join(sorted(map(str, lost)))[:200]}")
    except Exception:
        _state["step"] = "Revin la dosarul vechi…"
        if was:
            ai.stop_service()
        for n in moved:
            os.rename(dst / n, src / n)
        use(src)
        if not adopt and (dst / MARKER).exists():
            _rm(dst)
        _rmdir_if_empty(dst)
        raise
    if not adopt:
        _state["step"] = "Șterg copia veche…"
        for n in parts:
            _rm(src / n)
        _rmdir_if_empty(src)
        _rm(dst / MARKER)
    return f"Modelele sunt acum în {dst}." + (f" Cele din {src} au rămas pe disc." if adopt and _has_models(src) else "")


# ============================================================ documentele AI Hub
def move_docs(target: str):
    from .updater import newer
    d = hub.find_dir()
    if not d:
        raise StorageError("eSurvey AI Hub nu e instalat.")
    if newer(MIN_HUB, _hub_version(d)):
        raise StorageError(f"Actualizează întâi eSurvey AI Hub la {MIN_HUB} sau mai nou.")
    if hub.busy():
        raise StorageError("eSurvey AI Hub se instalează, se actualizează sau se restaurează; încearcă după ce termină.")
    src = hub.docs_root(d)
    data = Path(d) / "data"
    # revenirea la dosarul implicit (data) e permisă; orice alt loc trece prin verificări
    p = data if str(target or "").strip() == "" else check_target(target, src)
    if p == src:
        raise StorageError("Acesta este deja dosarul folosit.")
    if p != data and not _empty(p) and not (p / MARKER).is_file():
        raise StorageError(f"Dosarul {p} nu este gol. Alege unul gol sau unul care nu există încă.")
    need = _size(src, ("documente", "documente.db"))
    _space(p, need)
    try:
        safecopy._begin("mutarea documentelor")      # nu în același timp cu o copie sau o restaurare
    except safecopy.SafeError as e:
        raise StorageError(str(e))

    def run():
        try:
            return _do_docs(Path(d), src, p, need)
        finally:
            safecopy._end()
    try:
        _start("docs", run)
    except StorageError:
        safecopy._end()
        raise


def _set_docs_dir(data: Path, value: str):
    f = data / "config.json"
    conf = json.loads(f.read_text(encoding="utf-8-sig"))
    conf["docs_dir"] = value
    safecopy._write(f, json.dumps(conf, ensure_ascii=False, indent=2).encode())


def _copy_db(src: Path, dst: Path):
    """Prin SQLite, nu ca fișier: dacă Hub-ul a fost oprit în mijlocul unei scrieri, baza copiată rămâne coerentă."""
    a, b = sqlite3.connect(src, timeout=60), sqlite3.connect(dst)
    try:
        a.backup(b)
        if b.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise StorageError("Baza documentelor nu a trecut verificarea după copiere.")
    finally:
        b.close()
        a.close()


def _wait_hub(data: Path, root: Path, since: float, sec: int = 120):
    """Hub-ul a pornit și a confirmat că poate citi și scrie în dosarul ales."""
    end = time.time() + sec
    st: dict = {}
    while time.time() < end:
        try:
            st = json.loads((data / "stare_documente.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            st = {}
        if st.get("time", 0) >= since and st.get("dir") == str(root):
            if not st.get("ok"):
                raise StorageError(f"Hub-ul nu poate folosi dosarul: {st.get('error')}")
            if hub.overview().get("running"):
                return
        time.sleep(1)
    raise StorageError("eSurvey AI Hub nu a pornit din dosarul nou în 2 minute.")


def _do_docs(home: Path, src: Path, dst: Path, need: int) -> str:
    data = home / "data"
    own = dst != data                                 # dosar propriu, nu data\ (unde stau și celelalte date ale Hub-ului)
    names = ("documente", "documente.db", *("documente.db" + s for s in safecopy._DB_SIDE))
    _state.update(step="Opresc eSurvey AI Hub…", total=need)
    hub._watch["paused"] = True
    try:
        safecopy._hub_task("Stop")
        try:
            try:
                safecopy._hub_wait_stopped()
            except safecopy.SafeError:
                raise StorageError("eSurvey AI Hub nu s-a oprit; nu am schimbat nimic.") from None
            if own:
                _prepare(dst)
                if IS_WINDOWS:                        # doar SYSTEM, Administratorii și serviciul Hub-ului (LOCAL SERVICE)
                    from .hardening import ADMINS, SYSTEM, _icacls
                    _icacls(str(dst), "/inheritance:r", "/grant:r", f"{SYSTEM}:(OI)(CI)F", f"{ADMINS}:(OI)(CI)F", "*S-1-5-19:(OI)(CI)M", "/C", "/Q")
            else:
                for n in names:                       # resturi vechi din data\, de dinaintea primei mutări
                    _rm(dst / n)
            _state["step"] = "Copiez documentele…"
            if (src / "documente").is_dir():
                _copy_tree(src / "documente", dst / "documente", skip=lambda rel: rel.parts[0] == "_primire")
            if (src / "documente.db").is_file():
                _copy_db(src / "documente.db", dst / "documente.db")
            _set_docs_dir(data, str(dst) if own else "")
        except Exception:
            safecopy._hub_task("Start")
            if own and (dst / MARKER).exists():
                _rm(dst)
            raise
        _state["step"] = "Pornesc Hub-ul din dosarul nou…"
        t0 = time.time()
        try:
            safecopy._hub_task("Start")
            _wait_hub(data, dst, t0)
        except Exception:
            _state["step"] = "Revin la dosarul vechi…"
            safecopy._hub_task("Stop")
            safecopy._hub_wait_stopped()
            _set_docs_dir(data, "" if src == data else str(src))
            safecopy._hub_task("Start")
            if own:
                _rm(dst)
            raise
        _state["step"] = "Șterg copia veche…"
        for n in names:
            _rm(src / n)
        _rm(dst / MARKER)
        if src != data:
            _rm(src / "inainte_de_restaurare")
            _rmdir_if_empty(src)
        return f"Documentele sunt acum în {dst}."
    finally:
        hub._watch["paused"] = False
