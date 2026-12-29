"""Integrare cu eSurvey AI Hub, aplicația AI a firmei care rulează pe același server.

Server Manager NU administrează conturile sau conversațiile Hub-ului (au conturi proprii, separate de ale panoului).
Aici găsim dosarul lui, citim portul din data\\config.json (fără secrete), verificăm dacă răspunde, deschidem
Hub-ul într-un tab nou și îl putem instala (descărcat din repository-ul GitHub, apoi instalare.ps1 fără întrebări).
"""
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import psutil

from . import appupdates, vercode
from .config import CONFIG, IS_WINDOWS, save_config, sysexe

CANDIDATES = [r"C:\eSurveyAIHub", r"D:\eSurveyAIHub", r"C:\ESRV-AI-HUB", r"D:\ESRV-AI-HUB"]
TASK = "eSurveyAIHub"
DEFAULT_PORT = 8600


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


def docs_root(d: str) -> Path:
    """Dosarul în care stau documentele Hub-ului: cel ales din eSurvey AI Hub → Stocare sau data\\."""
    try:
        v = json.loads((Path(d) / "data" / "config.json").read_text(encoding="utf-8-sig")).get("docs_dir")
    except (OSError, ValueError, AttributeError):
        v = ""
    return Path(v) if v else Path(d) / "data"


def set_dir(d: str):
    d = (d or "").strip().strip('"')
    if d and not _valid(d):
        raise HubError("În acest dosar nu am găsit eSurvey AI Hub (lipsesc app\\main.py / VERSION).")
    CONFIG["hub"] = {**CONFIG.get("hub", {}), "dir": d}
    save_config(CONFIG)
    _detect["t"] = 0


