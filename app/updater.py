"""Actualizarea managerului: din GitHub (repository privat, cu token) sau dintr-o arhivă .zip încărcată în panou.

Pași: descarcă → verifică arhiva → salvează versiunea curentă → instalează fișierele noi → dependențe →
repornește prin sarcina „ServerManager-Restart” (tools/restart.ps1), care revine automat la versiunea
veche dacă cea nouă nu pornește în 60 de secunde.
"""
import io
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from . import vercode
from .config import BASE_DIR, CONFIG, DATA_DIR, IS_WINDOWS, read_json, save_config, write_json

UPDATES_DIR = BASE_DIR / "updates"
PENDING_FILE = DATA_DIR / "update_pending.json"
RESULT_FILE = DATA_DIR / "update_result.json"
RESTART_TASK = "ServerManager-Restart"
# Ce se înlocuiește la actualizare (dosarele se oglindesc, fișierele se suprascriu)
MANAGED_DIRS = ["app", "static", "tools"]
MANAGED_FILES = ["VERSION", "CHANGELOG.md", "README.md", "requirements.txt", "requirements.lock", "configurare.py",
                 "instalare.ps1", "instalare-site.ps1", "dezinstalare.ps1", ".gitignore"]
# Ce NU se atinge niciodată: data, .venv, caddy, site (conținutul site-ului e al tău), updates
MAX_ZIP = 100 * 1024 * 1024
MAX_UNZIPPED = 300 * 1024 * 1024     # împotriva arhivelor „bombă” (mici, dar uriașe după dezarhivare)
MAX_ENTRIES = 5000
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class UpdateError(Exception):
    pass


# ============================================================ versiune
def current_version() -> str:
    try:
        return (BASE_DIR / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "0"


def _vt(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4]) or (0,)


def newer(a: str, b: str) -> bool:
    return _vt(a) > _vt(b)


# ============================================================ configurare sursă
def cfg() -> dict:
    c = {"repo": "", "branch": "main", "token": "", "auto_check": True, "need_code": True}
    c.update(CONFIG.get("update", {}))
    return c


def public_cfg() -> dict:
    c = cfg()
    return {"repo": c["repo"], "branch": c["branch"], "has_token": bool(c["token"]), "auto_check": c["auto_check"],
            "need_code": c["need_code"]}


def save_cfg(d: dict) -> dict:
    c = cfg()
    repo = str(d.get("repo", c["repo"])).strip().removeprefix("https://github.com/").removesuffix(".git").strip("/")
    if repo and not _REPO_RE.match(repo):
        raise UpdateError("Repository invalid — scrie-l ca proprietar/nume (ex: igm/esurvey-server-manager).")
    branch = str(d.get("branch", c["branch"])).strip() or "main"
    if not re.match(r"^[A-Za-z0-9._/-]{1,100}$", branch):
        raise UpdateError("Ramură invalidă.")
    c.update(repo=repo, branch=branch, auto_check=bool(d.get("auto_check", c["auto_check"])),
             need_code=bool(d.get("need_code", c["need_code"])))
    tok = d.get("token")
    if tok is not None and str(tok).strip() != "":
        c["token"] = str(tok).strip()
    if d.get("clear_token"):
        c["token"] = ""
    CONFIG["update"] = c
    save_config(CONFIG)
    _state["checked"] = None
    return public_cfg()


