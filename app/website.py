"""Site web: configurare Caddy (HTTPS automat), stare, certificat, DNS, statistici vizitatori,
publicare versiuni noi și cererile de ofertă trimise din formularul site-ului.

Rulare din linie de comandă (folosit de instalare-site.ps1):
    python -m app.website --write-caddyfile
"""
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import psutil

from . import cloudips
from .config import BASE_DIR, CONFIG, DATA_DIR, IS_WINDOWS, read_json, write_json

_VSALT = secrets.token_bytes(16)
DEFAULT_SITE = {
    "domain": "www.esurvey.ro",          # adresa principală
    "aliases": ["esurvey.ro"],            # redirecționate spre cea principală
    "direct": [],                         # afișează site-ul direct (fără redirecționare), ex: esrv.go.ro
    "email": "igm@esurvey.ro",           # pentru certificatele Let's Encrypt
    "root": "site/www",
    "caddy_dir": "caddy",
    "task": "ServerManager-Web",
    "public_ip": "",                       # opțional; altfel se află automat
    "enabled": False,                      # site-ul e servit doar după ce îl activezi (după schimbarea DNS)
}
OFFERS_FILE = DATA_DIR / "oferte.json"
VERSIONS_DIR = BASE_DIR / "site" / "versiuni"
_lock = threading.Lock()


class SiteError(Exception):
    pass


def cfg() -> dict:
    s = dict(DEFAULT_SITE)
    s.update(CONFIG.get("site", {}))
    return s


def _abs(p: str) -> Path:
    path = Path(p)
    return path if path.is_absolute() else BASE_DIR / path


def root_dir() -> Path:
    return _abs(cfg()["root"])


def caddy_dir() -> Path:
    return _abs(cfg()["caddy_dir"])


def caddy_exe() -> Path:
    return caddy_dir() / ("caddy.exe" if IS_WINDOWS else "caddy")


# ================================================================ Caddyfile
def names() -> list:
    """Numele site-ului firmei, toate pe portul 443."""
    s = cfg()
    return [d for d in [s.get("domain"), *s.get("aliases", []), *s.get("direct", [])] if d]


# De la 2.11, Caddy trimite aplicațiilor cu HTTPS numele „127.0.0.1” în loc de cel cerut de browser, iar ele nu ar mai ști că
# cererea vine din internet (după nume cer codul 2FA). De aceea numele cerut se transmite mereu, explicit.
KEEP_HOST = "header_up Host {hostport}"
MODERN = (2, 11)


def _modern() -> bool:
    """Caddy-ul instalat e destul de nou pentru canalul de administrare închis și pentru cheia dintre el și panou?"""
    if _ver_force["modern"] is not None:
        return _ver_force["modern"]
    v = caddy_version()
    return not v or tuple(int(x) for x in re.findall(r"\d+", v)[:2]) >= MODERN


def _admin() -> str:
    """Prin canalul de administrare se poate schimba toată configurația, iar Caddy rulează ca SYSTEM. Pe portul 2019 îl putea
    folosi orice program de pe server; ca fișier în data\\, doar SYSTEM și administratorii."""
    return "unix/" + (DATA_DIR / "caddy.sock").as_posix() if _modern() else "localhost:2019"


def _panel_upstream() -> tuple[str, str]:
    """Adresa internă a panoului și opțiunile legăturii: numele cerut, cheia prin care panoul recunoaște serverul web și, dacă
    panoul folosește HTTPS cu certificat propriu, acceptarea lui."""
    from .auth import PROXY_KEY_FILE, proxy_key
    panel = f"{'https' if CONFIG['tls'] else 'http'}://127.0.0.1:{CONFIG['port']}"
    opts = f"\n\t\t\t{KEEP_HOST}"
    if _modern():
        proxy_key()
        opts += f"\n\t\t\theader_up X-SM-Proxy {{file.{PROXY_KEY_FILE.as_posix()}}}"
    if CONFIG["tls"]:
        opts += "\n\t\t\ttransport http {\n\t\t\t\ttls_insecure_skip_verify\n\t\t\t}"
    return panel, opts


