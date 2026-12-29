"""Aplicațiile firmei care rulează pe același server, alături de panou: găsire, stare, instalare și actualizare din
GitHub, supraveghere (repornire automată) și acces din internet prin serverul web al panoului (Caddy).

Prima care folosește modulul e eSurvey Dosare (app/dosare.py). eSurvey AI Hub are încă modulele lui (hub.py,
hubpublic.py), cu aceeași logică; când se schimbă ceva aici, merită verificat și acolo.

Panoul NU administrează conturile sau datele aplicațiilor: au conturi proprii, separate de cele ale panoului.
"""
import io
import json
import os
import re
import shutil
import socket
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

MAX_ZIP = 50 * 1024 * 1024
MAX_UNZIPPED = 200 * 1024 * 1024
MAX_ENTRIES = 3000
_USER_RE = re.compile(r"[A-Za-z0-9._-]{2,40}")


class AppError(Exception):
    pass


# Paginile cerute pe portul vechi trec la adresa fără port; restul cererilor (filele deja deschise) merg mai departe.
MOVED = """\t@pagina {
\t\tmethod GET HEAD
\t\tpath / /login
\t}
\tredir @pagina https://{host}{uri} 302
"""


def public_block(domain: str, port: int, https: bool) -> str:
    """Regula Caddy a unei aplicații publice (și a AI Hub-ului): fără port, cu restricțiile panoului, plus trecerea de la
    adresa veche. Dacă restricțiile nu se pot aplica pe 443, rămâne doar adresa cu portul panoului (vezi webguard.py)."""
    from . import webguard, website
    skip = "\n\t\ttransport http {\n\t\t\ttls_insecure_skip_verify\n\t\t}" if https else ""
    proxy = f"""\treverse_proxy {'https' if https else 'http'}://127.0.0.1:{port} {{
\t\tflush_interval -1
\t\t{website.KEEP_HOST}{skip}
\t}}
}}
"""
    old = int(CONFIG["public"]["port"])
    guard = webguard.lines(old)
    if old == webguard.FRONT or guard is None:
        return f"\n{domain}:{old} {{\n{proxy}"
    return f"\n{domain} {{\n{guard}{proxy}\n{domain}:{old} {{\n{MOVED}{proxy}"