# ============================================================ GitHub
def _gh(path: str, accept="application/vnd.github+json", timeout=30) -> bytes:
    c = cfg()
    if not c["repo"]:
        raise UpdateError("Nu este setat repository-ul GitHub (Setări → Actualizări).")
    req = urllib.request.Request(f"https://api.github.com/repos/{c['repo']}/{path}",
                                 headers={"Accept": accept, "User-Agent": "ServerManager-updater",
                                          "X-GitHub-Api-Version": "2022-11-28"})
    if c["token"]:
        req.add_header("Authorization", f"Bearer {c['token']}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(MAX_ZIP + 1)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429) and e.headers.get("X-RateLimit-Remaining") == "0":
            raise UpdateError("GitHub limitează temporar cererile fără token. Setează tokenul sau încearcă peste o oră.")
        if e.code in (401, 403):
            raise UpdateError("GitHub a refuzat accesul — verifică tokenul (să aibă drept de citire pe repository).")
        if e.code == 404:
            raise UpdateError("Repository-ul sau fișierul nu a fost găsit (sau tokenul nu are acces la el).")
        raise UpdateError(f"GitHub a răspuns cu eroarea {e.code}.")
    except urllib.error.URLError as e:
        raise UpdateError(f"Nu mă pot conecta la GitHub: {e.reason}")
    if len(data) > MAX_ZIP:
        raise UpdateError("Arhiva descărcată e prea mare.")
    return data


_state = {"checked": None, "available": None, "changelog": "", "error": None, "busy": False, "step": "", "sha": ""}


def check(force=False) -> dict:
    if not force and _state["checked"] and time.time() - _state["checked"] < 600:
        return status()
    br = cfg()["branch"]
    try:
        # fixăm commit-ul văzut acum: actualizarea descarcă exact acest commit, nu ce apare între timp pe ramură
        sha = json.loads(_gh(f"commits/{urllib.parse.quote(br, safe='')}").decode()).get("sha", "")
        if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
            raise UpdateError("GitHub nu a returnat commit-ul ramurii.")
        remote = _gh(f"contents/VERSION?ref={sha}", "application/vnd.github.raw").decode().strip()
        try:
            log = _gh(f"contents/CHANGELOG.md?ref={sha}", "application/vnd.github.raw").decode()
        except UpdateError:
            log = ""
        _state.update(checked=time.time(), available=remote, changelog=log[:20000], error=None, sha=sha)
    except UpdateError as e:
        _state.update(checked=time.time(), error=str(e))
    return status()


def status() -> dict:
    cur = current_version()
    av = _state["available"]
    res = read_json(RESULT_FILE, None)
    return {
        "current": cur, "available": av, "update": bool(av and newer(av, cur)),
        "changelog": _changes_since(_state["changelog"], cur) if av else "",
        "checked": datetime.fromtimestamp(_state["checked"]).isoformat(timespec="seconds") if _state["checked"] else None,
        "error": _state["error"], "busy": _state["busy"], "step": _state["step"],
        "source": public_cfg(), "last_result": res, "backups": backups(), "windows": IS_WINDOWS,
    }


def _changes_since(log: str, cur: str) -> str:
    """Din CHANGELOG.md păstrează doar secțiunile versiunilor mai noi decât cea instalată."""
    out, keep = [], False
    for line in log.splitlines():
        m = re.match(r"^##\s*\[?v?([\d.]+)", line)
        if m:
            keep = newer(m.group(1), cur)
        if keep:
            out.append(line)
    return "\n".join(out).strip()


def download_github() -> bytes:
    """Descarcă exact commit-ul verificat (și afișat cu noutățile lui), apoi confirmă versiunea din arhivă."""
    sha = _state.get("sha") or ""
    if not sha:
        check(force=True)
        sha = _state.get("sha") or ""
    if not sha:
        raise UpdateError(_state.get("error") or "Nu am putut verifica versiunea de pe GitHub.")
    data = _gh(f"zipball/{sha}", timeout=120)
    _, _, version = _inspect(data)
    if _state.get("available") and version != _state["available"]:
        raise UpdateError("Arhiva descărcată nu corespunde versiunii verificate. Reverifică actualizările.")
    return data


# ============================================================ aplicare
def _inspect(data: bytes) -> tuple[zipfile.ZipFile, str, str]:
    if len(data) > MAX_ZIP:
        raise UpdateError("Arhiva depășește 100 MB.")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UpdateError("Fișierul nu este o arhivă .zip validă.")
    infos = z.infolist()
    if len(infos) > MAX_ENTRIES:
        raise UpdateError("Arhiva are prea multe fișiere.")
    if sum(i.file_size for i in infos) > MAX_UNZIPPED:
        raise UpdateError("Arhiva depășește 300 MB după dezarhivare.")
    for i in infos:
        if i.file_size > 1024 * 1024 and i.compress_size and i.file_size / i.compress_size > 200:
            raise UpdateError(f"Fișier suspect în arhivă (comprimare anormală): {i.filename}")
    names = [n for n in z.namelist() if not n.endswith("/")]
    prefix = ""
    for cand in ("", *{n.split("/", 1)[0] + "/" for n in names if "/" in n}):
        if cand + "app/main.py" in names:
            prefix = cand
            break
    else:
        raise UpdateError("Arhiva nu conține Server Manager (lipsește app/main.py).")
    for req in ("VERSION", "static/index.html", "requirements.txt"):
        if prefix + req not in names:
            raise UpdateError(f"Arhiva e incompletă (lipsește {req}).")
    for n in names:
        rel = n[len(prefix):]
        if rel.startswith("/") or ".." in Path(rel).parts or ":" in rel:
            raise UpdateError(f"Cale nepermisă în arhivă: {n}")
    version = z.read(prefix + "VERSION").decode("utf-8", "replace").strip()
    if not re.match(r"^\d+(\.\d+){0,3}$", version):
        raise UpdateError("Fișierul VERSION din arhivă e invalid.")
    return z, prefix, version


def backups() -> list[dict]:
    if not UPDATES_DIR.exists():
        return []
    return [{"name": p.name, "size": p.stat().st_size,
             "created": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="minutes")}
            for p in sorted(UPDATES_DIR.glob("backup_*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)]


def _backup_current() -> Path:
    UPDATES_DIR.mkdir(exist_ok=True)
    target = UPDATES_DIR / f"backup_{current_version()}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for d in MANAGED_DIRS:
            for p in (BASE_DIR / d).rglob("*") if (BASE_DIR / d).exists() else []:
                if p.is_file() and "__pycache__" not in p.parts:
                    z.write(p, p.relative_to(BASE_DIR).as_posix())
        for f in MANAGED_FILES:
            if (BASE_DIR / f).exists():
                z.write(BASE_DIR / f, f)
    for old in sorted(UPDATES_DIR.glob("backup_*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)[5:]:
        old.unlink(missing_ok=True)
        old.with_suffix(".pip.txt").unlink(missing_ok=True)
    return target


def _install_files(z: zipfile.ZipFile, prefix: str):
    staging = UPDATES_DIR / "_nou"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    for n in z.namelist():
        if n.endswith("/") or not n.startswith(prefix):
            continue
        rel = n[len(prefix):]
        top = rel.split("/", 1)[0]
        if top not in MANAGED_DIRS and rel not in MANAGED_FILES:
            continue  # data, site, caddy etc. din arhivă se ignoră
        dest = staging / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        with z.open(n) as src, open(dest, "wb") as out:
            shutil.copyfileobj(src, out)
    # oglindire: dosarele gestionate se înlocuiesc complet, fișierele se suprascriu
    for d in MANAGED_DIRS:
        if (staging / d).exists():
            shutil.rmtree(BASE_DIR / d, ignore_errors=True)
            shutil.copytree(staging / d, BASE_DIR / d)
    for f in MANAGED_FILES:
        if (staging / f).exists():
            shutil.copy2(staging / f, BASE_DIR / f)
    shutil.rmtree(staging, ignore_errors=True)


_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _deps_sig() -> bytes:
    """Ce definește pachetele: lista blocată cu hash-uri dacă există, altfel requirements.txt."""
    for f in ("requirements.lock", "requirements.txt"):
        if (BASE_DIR / f).exists():
            return f.encode() + b"\0" + (BASE_DIR / f).read_bytes()
    return b""


def _pip_run(args: list, what: str):
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", *args],
                       capture_output=True, timeout=900, creationflags=_FLAGS)
    if r.returncode != 0:
        raise UpdateError(f"{what}: " + r.stderr.decode("utf-8", "replace")[-400:])


def _pip(sig_old: bytes):
    if sig_old == _deps_sig():
        return
    lock = BASE_DIR / "requirements.lock"
    if lock.exists():   # versiuni fixe, fiecare pachet verificat după hash (S04)
        _pip_run(["--require-hashes", "--only-binary", ":all:", "-r", str(lock)], "Instalarea pachetelor Python a eșuat")
    else:
        _pip_run(["-r", str(BASE_DIR / "requirements.txt")], "Instalarea pachetelor Python a eșuat")


def _freeze(backup: Path) -> Path | None:
    """Lista exactă a pachetelor instalate acum, ca revenirea să refacă și mediul Python, nu doar fișierele."""
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "freeze", "--exclude-editable"], capture_output=True,
                           timeout=120, creationflags=_FLAGS)
        if r.returncode == 0 and r.stdout.strip():
            f = backup.with_suffix(".pip.txt")
            f.write_bytes(r.stdout)
            return f
    except Exception:  # noqa: BLE001
        pass
    return None


def _restore_deps(freeze: Path | None):
    if freeze and freeze.exists():
        _pip_run(["-r", str(freeze)], "Refacerea pachetelor Python a eșuat")


def _check_code(z: zipfile.ZipFile, prefix: str, code: str):
    if vercode.clean(code):
        if not vercode.matches(z, prefix, code):
            raise UpdateError(vercode.not_same(z.read(prefix + "VERSION").decode("utf-8", "replace").strip()))
    elif cfg()["need_code"]:
        raise UpdateError(vercode.MISSING)


def apply(data: bytes, source: str, user: str, code: str = "") -> dict:
    """Rulează în fundal; starea se citește din status()."""
    if _state["busy"]:
        raise UpdateError("O actualizare este deja în curs.")
    z, prefix, version = _inspect(data)   # verificăm înainte de a porni firul, ca erorile să ajungă direct la utilizator
    _check_code(z, prefix, code)
    _state.update(busy=True, step="Se pregătește…")

    def run():
        backup = None
        try:
            _state["step"] = "Salvez versiunea curentă…"
            backup = _backup_current()
            freeze = _freeze(backup)
            sig_old = _deps_sig()
            _state["step"] = "Instalez fișierele noi…"
            _install_files(z, prefix)
            _state["step"] = "Verific pachetele Python…"
            deps_changed = sig_old != _deps_sig()
            _pip(sig_old)
            write_json(PENDING_FILE, {"from": current_version_of(backup), "to": version, "backup": str(backup),
                                      "freeze": str(freeze) if (freeze and deps_changed) else "",
                                      "time": datetime.now().isoformat(timespec="seconds"), "source": source, "user": user})
            _state["step"] = "Repornesc managerul…"
            restart_process()
        except Exception as e:
            if backup:
                try:
                    _restore_files(backup)
                    _restore_deps(backup.with_suffix(".pip.txt"))
                except Exception:
                    pass
            write_json(RESULT_FILE, {"status": "failed", "error": str(e)[:500], "to": version,
                                     "time": datetime.now().isoformat(timespec="seconds")})
            _state.update(busy=False, step="", error=f"Actualizarea a eșuat și s-a anulat: {e}")
    threading.Thread(target=run, daemon=True).start()
    return {"version": version}


def current_version_of(backup: Path) -> str:
    m = re.match(r"backup_([\d.]+)_", backup.name)
    return m.group(1) if m else "?"


def _restore_files(backup: Path):
    with zipfile.ZipFile(backup) as z:
        for d in MANAGED_DIRS:
            if any(n.startswith(d + "/") for n in z.namelist()):
                shutil.rmtree(BASE_DIR / d, ignore_errors=True)
        z.extractall(BASE_DIR)


def rollback(name: str, user: str):
    p = UPDATES_DIR / Path(name).name
    if not p.exists() or not p.name.startswith("backup_"):
        raise UpdateError("Copie de siguranță inexistentă.")
    data = p.read_bytes()
    # o revenire e tot o „actualizare”, doar că spre o versiune mai veche: aceeași siguranță
    z = zipfile.ZipFile(io.BytesIO(data))
    if "app/main.py" not in z.namelist():
        raise UpdateError("Copia de siguranță e incompletă.")
    _state.update(busy=True, step="Revin la versiunea anterioară…")

    def run():
        try:
            backup = _backup_current()
            freeze = _freeze(backup)
            sig_old = _deps_sig()
            _restore_files(p)
            if sig_old != _deps_sig():
                _state["step"] = "Refac pachetele Python ale versiunii vechi…"
                old = p.with_suffix(".pip.txt")
                if old.exists():
                    _restore_deps(old)
                else:
                    _pip(sig_old)
            write_json(PENDING_FILE, {"from": current_version_of(backup), "to": current_version(), "backup": str(backup),
                                      "freeze": str(freeze) if freeze else "",
                                      "time": datetime.now().isoformat(timespec="seconds"), "source": "revenire", "user": user})
            restart_process()
        except Exception as e:
            _state.update(busy=False, step="", error=f"Revenirea a eșuat: {e}")
    threading.Thread(target=run, daemon=True).start()


# ============================================================ repornire completă (proces nou)
_RESTART_TASK_SCRIPT = r"""
$exe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$a = New-ScheduledTaskAction -Execute $exe -Argument ('-NoProfile -ExecutionPolicy Bypass -File "' + $env:SM_SCRIPT + '"') -WorkingDirectory $env:SM_DIR
$p = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $env:SM_TASK -Action $a -Principal $p -Settings $s -Force | Out-Null
"""


def ensure_restart_task():
    from .winops import ps
    ps(_RESTART_TASK_SCRIPT, {"SCRIPT": str(BASE_DIR / "tools" / "restart.ps1"), "DIR": str(BASE_DIR), "TASK": RESTART_TASK})


def restart_process():
    """Pornește sarcina separată care oprește și repornește managerul (și verifică dacă a pornit)."""
    if not IS_WINDOWS:
        _state.update(busy=False, step="", error="Pe acest sistem de test repornește manual managerul ca să încarce versiunea nouă.")
        return
    from .winops import ps
    ensure_restart_task()
    ps("Start-ScheduledTask -TaskName $env:SM_TASK", {"TASK": RESTART_TASK})


def finish_pending():
    """La pornire: dacă tocmai s-a instalat o versiune, notează rezultatul."""
    p = read_json(PENDING_FILE, None)
    if not p:
        return
    write_json(RESULT_FILE, {"status": "ok", "from": p.get("from"), "to": current_version(), "time": datetime.now().isoformat(timespec="seconds"),
                             "source": p.get("source"), "user": p.get("user")})
    try:
        from .auth import audit
        audit(p.get("user", "?"), "actualizare manager", f"{p.get('from')} → {current_version()} ({p.get('source')})", "")
    except Exception:
        pass
    # PENDING_FILE îl șterge restart.ps1 după ce vede portul deschis; dacă nu rulează pe Windows, îl ștergem aici
    if not IS_WINDOWS:
        PENDING_FILE.unlink(missing_ok=True)


def start_auto_check():
    def loop():
        time.sleep(60)
        while True:
            if cfg()["auto_check"] and cfg()["repo"]:
                try:
                    check(force=True)
                except Exception:
                    pass
            time.sleep(12 * 3600)
    threading.Thread(target=loop, daemon=True, name="update-check").start()