def _site_block() -> str:
    s = cfg()
    root = root_dir().as_posix()
    logs = (caddy_dir() / "logs" / "access.log").as_posix()
    panel, tls_skip = _panel_upstream()
    direct = [d for d in s.get("direct", []) if d and d != s["domain"]]
    aliases = [a for a in s["aliases"] if a and a != s["domain"] and a not in direct]
    redirect = ""
    if aliases:
        redirect = f"{', '.join(aliases)} {{\n\tredir https://{s['domain']}{{uri}} permanent\n}}\n\n"
    return f"""{redirect}{", ".join([s['domain']] + direct)} {{
\troot * {root}
\tencode zstd gzip

\theader {{
\t\tStrict-Transport-Security "max-age=31536000"
\t\tX-Content-Type-Options "nosniff"
\t\tX-Frame-Options "SAMEORIGIN"
\t\tReferrer-Policy "strict-origin-when-cross-origin"
\t\t-Server
\t}}

\t@static path *.jpg *.jpeg *.png *.webp *.svg *.css *.js *.woff2 *.ico
\theader @static Cache-Control "public, max-age=604800"

\t# formularul de ofertă al site-ului ajunge în Server Manager
\thandle /api/oferta {{
\t\trewrite * /public/oferta
\t\treverse_proxy {panel} {{{tls_skip}
\t\t}}
\t}}

\thandle {{
\t\tfile_server
\t}}

\thandle_errors {{
\t\t@notfound expression `{{err.status_code}} == 404`
\t\thandle @notfound {{
\t\t\trewrite * /404.html
\t\t\tfile_server
\t\t}}
\t\thandle {{
\t\t\trespond "{{err.status_code}} {{err.status_text}}"
\t\t}}
\t}}

\tlog {{
\t\toutput file {logs} {{
\t\t\troll_size 20MiB
\t\t\troll_keep 30
\t\t}}
\t\tformat json
\t}}
}}
"""


def _panel_block() -> str:
    """Panoul Server Manager la adresa publică (ex: panou.esurvey.ro), cu certificat Let's Encrypt. Fără port unde se poate;
    pe portul panoului rămân trecerea de la adresa veche, numele folosite și de site și adresele IP din birou."""
    pub = CONFIG.get("public", {})
    if not pub.get("active"):
        return ""
    from . import arkpublic, companion, hubpublic, webguard
    panel, tls_skip = _panel_upstream()
    port = int(pub["port"])
    proxy = f"""\t@intern path /public/*
\trespond @intern 404
\treverse_proxy {panel} {{{tls_skip}
\t}}
"""
    lan = [ip for ip in pub.get("lan_ips", []) if ip]
    lan_block = ""
    if lan:   # rezervă pentru rețeaua biroului (certificat local, cu avertizare în browser)
        lan_block = f"""
{", ".join(f"{ip}:{port}" for ip in lan)} {{
\ttls internal
{proxy}}}
"""
    names = [pub["domain"]] + [d for d in pub.get("extra", []) if d and d != pub["domain"]]
    front = [d for d in names if port != webguard.FRONT and webguard.port(d) == webguard.FRONT]
    rest = [d for d in names if d not in front]
    blocks = ""
    if front:
        blocks += f"\n{', '.join(front)} {{\n{webguard.lines(port)}{proxy}}}\n\n{', '.join(f'{d}:{port}' for d in front)} {{\n{companion.MOVED}{proxy}}}\n"
    if rest:
        blocks += f"\n{', '.join(f'{d}:{port}' for d in rest)} {{\n{proxy}}}\n"
    return f"""{blocks}{lan_block}{hubpublic.caddy_block()}{companion.caddy_blocks()}{arkpublic.caddy_block()}"""


def caddyfile() -> str:
    s = cfg()
    blocks = _site_block() if s.get("enabled") else ""
    clog = (caddy_dir() / "logs" / "caddy.log").as_posix()
    # Din birou, panoul e deschis și după IP (ex. https://192.168.50.101:8443). Browserul nu trimite nume (SNI) când
    # adresa e un IP, iar fără „default_sni” Caddy nu știe ce certificat să dea și închide conexiunea (pagină goală).
    # skip_install_trust: Caddy nu-și adaugă autoritatea locală în certificatele de încredere ale serverului.
    pub = CONFIG.get("public", {})
    lan = [ip for ip in pub.get("lan_ips", []) if ip] if pub.get("active") else []
    extra = f"\tdefault_sni {lan[0]}\n\tskip_install_trust\n" if lan else ""
    from . import webguard
    blocks += _panel_block()
    return f"""# Generat automat de Server Manager — modificările manuale se pierd la salvarea setărilor din panou.
{{
\temail {s['email']}
{extra}\tadmin {_admin()}
\tlog {{
\t\toutput file {clog} {{
\t\t\troll_size 5MiB
\t\t\troll_keep 3
\t\t}}
\t}}
}}

{webguard.snippets(blocks)}{blocks}"""


def write_caddyfile() -> Path:
    d = caddy_dir()
    (d / "logs").mkdir(parents=True, exist_ok=True)
    path = d / "Caddyfile"
    path.write_text(caddyfile(), encoding="utf-8")
    return path