class Companion:
    def __init__(self, *, key: str, name: str, short: str, candidates: list, task: str, port: int, repo: str,
                 install_dir: str, env: str, suggest: str, min_public: str = "0.0.0"):
        self.key, self.name, self.short = key, name, short          # „dosare”, „eSurvey Dosare”, „Dosare”
        self.candidates, self.task, self.default_port, self.repo = candidates, task, port, repo
        self.install_dir = Path(install_dir)
        self.env = env                       # prefixul variabilelor prin care primește administratorul (DOSARE_ADMIN_…)
        self.suggest = suggest               # prima parte a numelui public propus (ex. „ocpi” → ocpi.esurvey.ro)
        self.min_public = min_public
        self.branch = "main"
        self._detect = {"t": 0.0, "dir": None}
        self._host_cache = {"t": 0.0, "key": "", "host": ""}
        self._inst = {"running": False, "step": "", "log": [], "error": None, "done": False}
        self._upd = {"t": 0.0, "sha": "", "version": "", "changelog": "", "error": None}
        self._watch = {"started": False, "restarts": [], "last": None, "paused": False}
        self._pub = {"running": False, "step": "", "error": None}

    # ================================================================== găsire
    def _conf(self) -> dict:
        return CONFIG.get(self.key, {})

    def valid(self, d) -> bool:
        try:
            return bool(d) and (Path(d) / "app" / "main.py").exists() and (Path(d) / "VERSION").exists() \
                and self.name in (Path(d) / "app" / "main.py").read_text(encoding="utf-8", errors="ignore")[:400]
        except OSError:
            return False

    def find_dir(self) -> str | None:
        saved = self._conf().get("dir")
        if self.valid(saved):
            return saved
        if time.time() - self._detect["t"] < 300:
            return self._detect["dir"]
        found = None
        # 1) procesul Python care rulează „-m app.main” din dosarul aplicației
        for p in psutil.process_iter(["name"]):
            try:
                if not (p.info["name"] or "").lower().startswith("python"):
                    continue
                if "app.main" in " ".join(p.cmdline()) and self.valid(p.cwd()):
                    found = p.cwd()
                    break
            except (psutil.Error, OSError):
                continue
        # 2) sarcina Windows a aplicației
        if not found and IS_WINDOWS:
            try:
                from .winops import ps
                wd = ps("$t = Get-ScheduledTask -TaskName $env:SM_T -ErrorAction SilentlyContinue; if ($t) { [string]$t.Actions[0].WorkingDirectory }",
                        {"T": self.task}, timeout=30)
                if isinstance(wd, str) and self.valid(wd.strip()):
                    found = wd.strip()
            except Exception:  # noqa: BLE001
                pass
        # 3) locuri obișnuite
        if not found:
            found = next((c for c in self.candidates if self.valid(c)), None)
        self._detect.update(t=time.time(), dir=found)
        return found

    def known_dirs(self) -> list:
        """Dosarele cunoscute acum, fără căutări lente (pentru protecția din Fișiere)."""
        out = []
        for d in [self._conf().get("dir"), self._detect.get("dir"), *self.candidates]:
            if d and Path(d).exists() and d not in out:
                out.append(d)
        return out

    def set_dir(self, d: str):
        d = (d or "").strip().strip('"')
        if d and not self.valid(d):
            raise AppError(f"În acest dosar nu am găsit {self.name} (lipsesc app\\main.py / VERSION).")
        CONFIG[self.key] = {**self._conf(), "dir": d}
        save_config(CONFIG)
        self._detect["t"] = 0

    def cfg(self, d: str) -> dict:
        try:
            c = json.loads((Path(d) / "data" / "config.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            c = {}
        return {"port": int(c.get("port") or self.default_port), "https": c.get("tls", True) is not False,
                "name": str(c.get("name") or "")}

    def version_on_disk(self, d: str | None) -> str:
        try:
            return (Path(d) / "VERSION").read_text(encoding="utf-8").strip() if d else ""
        except OSError:
            return ""

    def _host(self, name: str) -> str:
        """Adresa la care browserul găsește aplicația în birou: numele ei, dacă DNS-ul îl trimite spre o adresă din
        rețeaua locală, altfel IP-ul serverului din rețeaua locală."""
        hc = self._host_cache
        if hc["key"] == name and time.time() - hc["t"] < 300:
            return hc["host"]
        import ipaddress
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
        hc.update(t=time.time(), key=name, host=host)
        return host

    def health(self, port: int, https: bool) -> dict | None:
        """Întrebăm aplicația locală (127.0.0.1) dacă răspunde. Certificatul ei e al CA-ului intern, deci nu-l
        verificăm: cererea nu iese de pe server și nu trimite nimic secret."""
        url = f"{'https' if https else 'http'}://127.0.0.1:{port}/api/health"
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            with urllib.request.urlopen(url, timeout=3, context=ctx if https else None) as r:  # noqa: S310 — adresă locală fixă
                d = json.loads(r.read(4096))
                return d if d.get("app") == self.name else None
        except Exception:  # noqa: BLE001
            return None

    def overview(self) -> dict:
        d = self.find_dir()
        if not d:
            return {"found": False, "name": self.name, "repo": self.repo, "install_dir": str(self.install_dir), "port": self.default_port}
        c = self.cfg(d)
        h = self.health(c["port"], c["https"])
        host = self._host(c["name"])
        url = f"{'https' if c['https'] else 'http'}://{host}:{c['port']}/" if host else ""
        from . import webguard
        pub = self.public_cfg()
        public_url = webguard.url(pub["domain"]) if pub.get("domain") and not pub.get("pending") else ""
        return {"found": True, "name": self.name, "dir": d, "port": c["port"], "https": c["https"], "running": bool(h), "url": url,
                "public_url": public_url, "auto_restart": self._watch["last"], "repo": self.repo, "install_dir": str(self.install_dir),
                "version": (h or {}).get("version") or self.version_on_disk(d)}

    # ================================================================== instalare și actualizare
    def _python(self) -> Path:
        """Python-ul de bază al managerului (nu mediul lui virtual): aplicația își face mediul propriu din el."""
        return Path(sys.base_prefix) / "python.exe"

    def python_ok(self) -> tuple[bool, str]:
        p = self._python()
        if not IS_WINDOWS:
            return False, "Disponibil doar pe Windows."
        if not p.exists():
            return False, f"Nu găsesc Python-ul managerului ({p})."
        if str(p).lower().startswith("c:\\users\\"):
            return False, (f"Python e instalat doar pentru un cont ({p.parent}); serviciul aplicației (LOCAL SERVICE) nu-l poate "
                           "folosi. Instalează Python pentru toți utilizatorii: winget install -e --id Python.Python.3.12 --scope machine")
        return True, str(p)

    def token(self) -> str:
        return self._conf().get("token") or CONFIG.get("hub", {}).get("token") or CONFIG.get("update", {}).get("token") or ""

    def install_state(self) -> dict:
        return {**{k: v for k, v in self._inst.items() if k != "log"}, "log": "\n".join(self._inst["log"][-200:]),
                "has_token": bool(self.token()), "python": self.python_ok()[1], "need_code": self.need_code()}

    def _gh(self, path: str, token: str, accept="application/vnd.github+json", timeout=60) -> bytes:
        req = urllib.request.Request(f"https://api.github.com/repos/{self.repo}/{path}",
                                     headers={"Accept": accept, "User-Agent": f"ServerManager-{self.key}", "X-GitHub-Api-Version": "2022-11-28"})
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 — adresă GitHub fixă
                data = r.read(MAX_ZIP + 1)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404):
                raise AppError(f"GitHub a refuzat accesul la repository-ul {self.repo} (e privat): pune un token cu drept de citire pe el.")
            raise AppError(f"GitHub a răspuns cu eroarea {e.code}.")
        except urllib.error.URLError as e:
            raise AppError(f"Nu mă pot conecta la GitHub: {e.reason}")
        if len(data) > MAX_ZIP:
            raise AppError("Arhiva descărcată e prea mare.")
        return data

    def check_zip(self, data: bytes) -> tuple[zipfile.ZipFile, str]:
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise AppError("Arhiva descărcată nu e un .zip valid.")
        infos = z.infolist()
        if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UNZIPPED:
            raise AppError("Arhiva are prea multe fișiere sau e prea mare după dezarhivare.")
        names = [n for n in z.namelist() if not n.endswith("/")]
        prefix = next((c for c in ("", *{n.split("/", 1)[0] + "/" for n in names if "/" in n}) if c + "app/main.py" in names), None)
        if prefix is None:
            raise AppError(f"Arhiva nu conține {self.name}.")
        for req in ("VERSION", "instalare.ps1", "requirements.lock", "configurare.py"):
            if prefix + req not in names:
                raise AppError(f"Arhiva e incompletă (lipsește {req}).")
        if self.name not in z.read(prefix + "app/main.py")[:400].decode("utf-8", "replace"):
            raise AppError(f"Arhiva nu conține {self.name}.")
        for n in names:
            rel = n[len(prefix):]
            if rel.startswith("/") or ".." in Path(rel).parts or ":" in rel or rel.split("/", 1)[0] in ("data", ".venv"):
                raise AppError(f"Cale nepermisă în arhivă: {n}")
        return z, prefix

    @staticmethod
    def extract(z: zipfile.ZipFile, prefix: str, dest: Path):
        for i in z.infolist():
            if i.filename.endswith("/") or not i.filename.startswith(prefix):
                continue
            out = dest / i.filename[len(prefix):]
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src, open(out, "wb") as f:
                shutil.copyfileobj(src, f)

    def _check_new_admin(self, admin: str, password: str):
        if not _USER_RE.fullmatch(admin or ""):
            raise AppError("Nume de administrator invalid (2–40 caractere: litere, cifre, . _ -).")
        if len(password or "") < 12:
            raise AppError("Parola trebuie să aibă minim 12 caractere.")
        if admin.lower() in password.lower():
            raise AppError("Parola nu poate conține numele de utilizator.")
        # reparare: dosarul are deja aplicația (instalare întreruptă) -> rescriem codul, păstrăm data\\ și .venv
        if self.install_dir.exists() and any(self.install_dir.iterdir()) and not self.valid(self.install_dir):
            raise AppError(f"Dosarul {self.install_dir} există deja și nu e gol; mută-l sau șterge-l înainte de instalare.")

    def check_update(self, force: bool = False) -> dict:
        """Ce versiune e pe GitHub (ramura main) față de cea instalată, cu noutățile dintre ele. Fixează commit-ul văzut,
        ca actualizarea să instaleze exact ce s-a afișat."""
        from .updater import _changes_since, newer
        if force or time.time() - self._upd["t"] > 600:
            try:
                tok = self.token()
                sha = json.loads(self._gh(f"commits/{self.branch}", tok).decode()).get("sha", "")
                if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
                    raise AppError("GitHub nu a returnat commit-ul ramurii.")
                ver = self._gh(f"contents/VERSION?ref={sha}", tok, "application/vnd.github.raw").decode().strip()
                try:
                    log = self._gh(f"contents/CHANGELOG.md?ref={sha}", tok, "application/vnd.github.raw").decode()
                except AppError:
                    log = ""
                self._upd.update(t=time.time(), sha=sha, version=ver, changelog=log[:20000], error=None)
            except AppError as e:
                self._upd.update(t=time.time(), error=str(e))
        cur = self.version_on_disk(self.find_dir())
        av = self._upd["version"]
        return {"current": cur, "available": av, "update": bool(av and cur and newer(av, cur)),
                "changelog": _changes_since(self._upd["changelog"], cur) if av and cur else "", "error": self._upd["error"],
                "checked": int(self._upd["t"]) or None, "last": appupdates.last(self.key)}

    def need_code(self) -> bool:
        """Codul versiunii e obligatoriu: instalarea aplicației rulează cu drepturi depline pe server."""
        return bool(self._conf().get("need_code", True))

    def set_need_code(self, on: bool):
        CONFIG[self.key] = {**self._conf(), "need_code": bool(on)}
        save_config(CONFIG)

    def install(self, admin: str, password: str, token: str = "", name: str = "", update: bool = False, code: str = ""):
        """Pornește instalarea în fundal. Parola primului administrator ajunge la instalare.ps1 doar prin mediul
        procesului (nu în linia de comandă și nu în jurnal) și nu se păstrează în panou.
        update=True: actualizare la ultima versiune; conturile și datele rămân, nu se cere administrator."""
        if self._inst["running"]:
            raise AppError("Instalarea rulează deja.")
        if self.need_code() and not vercode.clean(code):          # înainte de a descărca ceva
            raise AppError(vercode.MISSING)
        if self._watch["paused"]:
            raise AppError(f"Datele {self.name} se restaurează acum; încearcă după ce termină.")
        found = self.find_dir()
        if update:
            self._not_copying()
            if not found or Path(found) != self.install_dir:
                raise AppError(f"Actualizarea din panou merge doar pentru aplicația instalată în {self.install_dir}.")
        elif found:
            if self.overview().get("running"):
                raise AppError(f"{self.name} e deja instalat și rulează.")
            if Path(found) != self.install_dir:
                raise AppError(f"Aplicația găsită e în {found}; reinstalarea din panou se face doar în {self.install_dir}.")
        ok, why = self.python_ok()
        if not ok:
            raise AppError(why)
        if not update:
            self._check_new_admin(admin, password)
        token = (token or "").strip()
        if token:
            CONFIG[self.key] = {**self._conf(), "token": token}
            save_config(CONFIG)
        tok = token or self.token()
        self._inst.update(running=True, step=f"Descarc {self.name} de pe GitHub…", log=[], error=None, done=False, update=update)
        threading.Thread(target=self._run_install, args=(admin, password, name, update, tok, code), daemon=True, name=f"{self.key}-install").start()

    def _not_copying(self):
        from . import appbackup
        b = appbackup.ALL.get(self.key)
        if b and b.copying():
            raise AppError(f"{self.name} își face acum copia de siguranță; actualizează după ce termină.")

    def _run_install(self, admin, password, name, update, tok, code=""):
        say = lambda line: self._inst["log"].append(line.rstrip())  # noqa: E731
        old = ver = ""
        copied = False                       # înainte de copiere nu s-a schimbat nimic: eroarea se arată, dar nu e o actualizare eșuată
        try:
            sha = self._upd["sha"] if update and self._upd["sha"] and time.time() - self._upd["t"] < 3600 else \
                json.loads(self._gh(f"commits/{self.branch}", tok).decode()).get("sha", "")
            if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
                raise AppError("GitHub nu a returnat commit-ul ramurii.")
            z, prefix = self.check_zip(self._gh(f"zipball/{sha}", tok, timeout=180))
            ver = z.read(prefix + "VERSION").decode("utf-8", "replace").strip()
            say(f"✔ Descărcat {self.name} {ver} (commit {sha[:10]})")
            if vercode.clean(code):
                if not vercode.matches(z, prefix, code):
                    raise AppError(vercode.not_same(ver))
                say("✔ Codul versiunii se potrivește")
            if update:                               # copia putea începe cât se descărca arhiva
                self._not_copying()
            self._inst["step"] = "Copiez fișierele…"
            old, copied = self.version_on_disk(self.install_dir), True
            self.install_dir.mkdir(parents=True, exist_ok=True)
            self.extract(z, prefix, self.install_dir)
            say(f"✔ Fișiere copiate în {self.install_dir}")
            self._inst["step"] = "Instalez (Python, pachete, certificat, firewall, pornire automată)… durează câteva minute"
            q = lambda s: "'" + s.replace("'", "''") + "'"  # noqa: E731
            cmd = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; "
                   f"& {q(str(self.install_dir / 'instalare.ps1'))} -Python {q(str(self._python()))}" + ("" if update else f" -Admin {q(admin)}")
                   + "; exit $LASTEXITCODE")
            env = {**os.environ, f"{self.env}_ADMIN_PASSWORD": "" if update else password, f"{self.env}_ADMIN_NAME": name[:80],
                   "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}     # ieșirea e un pipe: fără asta Python scrie în cp1252
            p = subprocess.Popen([sysexe("powershell.exe"), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", cmd],
                                 cwd=str(self.install_dir), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            t0 = time.time()
            for raw in p.stdout:
                say(raw.decode("utf-8", "replace"))
                if time.time() - t0 > 1500:
                    p.kill()
                    raise AppError("Instalarea a durat prea mult și a fost oprită.")
            if p.wait() != 0:
                raise AppError("Scriptul de instalare a eșuat — vezi jurnalul de mai jos.")
            self.set_dir(str(self.install_dir))
            self._upd["t"] = 0      # versiunea instalată s-a schimbat: verificăm din nou la următoarea afișare
            self.sync()             # o reinstalare păstrează accesul din internet
            if update:
                appupdates.record(self.key, old, ver)
            self._inst.update(step="Gata.", done=True)
        except AppError as e:
            self._inst["error"] = str(e)
        except Exception as e:  # noqa: BLE001
            self._inst["error"] = f"Eroare la instalare: {e}"[:400]
        finally:
            if update and copied and self._inst["error"]:
                appupdates.record(self.key, old, ver, self._inst["error"])
            self._inst["running"] = False

    # ================================================================== supraveghere
    # Sarcina Windows repornește aplicația doar dacă nu reușește să o lanseze; dacă pornește și apoi se oprește,
    # sarcina rămâne „Pregătită” și aplicația oprită. Panoul verifică la câteva minute și o repornește prin sarcina
    # ei (tot sub LOCAL SERVICE), de cel mult 6 ori pe oră.
    def busy(self) -> bool:
        return bool(self._inst["running"] or self._watch["paused"])

    def run_task(self, verb: str):
        """Start / Stop pentru sarcina Windows a aplicației."""
        from .winops import ps
        if verb not in ("Start", "Stop"):
            raise ValueError(verb)
        ps(f"{verb}-ScheduledTask -TaskName $env:SM_T -ErrorAction Stop", {"T": self.task}, timeout=60)

    def wait_stopped(self, sec: int = 30):
        end = time.time() + sec
        while self.overview().get("running"):
            if time.time() > end:
                raise AppError(f"{self.name} nu s-a oprit; datele lui nu au fost schimbate.")
            time.sleep(1)

    def _watch_loop(self):
        from .winops import ps
        time.sleep(180)
        while True:
            try:
                if not self.busy() and self.find_dir() and not self.overview().get("running"):
                    time.sleep(30)        # poate tocmai repornește (actualizare, restart manual)
                    if not self.busy() and not self.overview().get("running"):
                        now = time.time()
                        self._watch["restarts"] = [t for t in self._watch["restarts"] if now - t < 3600]
                        if len(self._watch["restarts"]) < 6:
                            st = str(ps("(Get-ScheduledTask -TaskName $env:SM_T -ErrorAction Stop).State", {"T": self.task}, timeout=30) or "")
                            if st.strip().lower() == "ready":
                                ps("Start-ScheduledTask -TaskName $env:SM_T", {"T": self.task}, timeout=30)
                                self._watch["restarts"].append(now)
                                self._watch["last"] = time.strftime("%Y-%m-%d %H:%M:%S")
            except Exception:  # noqa: BLE001
                pass
            time.sleep(120)

    def start_watch(self):
        if IS_WINDOWS and not self._watch["started"]:
            self._watch["started"] = True
            threading.Thread(target=self._watch_loop, daemon=True, name=f"{self.key}-watch").start()

    # ================================================================== acces din internet (Caddy)
    # Aplicația rămâne pe portul ei, deschis în firewall doar pentru rețeaua biroului. Caddy, care ascultă deja portul 443
    # pentru site, trimite spre ea (127.0.0.1) cererile venite pe numele ales. Nu se deschide niciun port nou.
    # Până la 1.54 adresa avea portul panoului (ex. :8443): paginile cerute acolo se mută la adresa fără port, iar cererile
    # filelor deja deschise ajung în continuare la aplicație, ca nimeni să nu piardă ce scria.
    # Aplicația acceptă cererile venite prin Caddy doar după ce primește numele în data\\public.json, scris aici abia
    # după ce certificatul Let's Encrypt e obținut. Din internet cere mereu parolă și cod 2FA.
    def public_cfg(self) -> dict:
        pub = CONFIG.get("public", {})
        return (pub.get(self.key) or {}) if pub.get("active") else {}

    def caddy_block(self) -> str:
        h = self.public_cfg()
        if not h.get("domain"):
            return ""
        return public_block(h["domain"], int(h["port"]), h.get("https", True))

    def _tell(self, domain: str):
        """Scrie (sau șterge) numele public; aplicația îl citește la următoarea cerere, fără repornire."""
        d = self.find_dir()
        if not d:
            return
        p = Path(d) / "data" / "public.json"
        if not domain:
            p.unlink(missing_ok=True)
            return
        from . import webguard
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"domain": domain, "port": webguard.port(domain)}), encoding="utf-8")
        os.replace(tmp, p)

    def sync(self):
        h = self.public_cfg()
        try:
            self._tell(h["domain"] if h.get("domain") and not h.get("pending") else "")
        except OSError:
            pass

    def resume(self):
        """La pornirea panoului: o activare întreruptă de repornire se anulează; altfel doar reamintim starea."""
        if self.public_cfg().get("pending"):
            self._undo()
        else:
            self.sync()

    def public_status(self) -> dict:
        from . import publicaccess, webguard, website
        pub, h, d = CONFIG.get("public", {}), self.public_cfg(), self.find_dir()
        name = self.cfg(d)["name"] if d else ""
        base = name.split(".", 1)[1] if name.count(".") >= 2 else "esurvey.ro"
        out = {**self._pub, "panel": bool(pub.get("active")) and not pub.get("pending"), "domain": h.get("domain", ""), 
               "suggest": f"{self.suggest}.{base}", "cert": None, "public_ip": ""}
        try:
            out["public_ip"] = website.public_ip()
        except Exception:  # noqa: BLE001
            pass
        if h.get("domain"):
            out["url"] = webguard.url(h["domain"])
            if not h.get("pending"):
                out["cert"] = publicaccess.cert_for(h["domain"], webguard.port(h["domain"]))
        return out

    def enable_public(self, domain: str, user: str):
        from . import publicaccess, website
        from .updater import newer
        pub = CONFIG.get("public", {})
        if not pub.get("active") or pub.get("pending"):
            raise AppError(f"Activează întâi adresa publică a panoului (din Setări): {self.name} folosește același server web.")
        if self._pub["running"] or publicaccess._state().get("running") or any_public_running():
            raise AppError("O schimbare este deja în curs.")
        if self.public_cfg().get("domain"):
            raise AppError("Accesul din internet e deja activ. Oprește-l întâi ca să schimbi adresa.")
        domain = publicaccess._clean_domain(domain)
        if not publicaccess.DOMAIN_RE.match(domain):
            raise AppError(f"Domeniu invalid (ex: {self.suggest}.esurvey.ro).")
        used = {**{n: "site-ul firmei" for n in website.names()}, **used_domains(exclude=self.key)}
        if domain in used:
            raise AppError(f"Numele acesta e folosit de {used[domain]}. {self.name} are nevoie de un nume al lui (ex: {self.suggest}.esurvey.ro).")
        d = self.find_dir()
        if not d:
            raise AppError(f"Nu găsesc {self.name} pe acest server.")
        ver = self.version_on_disk(d)
        if newer(self.min_public, ver):
            raise AppError(f"Actualizează întâi {self.name}: accesul din internet cere versiunea {self.min_public} (instalată: {ver}).")
        c = self.cfg(d)
        if domain == c["name"].lower():
            raise AppError(f"{domain} e adresa din birou. Alege alt nume pentru internet (ex: {self.suggest}.esurvey.ro), ca să rămână și ea valabilă.")
        run = (self.health(c["port"], c["https"]) or {}).get("version")
        if not run:
            raise AppError(f"{self.name} nu răspunde acum; pornește-l și încearcă din nou.")
        if newer(self.min_public, str(run)):
            raise AppError(f"{self.name} rulează încă versiunea {run}; repornește-l după actualizare și încearcă din nou.")
        owner = publicaccess._port_owner(443)
        if owner and owner.lower() not in ("caddy.exe", "caddy"):
            raise AppError(f"Portul 443 e folosit de „{owner}”.")
        ips, me = self._dns(domain), website.public_ip()
        if not ips or (me and me not in ips):
            raise AppError(f"{domain} " + (f"indică spre {', '.join(ips)}" if ips else "nu există încă în DNS")
                           + f". Fă în ClouDNS o înregistrare A: {domain} → {me or 'IP-ul public al serverului'}, apoi încearcă din nou peste câteva minute.")
        pub[self.key] = {"domain": domain, "port": c["port"], "https": c["https"], "pending": True}
        save_config(CONFIG)
        try:
            website.reload()
        except Exception as e:  # noqa: BLE001
            self._undo()
            raise AppError(f"Serverul web nu a acceptat configurația: {e}"[:400]) from None
        self._pub.update(running=True, step=f"Cer certificat Let's Encrypt pentru {domain}… (până la 2 minute)", error=None)
        threading.Thread(target=self._finish_public, args=(domain, user), daemon=True, name=f"{self.key}-public").start()

    @staticmethod
    def _dns(domain: str) -> list:
        try:
            return sorted({a[4][0] for a in socket.getaddrinfo(domain, None, socket.AF_INET)})
        except OSError:
            return []

    def _undo(self):
        from . import website
        CONFIG.get("public", {}).pop(self.key, None)
        save_config(CONFIG)
        self.sync()
        try:
            website.reload()
        except Exception:  # noqa: BLE001
            pass

    def _finish_public(self, domain: str, user: str):
        from . import publicaccess, webguard
        err = None
        try:
            port, end = webguard.port(domain), time.time() + publicaccess.CERT_WAIT
            while not (real := publicaccess.cert_for(domain, port).get("real")) and time.time() < end:
                time.sleep(5)
            if real:
                CONFIG["public"][self.key]["pending"] = False
                save_config(CONFIG)
                self._tell(domain)
                publicaccess._audit(user, f"{self.name}: acces din internet activat", webguard.url(domain))
            else:
                tail = publicaccess._caddy_log_tail()
                err = f"Nu am obținut certificat pentru {domain}; accesul din internet a rămas oprit." + (f" Mesaj Caddy: {tail}" if tail else "")
        except Exception as e:  # noqa: BLE001
            err = f"Activarea nu a reușit: {e}"
        if err:
            self._undo()
            publicaccess._audit(user, f"{self.name}: acces din internet neactivat", err[:300])
        self._pub.update(running=False, step="", error=err and err[:900])

    def disable_public(self, user: str):
        from . import publicaccess
        if self._pub["running"]:
            raise AppError("O schimbare este deja în curs.")
        dom = self.public_cfg().get("domain")
        if not dom:
            raise AppError("Accesul din internet nu este activ.")
        self._undo()                       # întâi aplicația refuză, apoi numele dispare și din serverul web
        self._pub.update(error=None)
        publicaccess._audit(user, f"{self.name}: acces din internet oprit", dom)