def _cfg(d: str) -> dict:
    try:
        c = json.loads((Path(d) / "data" / "config.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        c = {}
    return {"port": int(c.get("port") or DEFAULT_PORT), "https": c.get("tls", True) is not False,
            "name": str(c.get("name") or "")}


_host_cache = {"t": 0.0, "key": "", "host": ""}


def _host(name: str) -> str:
    """Adresa la care browserul găsește Hub-ul în birou: numele lui (ex. hub.esurvey.ro) dacă DNS-ul îl trimite spre o
    adresă din rețeaua locală, altfel IP-ul serverului din rețeaua locală. Nu adresa panoului: aceea poate fi publică,
    iar Hub-ul nu e accesibil din internet."""
    if _host_cache["key"] == name and time.time() - _host_cache["t"] < 300:
        return _host_cache["host"]
    import ipaddress
    import socket
    from .publicaccess import lan_ips
    host = ""
    if name and re.fullmatch(r"[A-Za-z0-9.-]{1,253}", name):
        try:
            if ipaddress.ip_address(socket.gethostbyname(name)).is_private:
                host = name
        except (OSError, ValueError):
            pass
    if not host:
        ips = lan_ips()
        host = next((i for i in ips if i.startswith("192.168.")), ips[0] if ips else "")
    _host_cache.update(t=time.time(), key=name, host=host)
    return host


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
    host = _host(c["name"])
    url = f"{'https' if c['https'] else 'http'}://{host}:{c['port']}/" if host else ""
    return {"found": True, "dir": d, "port": c["port"], "https": c["https"], "running": bool(h), "url": url,
            "auto_restart": _watch["last"],
            "version": (h or {}).get("version") or ver}


# ================================================================== instalare
REPO = "krizzatul/ESRV-AI-HUB"
BRANCH = "main"
INSTALL_DIR = Path(r"C:\eSurveyAIHub")
MAX_ZIP = 50 * 1024 * 1024
MAX_UNZIPPED = 200 * 1024 * 1024
MAX_ENTRIES = 3000
_USER_RE = re.compile(r"[A-Za-z0-9._-]{2,40}")
_inst = {"running": False, "step": "", "log": [], "error": None, "done": False}


def install_state() -> dict:
    return {**{k: v for k, v in _inst.items() if k != "log"}, "log": "\n".join(_inst["log"][-200:]),
            "has_token": bool(CONFIG.get("hub", {}).get("token") or CONFIG.get("update", {}).get("token")),
            "python": _python_ok()[1], "need_code": need_code()}


def _python() -> Path:
    """Python-ul de bază al managerului (nu mediul lui virtual): Hub-ul își face mediul propriu din el."""
    return Path(sys.base_prefix) / "python.exe"


def _python_ok() -> tuple[bool, str]:
    p = _python()
    if not IS_WINDOWS:
        return False, "Disponibil doar pe Windows."
    if not p.exists():
        return False, f"Nu găsesc Python-ul managerului ({p})."
    if str(p).lower().startswith("c:\\users\\"):
        return False, (f"Python e instalat doar pentru un cont ({p.parent}); serviciul Hub-ului (LOCAL SERVICE) nu-l poate "
                       "folosi. Instalează Python pentru toți utilizatorii: winget install -e --id Python.Python.3.12 --scope machine")
    return True, str(p)


def _gh(path: str, token: str, accept="application/vnd.github+json", timeout=60) -> bytes:
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/{path}",
                                 headers={"Accept": accept, "User-Agent": "ServerManager-hub", "X-GitHub-Api-Version": "2022-11-28"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(MAX_ZIP + 1)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            raise HubError("GitHub a refuzat accesul la repository-ul Hub-ului (e privat): pune un token cu drept de "
                           f"citire pe {REPO}.")
        raise HubError(f"GitHub a răspuns cu eroarea {e.code}.")
    except urllib.error.URLError as e:
        raise HubError(f"Nu mă pot conecta la GitHub: {e.reason}")
    if len(data) > MAX_ZIP:
        raise HubError("Arhiva descărcată e prea mare.")
    return data


def _check_zip(data: bytes) -> tuple[zipfile.ZipFile, str]:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise HubError("Arhiva descărcată nu e un .zip valid.")
    infos = z.infolist()
    if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UNZIPPED:
        raise HubError("Arhiva are prea multe fișiere sau e prea mare după dezarhivare.")
    names = [n for n in z.namelist() if not n.endswith("/")]
    prefix = next((c for c in ("", *{n.split("/", 1)[0] + "/" for n in names if "/" in n}) if c + "app/main.py" in names), None)
    if prefix is None:
        raise HubError("Arhiva nu conține eSurvey AI Hub.")
    for req in ("VERSION", "instalare.ps1", "requirements.lock", "configurare.py"):
        if prefix + req not in names:
            raise HubError(f"Arhiva e incompletă (lipsește {req}).")
    if "eSurvey AI Hub" not in z.read(prefix + "app/main.py")[:400].decode("utf-8", "replace"):
        raise HubError("Arhiva nu conține eSurvey AI Hub.")
    for n in names:
        rel = n[len(prefix):]
        if rel.startswith("/") or ".." in Path(rel).parts or ":" in rel or rel.split("/", 1)[0] in ("data", ".venv"):
            raise HubError(f"Cale nepermisă în arhivă: {n}")
    return z, prefix


def _extract(z: zipfile.ZipFile, prefix: str, dest: Path):
    for i in z.infolist():
        if i.filename.endswith("/") or not i.filename.startswith(prefix):
            continue
        out = dest / i.filename[len(prefix):]
        out.parent.mkdir(parents=True, exist_ok=True)
        with z.open(i) as src, open(out, "wb") as f:
            shutil.copyfileobj(src, f)


def _check_new_admin(admin: str, password: str):
    if not _USER_RE.fullmatch(admin or ""):
        raise HubError("Nume de administrator invalid (2–40 caractere: litere, cifre, . _ -).")
    if len(password or "") < 12:
        raise HubError("Parola trebuie să aibă minim 12 caractere.")
    if admin.lower() in password.lower():
        raise HubError("Parola nu poate conține numele de utilizator.")
    # reparare: dosarul are deja Hub-ul (instalare întreruptă) -> rescriem codul, păstrăm data\\ și .venv
    if INSTALL_DIR.exists() and any(INSTALL_DIR.iterdir()) and not _valid(INSTALL_DIR):
        raise HubError(f"Dosarul {INSTALL_DIR} există deja și nu e gol; mută-l sau șterge-l înainte de instalare.")


_upd = {"t": 0.0, "sha": "", "version": "", "changelog": "", "error": None}


def _token() -> str:
    return CONFIG.get("hub", {}).get("token") or CONFIG.get("update", {}).get("token") or ""


def _version(d) -> str:
    try:
        return (Path(d) / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def check_update(force: bool = False) -> dict:
    """Ce versiune e pe GitHub (ramura main) față de cea instalată, cu noutățile dintre ele. Fixează commit-ul văzut,
    ca actualizarea să instaleze exact ce s-a afișat."""
    from .updater import _changes_since, newer
    if force or time.time() - _upd["t"] > 600:
        try:
            tok = _token()
            sha = json.loads(_gh(f"commits/{BRANCH}", tok).decode()).get("sha", "")
            if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
                raise HubError("GitHub nu a returnat commit-ul ramurii.")
            ver = _gh(f"contents/VERSION?ref={sha}", tok, "application/vnd.github.raw").decode().strip()
            try:
                log = _gh(f"contents/CHANGELOG.md?ref={sha}", tok, "application/vnd.github.raw").decode()
            except HubError:
                log = ""
            _upd.update(t=time.time(), sha=sha, version=ver, changelog=log[:20000], error=None)
        except HubError as e:
            _upd.update(t=time.time(), error=str(e))
    d = find_dir()
    cur = _version(d) if d else ""
    av = _upd["version"]
    return {"current": cur, "available": av, "update": bool(av and cur and newer(av, cur)),
            "changelog": _changes_since(_upd["changelog"], cur) if av and cur else "", "error": _upd["error"],
            "checked": int(_upd["t"]) or None, "last": appupdates.last("hub")}


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def need_code() -> bool:
    """Codul versiunii e obligatoriu: instalarea Hub-ului rulează cu drepturi depline pe server."""
    return bool(CONFIG.get("hub", {}).get("need_code", True))


def set_need_code(on: bool):
    CONFIG["hub"] = {**CONFIG.get("hub", {}), "need_code": bool(on)}
    save_config(CONFIG)


def install(admin: str, password: str, token: str = "", name: str = "", update: bool = False, code: str = ""):
    """Pornește instalarea în fundal. Parola primului administrator ajunge la instalare.ps1 doar prin mediul
    procesului (nu în linia de comandă și nu în jurnal) și nu se păstrează în panou.
    update=True: actualizare la ultima versiune; conturile și datele rămân, nu se cere administrator."""
    from . import appbackup
    if _inst["running"]:
        raise HubError("Instalarea rulează deja.")
    if need_code() and not vercode.clean(code):          # înainte de a descărca ceva
        raise HubError(vercode.MISSING)
    if _watch["paused"]:
        raise HubError("Datele Hub-ului se mută sau se restaurează acum; încearcă după ce termină.")
    found = find_dir()
    if update:
        if appbackup.HUB.copying():
            raise HubError("eSurvey AI Hub își face acum copia de siguranță; actualizează-l după ce termină.")
        if not found or Path(found) != INSTALL_DIR:
            raise HubError(f"Actualizarea din panou merge doar pentru Hub-ul instalat în {INSTALL_DIR}.")
    elif found:
        if overview().get("running"):
            raise HubError("eSurvey AI Hub e deja instalat și rulează.")
        if Path(found) != INSTALL_DIR:
            raise HubError(f"Hub-ul găsit e în {found}; reinstalarea din panou se face doar în {INSTALL_DIR}.")
    ok, why = _python_ok()
    if not ok:
        raise HubError(why)
    if not update:
        _check_new_admin(admin, password)
    token = (token or "").strip()
    if token:
        CONFIG["hub"] = {**CONFIG.get("hub", {}), "token": token}
        save_config(CONFIG)
    tok = token or _token()
    _inst.update(running=True, step="Descarc eSurvey AI Hub de pe GitHub…", log=[], error=None, done=False, update=update)

    def say(line: str):
        _inst["log"].append(line.rstrip())

    def run():
        old = ver = ""
        copied = False                       # înainte de copiere nu s-a schimbat nimic: eroarea se arată, dar nu e o actualizare eșuată
        try:
            sha = _upd["sha"] if update and _upd["sha"] and time.time() - _upd["t"] < 3600 else \
                json.loads(_gh(f"commits/{BRANCH}", tok).decode()).get("sha", "")
            if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
                raise HubError("GitHub nu a returnat commit-ul ramurii.")
            z, prefix = _check_zip(_gh(f"zipball/{sha}", tok, timeout=180))
            ver = z.read(prefix + "VERSION").decode("utf-8", "replace").strip()
            say(f"✔ Descărcat eSurvey AI Hub {ver} (commit {sha[:10]})")
            if vercode.clean(code):
                if not vercode.matches(z, prefix, code):
                    raise HubError(vercode.not_same(ver))
                say("✔ Codul versiunii se potrivește")
            if update and appbackup.HUB.copying():        # a început cât se descărca arhiva
                raise HubError("eSurvey AI Hub își face acum copia de siguranță; actualizează-l după ce termină.")
            _inst["step"] = "Copiez fișierele…"
            old, copied = _version(INSTALL_DIR), True
            INSTALL_DIR.mkdir(parents=True, exist_ok=True)
            _extract(z, prefix, INSTALL_DIR)
            say(f"✔ Fișiere copiate în {INSTALL_DIR}")
            _inst["step"] = "Instalez (Python, pachete, certificat, firewall, pornire automată)… durează câteva minute"
            script = str(INSTALL_DIR / "instalare.ps1")
            cmd = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; "
                   f"& {_ps_quote(script)} -Python {_ps_quote(str(_python()))}" + ("" if update else f" -Admin {_ps_quote(admin)}")
                   + "; exit $LASTEXITCODE")
            env = {**os.environ, "HUB_ADMIN_PASSWORD": "" if update else password, "HUB_ADMIN_NAME": name[:80],
                   "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}     # ieșirea e un pipe: fără asta Python scrie în cp1252
            p = subprocess.Popen([sysexe("powershell.exe"), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", cmd],
                                 cwd=str(INSTALL_DIR), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            t0 = time.time()
            for raw in p.stdout:
                say(raw.decode("utf-8", "replace"))
                if time.time() - t0 > 1500:
                    p.kill()
                    raise HubError("Instalarea a durat prea mult și a fost oprită.")
            if p.wait() != 0:
                raise HubError("Scriptul de instalare a eșuat — vezi jurnalul de mai jos.")
            set_dir(str(INSTALL_DIR))
            _upd["t"] = 0      # versiunea instalată s-a schimbat: verificăm din nou la următoarea afișare
            if update:
                appupdates.record("hub", old, ver)
            _inst.update(step="Gata.", done=True)
        except HubError as e:
            _inst["error"] = str(e)
        except Exception as e:  # noqa: BLE001
            _inst["error"] = f"Eroare la instalare: {e}"[:400]
        finally:
            if update and copied and _inst["error"]:
                appupdates.record("hub", old, ver, _inst["error"])
            _inst["running"] = False

    threading.Thread(target=run, daemon=True, name="hub-install").start()


# ================================================================== supraveghere
# Sarcina Windows „eSurveyAIHub” repornește Hub-ul doar dacă nu reușește să-l lanseze; dacă Hub-ul pornește și apoi
# se oprește (de ex. la boot), sarcina rămâne „Pregătită” și Hub-ul oprit. Panoul verifică la câteva minute și îl
# repornește prin sarcina lui (tot sub LOCAL SERVICE), de cel mult 6 ori pe oră.
_watch = {"started": False, "restarts": [], "last": None, "paused": False}


def busy() -> bool:
    """Se instalează, se actualizează sau i se restaurează datele: oprirea lui e intenționată."""
    return bool(_inst["running"] or _watch["paused"])


def _watch_loop():
    from .winops import ps
    time.sleep(180)                       # lăsăm Hub-ul să pornească singur după boot (sarcina are 60 s întârziere)
    while True:
        try:
            if not busy():
                d = find_dir()
                if d and not overview().get("running"):
                    time.sleep(30)        # poate tocmai repornește (actualizare, restart manual)
                    if not busy() and not overview().get("running"):
                        now = time.time()
                        _watch["restarts"] = [t for t in _watch["restarts"] if now - t < 3600]
                        if len(_watch["restarts"]) < 6:
                            st = str(ps("(Get-ScheduledTask -TaskName 'eSurveyAIHub' -ErrorAction Stop).State",
                                        timeout=30) or "")
                            if st.strip().lower() == "ready":
                                ps("Start-ScheduledTask -TaskName 'eSurveyAIHub'", timeout=30)
                                _watch["restarts"].append(now)
                                _watch["last"] = time.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:  # noqa: BLE001
            pass
        time.sleep(120)


def start_watch():
    if IS_WINDOWS and not _watch["started"]:
        _watch["started"] = True
        threading.Thread(target=_watch_loop, daemon=True, name="hub-watch").start()