def save_settings(d: dict):
    import re
    dom_re = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
    domain = (d.get("domain") or "").strip().lower()
    aliases = [a.strip().lower() for a in (d.get("aliases") or []) if a.strip()]
    direct = [a.strip().lower() for a in (d.get("direct") or []) if a.strip()]
    aliases = [a for a in aliases if a not in direct]
    email = (d.get("email") or "").strip()
    if not dom_re.match(domain) or any(not dom_re.match(a) for a in aliases + direct):
        raise SiteError("Domeniu invalid (ex: www.esurvey.ro).")
    from . import companion
    used = {n: w for n, w in companion.used_domains().items() if w != "panou"}         # panoul are alt port
    for n in (domain, *aliases, *direct):
        if n in used:
            raise SiteError(f"{n} e folosit de {used[n]}.")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", email, re.I):
        raise SiteError("Email invalid.")
    pip = (d.get("public_ip") or "").strip()
    if pip:
        try:
            import ipaddress
            ipaddress.ip_address(pip)
        except ValueError:
            raise SiteError("IP public invalid.")
    from .config import save_config
    site = cfg()
    site.update(domain=domain, aliases=aliases, direct=direct, email=email, public_ip=pip, enabled=bool(d.get("enabled", site.get("enabled"))))
    CONFIG["site"] = site
    save_config(CONFIG)
    write_caddyfile()
    if IS_WINDOWS and caddy_exe().exists():
        ensure_running() if (site["enabled"] or CONFIG.get("public", {}).get("active")) else (reload() if is_running() else None)


# ================================================================ control server web
CADDY_VERSION = "2.11.9"
CADDY_SHA256 = "ad93112d335ee687100c4c9f11bced16ca590377976b7fe7883882b9e797e472"  # caddy_2.11.9_windows_amd64.zip
_caddy_install = {"running": False, "step": "", "error": None}
_ver = {"key": None, "v": ""}
_ver_force = {"modern": None}


def caddy_install_state() -> dict:
    return dict(_caddy_install, installed=caddy_exe().exists())


def caddy_version() -> str:
    """Versiunea instalată („2.11.9”); gol dacă nu e instalat sau nu răspunde."""
    p = caddy_exe()
    try:
        st = p.stat()
    except OSError:
        return ""
    key = (str(p), st.st_mtime_ns, st.st_size)
    if _ver["key"] != key:
        try:
            m = re.search(r"v?(\d+\.\d+\.\d+)", _run([str(p), "version"], timeout=20))
        except (SiteError, OSError, subprocess.SubprocessError):
            return _ver["v"] if _ver["key"] and _ver["key"][0] == str(p) else ""
        _ver.update(key=key, v=m.group(1) if m else "")
    return _ver["v"]


def caddy_update() -> dict:
    from .updater import newer
    v = caddy_version()
    return {"version": v, "latest": CADDY_VERSION, "update": bool(v and newer(CADDY_VERSION, v)),
            **{k: _caddy_install[k] for k in ("running", "step", "error")}}


def _download_caddy(d) -> bytes:
    """Descarcă arhiva Caddy și îi verifică amprenta SHA-256. Dacă Python nu poate verifica certificatul
    (Windows proaspăt instalat, fără certificatele rădăcină aduse încă), descarcă prin PowerShell, care folosește
    verificarea Windows și își aduce singur certificatele lipsă."""
    url = f"https://github.com/caddyserver/caddy/releases/download/v{CADDY_VERSION}/caddy_{CADDY_VERSION}_windows_amd64.zip"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ServerManager"})
        with urllib.request.urlopen(req, timeout=300) as r:
            data = r.read(100 * 1024 * 1024)
    except Exception as e:  # noqa: BLE001 — orice eroare de rețea/certificat: încercăm calea Windows
        from .winops import WinOpsError, ps
        tmp = d / "caddy-download.zip"
        try:
            ps(r"""
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 -bor [Net.SecurityProtocolType]::Tls13
Invoke-WebRequest -UseBasicParsing -Uri $env:SM_URL -OutFile $env:SM_OUT -TimeoutSec 300 -UserAgent 'ServerManager'
""", {"URL": url, "OUT": str(tmp)}, timeout=330)
            data = tmp.read_bytes()
        except (WinOpsError, OSError) as e2:
            raise SiteError(f"Nu am putut descărca serverul web. Python: {e} · Windows: {e2}"[:400]) from e2
        finally:
            tmp.unlink(missing_ok=True)
    if hashlib.sha256(data).hexdigest() != CADDY_SHA256:
        raise SiteError("Arhiva serverului web descărcată nu are amprenta așteptată — nu o instalez.")
    return data


def _unpack(data: bytes, to: Path):
    import zipfile
    with zipfile.ZipFile(io.BytesIO(data)) as z, z.open("caddy.exe") as src, open(to, "wb") as out:
        shutil.copyfileobj(src, out)