# ====================================================================== registrul aplicațiilor
APPS: dict[str, Companion] = {}


def register(app: Companion) -> Companion:
    APPS[app.key] = app
    return app


def apps() -> list:
    """Aplicațiile cunoscute. Modulele lor se înregistrează la import; le importăm aici ca nimeni să nu le uite."""
    from . import dosare
    return [dosare.APP, *(a for a in APPS.values() if a is not dosare.APP)]


def all_known_dirs() -> list:
    return [d for a in apps() for d in a.known_dirs()]


def used_domains(exclude: str = "") -> dict:
    """Numele publice ocupate: ale panoului, ale AI Hub-ului și ale celorlalte aplicații. {nume: cine îl folosește}."""
    pub = CONFIG.get("public", {})
    out = {d: "panou" for d in [pub.get("domain"), *pub.get("extra", [])] if d}
    if (pub.get("hub") or {}).get("domain"):
        out[pub["hub"]["domain"]] = "eSurvey AI Hub"
    if (pub.get("ark") or {}).get("domain"):
        out[pub["ark"]["domain"]] = "ARK Manager"
    for a in apps():
        if a.key != exclude and (pub.get(a.key) or {}).get("domain"):
            out[pub[a.key]["domain"]] = a.name
    return out


def any_public_running() -> bool:
    from . import arkpublic, hubpublic
    return bool(hubpublic._st.get("running") or arkpublic._st["running"]) or any(a._pub["running"] for a in apps())


def caddy_blocks() -> str:
    return "".join(a.caddy_block() for a in apps())


def sync_all():
    for a in apps():
        a.sync()


def resume_all():
    for a in apps():
        try:
            a.resume()
        except Exception:  # noqa: BLE001
            pass


def ports() -> set:
    """Porturile aplicațiilor (cel din config sau cel implicit), rezervate și când aplicația e oprită."""
    out = set()
    for a in apps():
        try:
            d = a.find_dir()
            out.add(a.cfg(d)["port"] if d else a.default_port)
        except Exception:  # noqa: BLE001
            out.add(a.default_port)
    return out