def _wait(cond, sec: float) -> bool:
    end = time.time() + sec
    while not cond():
        if time.time() > end:
            return False
        time.sleep(0.5)
    return True


def _listens(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            return True
    except OSError:
        return False


def _healthy(ports: list) -> bool:
    """Rulează, ascultă pe toate porturile pe care le avea și primește comenzi."""
    if not _wait(lambda: is_running() and all(_listens(p) for p in ports), 40):
        return False
    try:
        _run([str(caddy_exe()), "reload", "--config", "Caddyfile", "--adapter", "caddyfile"])
        return True
    except (SiteError, OSError, subprocess.SubprocessError):
        return False


def upgrade_caddy(user: str, wait: bool = False):
    """Trece serverul web la versiunea verificată a panoului. Site-ul și adresele publice se întrerup câteva secunde. Dacă
    versiunea nouă nu pornește cu configurația de acum, revine singur la cea veche."""
    if not IS_WINDOWS:
        raise SiteError("Disponibil doar pe Windows.")
    if not caddy_update()["update"]:
        raise SiteError("Serverul web e deja la zi.")
    with _lock:
        if _caddy_install["running"]:
            raise SiteError("Instalarea serverului web rulează deja.")
        _caddy_install.update(running=True, step=f"Descarc Caddy {CADDY_VERSION}…", error=None)
    t = threading.Thread(target=_upgrade, args=(user, caddy_version()), daemon=True, name="caddy-upgrade")
    t.start()
    if wait:
        t.join()
        if _caddy_install["error"]:
            raise SiteError(_caddy_install["error"])


def _upgrade(user: str, old: str):
    from .auth import audit, forget_proxy
    exe, new, prev = caddy_exe(), caddy_dir() / "caddy.nou.exe", caddy_dir() / "caddy.vechi.exe"
    swapped = False
    try:
        _unpack(_download_caddy(caddy_dir()), new)
        _caddy_install["step"] = "Verific configurația cu versiunea nouă…"
        test = caddy_dir() / "Caddyfile.proba"
        try:
            _ver_force["modern"] = True
            test.write_text(caddyfile(), encoding="utf-8")
        finally:
            _ver_force["modern"] = None
        try:
            _run([str(new), "validate", "--config", test.name, "--adapter", "caddyfile"])
        finally:
            test.unlink(missing_ok=True)
        was = is_running()
        ports = [p for p in dict.fromkeys([80, 443, int(CONFIG.get("public", {}).get("port") or 443)]) if was and _listens(p)]
        _caddy_install["step"] = "Repornesc serverul web cu versiunea nouă… (câteva secunde)"
        if was:
            control("stop")
            if not _wait(lambda: not is_running(), 20):
                raise SiteError("Serverul web nu s-a oprit.")
        prev.unlink(missing_ok=True)
        os.replace(exe, prev)
        swapped = True
        os.replace(new, exe)
        write_caddyfile()
        if was:
            control("start")
            if not _healthy(ports):
                raise SiteError(f"Versiunea {CADDY_VERSION} nu a pornit cum trebuie.")
        _caddy_install["step"] = "Gata."
        audit(user, "site web: server web actualizat", f"Caddy {old} → {CADDY_VERSION}")
    except Exception as e:  # noqa: BLE001
        msg = str(e)[:300]
        try:
            if swapped:
                control("stop")
                _wait(lambda: not is_running(), 20)
                os.replace(prev, exe)
                forget_proxy()
                write_caddyfile()
                msg += f" Am revenit la {old}."
            if not is_running():
                control("start")
        except Exception as e2:  # noqa: BLE001
            msg += f" Revenirea nu a reușit: {e2}"[:300]
        _caddy_install["error"] = msg
        audit(user, "site web: actualizarea serverului web a eșuat", msg, ok=False)
    finally:
        new.unlink(missing_ok=True)
        _caddy_install["running"] = False


def _recover():
    """Panoul s-a oprit exact cât schimba programul: punem la loc versiunea veche."""
    prev = caddy_dir() / "caddy.vechi.exe"
    if not caddy_exe().exists() and prev.exists() and not _caddy_install["running"]:
        os.replace(prev, caddy_exe())


def install_caddy(wait: bool = False):
    """Descarcă și instalează Caddy (serverul web cu HTTPS automat) și sarcina Windows care îl pornește."""
    if not IS_WINDOWS:
        raise SiteError("Disponibil doar pe Windows.")
    if _caddy_install["running"]:
        raise SiteError("Instalarea serverului web rulează deja.")
    _caddy_install.update(running=True, step="Descarc serverul web (Caddy)…", error=None)

    def run():
        import zipfile
        from .winops import WinOpsError, ps
        try:
            d = caddy_dir()
            (d / "logs").mkdir(parents=True, exist_ok=True)
            if not caddy_exe().exists():
                data = _download_caddy(d)
                _unpack(data, caddy_exe())
            _caddy_install["step"] = "Configurez serverul web…"
            write_caddyfile()
            _ensure_404()
            _run([str(caddy_exe()), "validate", "--config", "Caddyfile", "--adapter", "caddyfile"])
            ps(r"""
$exe = $env:SM_EXE; $dir = $env:SM_DIR
foreach ($r in @(@('ServerManager-Web-HTTP','TCP',80,'Site web (HTTP)'), @('ServerManager-Web-HTTPS','TCP',443,'Site web (HTTPS)'), @('ServerManager-Web-HTTP3','UDP',443,'Site web (HTTP/3)'))) {
  Remove-NetFirewallRule -Name $r[0] -ErrorAction SilentlyContinue
  New-NetFirewallRule -Name $r[0] -DisplayName $r[3] -Direction Inbound -Action Allow -Protocol $r[1] -LocalPort $r[2] -Profile Any | Out-Null
}
$a = New-ScheduledTaskAction -Execute $exe -Argument 'run --config Caddyfile --adapter caddyfile' -WorkingDirectory $dir
$t = New-ScheduledTaskTrigger -AtStartup
$p = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$s = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $env:SM_T -Action $a -Trigger $t -Principal $p -Settings $s -Force | Out-Null
""", {"EXE": str(caddy_exe()), "DIR": str(caddy_dir()), "T": cfg()["task"]}, timeout=120)
            _caddy_install.update(step="Gata.")
        except (WinOpsError, SiteError, OSError, zipfile.BadZipFile) as e:
            _caddy_install["error"] = str(e)[:400]
        except Exception as e:
            _caddy_install["error"] = f"Eroare la instalarea serverului web: {e}"[:400]
        finally:
            _caddy_install["running"] = False

    if wait:
        run_thread = threading.Thread(target=run, daemon=True)
        run_thread.start()
        run_thread.join()
        if _caddy_install["error"]:
            raise SiteError(_caddy_install["error"])
    else:
        threading.Thread(target=run, daemon=True).start()


def ensure_running():
    """Pornește Caddy dacă nu rulează, altfel îi reîncarcă configurația."""
    _recover()
    write_caddyfile()
    if is_running():
        reload()
    else:
        control("start")


def is_running() -> bool:
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() in ("caddy.exe", "caddy"):
            return True
    return False


def _run(args, timeout=60):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run(args, capture_output=True, timeout=timeout, cwd=str(caddy_dir()), creationflags=flags)
    out = (r.stdout + r.stderr).decode("utf-8", errors="replace")
    if r.returncode != 0:
        lines = [l for l in out.splitlines() if l.strip()]
        raise SiteError(" ".join(lines[-3:])[:600] or "Eroare la rularea Caddy")
    return out


def reload():
    if not caddy_exe().exists():
        raise SiteError("Serverul web nu este instalat. Rulează instalare-site.ps1.")
    write_caddyfile()
    _run([str(caddy_exe()), "reload", "--config", "Caddyfile", "--adapter", "caddyfile"])


def control(action: str):
    from .winops import WinOpsError, ps
    if not IS_WINDOWS:
        raise SiteError("Disponibil doar pe Windows.")
    task = cfg()["task"]
    try:
        if action == "start":
            ps("Start-ScheduledTask -TaskName $env:SM_T", {"T": task})
        elif action == "stop":
            ps("Stop-ScheduledTask -TaskName $env:SM_T; Get-Process caddy -ErrorAction SilentlyContinue | Stop-Process -Force", {"T": task})
        elif action == "restart":
            ps("Stop-ScheduledTask -TaskName $env:SM_T; Get-Process caddy -ErrorAction SilentlyContinue | Stop-Process -Force;"
               "Start-Sleep -Seconds 1; Start-ScheduledTask -TaskName $env:SM_T", {"T": task})
        elif action == "reload":
            reload()
        else:
            raise SiteError("Acțiune necunoscută")
    except WinOpsError as e:
        raise SiteError(str(e))


# ================================================================ certificat, DNS
_cache: dict[str, tuple[float, object]] = {}


def _cached(key, ttl, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    v = fn()
    _cache[key] = (time.time(), v)
    return v


def cert_info() -> dict:
    def load():
        from cryptography import x509
        dom = cfg()["domain"]
        try:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            with socket.create_connection(("127.0.0.1", 443), timeout=3) as sock:
                with ctx.wrap_socket(sock, server_hostname=dom) as s:
                    der = s.getpeercert(binary_form=True)
            c = x509.load_der_x509_certificate(der)
            issuer = c.issuer.rfc4514_string()
            org = next((a.value for a in c.issuer if a.oid.dotted_string == "2.5.4.10"), issuer)
            exp = c.not_valid_after_utc if hasattr(c, "not_valid_after_utc") else c.not_valid_after
            days = (exp.replace(tzinfo=None) - datetime.utcnow()).days
            return {"ok": True, "issuer": org, "expires": exp.strftime("%Y-%m-%d"), "days": days,
                    "valid": "Let's Encrypt" in org or "ZeroSSL" in org or "Google Trust" in org}
        except Exception as e:
            return {"ok": False, "error": str(e)[:200]}
    return _cached("cert", 300, load)


def public_ip() -> str:
    pip = cfg().get("public_ip")
    if pip:
        return pip

    def load():
        for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
            try:
                with urllib.request.urlopen(url, timeout=5) as r:
                    return r.read().decode().strip()
            except Exception:
                continue
        return ""
    return _cached("pip", 3600, load)


def dns_check() -> dict:
    def load():
        s = cfg()
        me = public_ip()
        out = []
        for d in [s["domain"]] + s.get("direct", []) + s["aliases"]:
            try:
                ips = sorted({a[4][0] for a in socket.getaddrinfo(d, 443, proto=socket.IPPROTO_TCP)})
            except socket.gaierror:
                ips = []
            out.append({"domain": d, "ips": ips, "ok": bool(me) and me in ips})
        return {"public_ip": me, "domains": out}
    return _cached("dns", 120, load)


# ================================================================ statistici vizitatori
BOT_WORDS = ("bot", "spider", "crawl", "slurp", "curl", "wget", "python", "go-http", "headless", "scan", "facebookexternalhit", "preview")
PAGE_EXT = ("", ".html", ".htm")


def _log_files() -> list[Path]:
    d = caddy_dir() / "logs"
    if not d.exists():
        return []
    return sorted(d.glob("access*.log"), key=lambda p: p.stat().st_mtime)


def _device(ua: str) -> str:
    u = ua.lower()
    if "ipad" in u or "tablet" in u:
        return "Tabletă"
    if "mobi" in u or "android" in u or "iphone" in u:
        return "Telefon"
    return "Calculator"


def _source(ref: str, own: set[str]) -> str:
    if not ref:
        return "Direct"
    host = (urlsplit(ref).hostname or "").lower()
    if not host or host in own or host == "localhost":
        return ""
    try:
        import ipaddress
        if ipaddress.ip_address(host).is_private:
            return ""     # din rețeaua locală
    except ValueError:
        pass
    for key, name in (("google.", "Google"), ("bing.", "Bing"), ("facebook.", "Facebook"), ("instagram.", "Instagram"),
                      ("whatsapp", "WhatsApp"), ("yahoo.", "Yahoo"), ("duckduckgo", "DuckDuckGo"), ("linkedin", "LinkedIn")):
        if key in host:
            return name
    return host.removeprefix("www.")


def stats(days: int = 30) -> dict:
    def load():
        s = cfg()
        own = {s["domain"], *s.get("direct", []), *s["aliases"]}
        pub = CONFIG.get("public", {})
        own |= {d for d in [pub.get("domain"), *pub.get("extra", [])] if d}
        try:
            me = public_ip()
            if me:
                own.add(me)
        except Exception:
            pass
        since = time.time() - days * 86400
        per_day_views = Counter()
        per_day_visitors = defaultdict(set)
        pages, sources, devices, notfound, cloud = Counter(), Counter(), Counter(), Counter(), Counter()
        recent = []
        total_bytes = 0
        for f in _log_files():
            if f.stat().st_mtime < since:
                continue
            try:
                fh = open(f, "r", encoding="utf-8", errors="replace")
            except OSError:
                continue
            with fh:
                for line in fh:
                    try:
                        e = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    ts = e.get("ts", 0)
                    if ts < since:
                        continue
                    req = e.get("request", {})
                    hdr = req.get("headers", {})
                    ua = (hdr.get("User-Agent") or [""])[0]
                    status = e.get("status", 0)
                    total_bytes += e.get("size", 0) or 0
                    path = urlsplit(req.get("uri", "/")).path
                    if path.startswith("/.well-known/"):
                        continue   # verificările Let's Encrypt și alte cereri tehnice, nu vizitatori
                    if status == 404:
                        notfound[path] += 1
                    if req.get("method") != "GET" or status not in (200, 304):
                        continue
                    if any(w in ua.lower() for w in BOT_WORDS) or not ua:
                        continue
                    ext = os.path.splitext(path)[1].lower()
                    if ext not in PAGE_EXT:
                        continue
                    ip = req.get("client_ip") or req.get("remote_ip", "")
                    prov = cloudips.provider(ip)
                    if prov:
                        cloud[prov] += 1   # roboți găzduiți în cloud (chiar dacă se prezintă ca browser)
                        continue
                    day = datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
                    # identificator de vizitator doar pentru numărare: cheie aleatoare pe proces, nu se poate lega de IP
                    vid = hmac.new(_VSALT, f"{day}|{ip}|{ua}".encode(), hashlib.sha256).hexdigest()[:16]
                    page = "/" if path in ("", "/", "/index.html") else path
                    per_day_views[day] += 1
                    per_day_visitors[day].add(vid)
                    pages[page] += 1
                    src = _source((hdr.get("Referer") or [""])[0], own)
                    if src:
                        sources[src] += 1
                    devices[_device(ua)] += 1
                    recent.append({"time": datetime.fromtimestamp(ts).isoformat(timespec="seconds"), "page": page,
                                   "ip": ip, "device": _device(ua), "source": src or "Intern"})
        today = datetime.now().date()
        series = []
        for i in range(days - 1, -1, -1):
            d = (today - timedelta(days=i)).strftime("%Y-%m-%d")
            series.append({"day": d, "views": per_day_views.get(d, 0), "visitors": len(per_day_visitors.get(d, ()))})
        all_visitors = set().union(*per_day_visitors.values()) if per_day_visitors else set()
        t = today.strftime("%Y-%m-%d")
        week = {(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)}
        return {
            "series": series,
            "today": {"views": per_day_views.get(t, 0), "visitors": len(per_day_visitors.get(t, ()))},
            "week": {"views": sum(per_day_views[d] for d in week),
                     "visitors": len(set().union(*[per_day_visitors.get(d, set()) for d in week]))},
            "period": {"views": sum(per_day_views.values()), "visitors": len(all_visitors), "bytes": total_bytes},
            "pages": [{"page": p, "views": c} for p, c in pages.most_common(20)],
            "sources": [{"source": p, "views": c} for p, c in sources.most_common(12)],
            "devices": [{"device": p, "views": c} for p, c in devices.most_common()],
            "notfound": [{"path": p, "count": c} for p, c in notfound.most_common(15)],
            "cloud": [{"provider": p, "views": c} for p, c in cloud.most_common()],
            "recent": recent[-200:][::-1],
            "has_logs": bool(_log_files()),
        }
    return _cached(f"stats{days}", 60, load)


# ================================================================ publicare versiuni
def _site_files_summary() -> dict:
    root = root_dir()
    n = size = 0
    last = 0.0
    if root.exists():
        for p in root.rglob("*"):
            if p.is_file():
                n += 1
                st = p.stat()
                size += st.st_size
                last = max(last, st.st_mtime)
    return {"files": n, "size": size, "modified": datetime.fromtimestamp(last).isoformat(timespec="minutes") if last else ""}


def versions() -> list[dict]:
    if not VERSIONS_DIR.exists():
        return []
    out = []
    for p in sorted(VERSIONS_DIR.glob("*.zip"), reverse=True):
        out.append({"name": p.name, "size": p.stat().st_size,
                    "created": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="minutes")})
    return out


def _snapshot(label: str) -> Path | None:
    root = root_dir()
    if not root.exists() or not any(root.iterdir()):
        return None
    VERSIONS_DIR.mkdir(parents=True, exist_ok=True)
    target = VERSIONS_DIR / f"{datetime.now().strftime('%Y-%m-%d_%H%M%S')}_{label}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p in root.rglob("*"):
            if p.is_file():
                z.write(p, p.relative_to(root).as_posix())
    for old in sorted(VERSIONS_DIR.glob("*.zip"), reverse=True)[15:]:
        old.unlink(missing_ok=True)
    return target


def _extract_to_root(data: bytes):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise SiteError("Fișierul nu este o arhivă .zip validă.")
    names = [n for n in z.namelist() if not n.endswith("/") and "__MACOSX" not in n]
    if not names:
        raise SiteError("Arhiva este goală.")
    # dacă totul e într-un singur dosar, îl „deschidem”
    prefix = ""
    tops = {n.split("/", 1)[0] for n in names}
    if len(tops) == 1 and all("/" in n for n in names):
        prefix = tops.pop() + "/"
    if (prefix + "index.html") not in names:
        raise SiteError("Arhiva trebuie să conțină index.html (la rădăcină sau într-un singur dosar).")
    total = sum(z.getinfo(n).file_size for n in names)
    if total > 500 * 1024 * 1024:
        raise SiteError("Arhiva depășește 500 MB după dezarhivare.")
    root = root_dir()
    tmp = root.parent / f".www_nou_{secrets.token_hex(3)}"
    tmp.mkdir(parents=True)
    try:
        for n in names:
            rel = n[len(prefix):]
            dest = (tmp / rel).resolve()
            if not str(dest).startswith(str(tmp.resolve()) + os.sep):
                raise SiteError(f"Cale nepermisă în arhivă: {n}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(n) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
        old = root.parent / f".www_vechi_{secrets.token_hex(3)}"
        if root.exists():
            root.rename(old)
        tmp.rename(root)
        shutil.rmtree(old, ignore_errors=True)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    _cache.clear()


def deploy(data: bytes) -> dict:
    with _lock:
        snap = _snapshot("inainte-de-publicare")
        _extract_to_root(data)
        _ensure_404()
        return {"backup": snap.name if snap else None, **_site_files_summary()}


def restore(name: str) -> dict:
    p = VERSIONS_DIR / Path(name).name
    if not p.exists() or p.suffix != ".zip":
        raise SiteError("Versiune inexistentă.")
    with _lock:
        data = p.read_bytes()
        _snapshot("inainte-de-restaurare")
        _extract_to_root(data)
        _ensure_404()
        return _site_files_summary()


def _ensure_404():
    """Adaugă o pagină 404 în stilul site-ului dacă versiunea publicată nu are."""
    p = root_dir() / "404.html"
    if p.exists():
        return
    p.write_text(PAGE_404, encoding="utf-8")


PAGE_404 = """<!DOCTYPE html>
<html lang="ro"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pagina nu există – eSurvey GeoControl</title><link rel="icon" href="/img/favicon-32.png"><link rel="stylesheet" href="/css/site.css">
<style>.nf{min-height:70vh;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:40px 20px}
.nf img{width:180px;height:auto;margin-bottom:24px}.nf h1{margin:0 0 10px}.nf p{margin:0 0 24px;opacity:.8}</style></head>
<body><main class="nf"><img src="/img/logo.png" alt="eSurvey GeoControl"><h1>Pagina nu a fost găsită</h1>
<p>Adresa accesată nu există sau a fost mutată.</p><a class="btn" href="/">Înapoi la prima pagină</a></main></body></html>
"""


def overview() -> dict:
    s = cfg()
    st = stats(30)
    offers = read_json(OFFERS_FILE, [])
    return {
        "installed": caddy_exe().exists(),
        "running": is_running(),
        "windows": IS_WINDOWS,
        "domain": s["domain"], "aliases": s["aliases"], "direct": s.get("direct", []), "email": s["email"], "public_ip_cfg": s.get("public_ip", ""),
        "enabled": bool(s.get("enabled")),
        "caddy": caddy_update(),
        "root": str(root_dir()),
        "site": _site_files_summary(),
        "today": st["today"], "week": st["week"],
        "offers_new": sum(1 for o in offers if not o.get("read")),
        "offers_total": len(offers),
    }


# ================================================================ cereri de ofertă
_offer_hits: dict[str, list[float]] = {}


def add_offer(ip: str, d: dict) -> None:
    now = time.time()
    with _lock:
        hits = [t for t in _offer_hits.get(ip, []) if now - t < 3600]
        if len(hits) >= 5:
            raise SiteError("Prea multe cereri. Vă rugăm să ne sunați.")
        hits.append(now)
        _offer_hits[ip] = hits
    if d.get("botcheck"):
        return  # robot: ignorăm în tăcere
    clean = lambda k, n: str(d.get(k) or "").strip()[:n]
    item = {
        "id": secrets.token_hex(5),
        "time": datetime.now().isoformat(timespec="seconds"),
        "name": clean("Nume", 120), "phone": clean("Telefon", 40), "email": clean("email", 160),
        "service": clean("Serviciu", 120), "message": clean("Mesaj", 4000), "ip": ip, "read": False,
    }
    if not item["name"] or not item["phone"]:
        raise SiteError("Completați numele și telefonul.")
    with _lock:
        offers = read_json(OFFERS_FILE, [])
        offers.insert(0, item)
        write_json(OFFERS_FILE, offers[:2000])


def list_offers() -> list[dict]:
    return read_json(OFFERS_FILE, [])


def update_offer(oid: str, action: str):
    with _lock:
        offers = read_json(OFFERS_FILE, [])
        if action == "delete":
            offers = [o for o in offers if o["id"] != oid]
        else:
            for o in offers:
                if o["id"] == oid:
                    o["read"] = action == "read"
        write_json(OFFERS_FILE, offers)


if __name__ == "__main__":
    if "--enable-site" in sys.argv:
        from .config import save_config
        site = cfg()
        site["enabled"] = True
        CONFIG["site"] = site
        save_config(CONFIG)
    if "--write-caddyfile" in sys.argv:
        print("Caddyfile scris în", write_caddyfile())
        _ensure_404()
