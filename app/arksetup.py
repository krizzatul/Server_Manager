"""Pregătirea serverului pentru ARK Server Manager după o reinstalare de Windows: verifică ce lipsește, pune la loc
componentele, regulile de firewall și sarcina de pornire automată, apoi pornește managerul.

Fișierele managerului și ale serverelor de joc nu se modifică. Tot ce se descarcă vine de la adrese fixe (nodejs.org,
microsoft.com), într-un dosar accesibil doar panoului, și se execută numai dacă are semnătura digitală așteptată.
Sarcina Windows și regulile de firewall au aceleași nume ca cele create de manager, deci el le recunoaște și le ține la zi.
"""
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from . import ark, secretbox
from .config import DATA_DIR, IS_WINDOWS

SYS32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
NODE_DIR = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs"
NODE_MIN = 18
WORK = DATA_DIR / "ark_setup"
MAX_DOWNLOAD = 250 * 1024 * 1024
VC14 = "https://aka.ms/vs/17/release/vc_redist.x64.exe"
VC12 = "https://aka.ms/highdpimfc2013x64enu"
DIRECTX = "https://download.microsoft.com/download/8/4/A/84A35BF1-DAFE-4AE8-82AF-AD2AE20B6B14/directx_Jun2010_redist.exe"
MICROSOFT, OPENJS = "CN=Microsoft Corporation,", "OpenJS Foundation"
HOSTS = ("aka.ms", ".microsoft.com", "nodejs.org")

# Amazon Root CA 1 (public). Windows Server nu îl are până nu îl cere un program Windows, iar serverul de joc nu îl cere:
# fără el, conexiunile spre CurseForge (mod-uri) și lista de servere pot eșua.
AMAZON_SHA1 = "8DA7F965EC5EFC37910F1C6E59FDC1CC6A6EDE16"
AMAZON_PEM = """-----BEGIN CERTIFICATE-----
MIIDQTCCAimgAwIBAgITBmyfz5m/jAo54vB4ikPmljZbyjANBgkqhkiG9w0BAQsF
ADA5MQswCQYDVQQGEwJVUzEPMA0GA1UEChMGQW1hem9uMRkwFwYDVQQDExBBbWF6
b24gUm9vdCBDQSAxMB4XDTE1MDUyNjAwMDAwMFoXDTM4MDExNzAwMDAwMFowOTEL
MAkGA1UEBhMCVVMxDzANBgNVBAoTBkFtYXpvbjEZMBcGA1UEAxMQQW1hem9uIFJv
b3QgQ0EgMTCCASIwDQYJKoZIhvcNAQEBBQADggEPADCCAQoCggEBALJ4gHHKeNXj
ca9HgFB0fW7Y14h29Jlo91ghYPl0hAEvrAIthtOgQ3pOsqTQNroBvo3bSMgHFzZM
9O6II8c+6zf1tRn4SWiw3te5djgdYZ6k/oI2peVKVuRF4fn9tBb6dNqcmzU5L/qw
IFAGbHrQgLKm+a/sRxmPUDgH3KKHOVj4utWp+UhnMJbulHheb4mjUcAwhmahRWa6
VOujw5H5SNz/0egwLX0tdHA114gk957EWW67c4cX8jJGKLhD+rcdqsq08p8kDi1L
93FcXmn/6pUCyziKrlA4b9v7LWIbxcceVOF34GfID5yHI9Y/QCB/IIDEgEw+OyQm
jgSubJrIqg0CAwEAAaNCMEAwDwYDVR0TAQH/BAUwAwEB/zAOBgNVHQ8BAf8EBAMC
AYYwHQYDVR0OBBYEFIQYzIU07LwMlJQuCFmcx7IQTgoIMA0GCSqGSIb3DQEBCwUA
A4IBAQCY8jdaQZChGsV2USggNiMOruYou6r4lK5IpDB/G/wkjUu0yKGX9rbxenDI
U5PMCCjjmCXPI6T53iHTfIUJrU6adTrCC2qJeHZERxhlbI1Bjjt/msv0tadQ1wUs
N+gDS63pYaACbvXy8MWy7Vu33PqUXHeeE6V/Uq2V8viTO96LXFvKWlJbYK8U90vv
o/ufQJVtMVT8QtPHRh8jrdkPSHCa2XV4cdFyQzR1bldZwgJcJmApzyMZFo6IQ6XU
5MsI+yMRQ+hDKXJioaldXgjUkK642M4UwtBV8ob2xJNDd2ZhwLnoQdeXeGADbkpy
rqXRfboQnoZsG4q5WTP468SQvvG5
-----END CERTIFICATE-----
"""

# fișierele care arată că o componentă e instalată (cele cerute de serverul de joc, pe 64 de biți)
FILES = {
    "vc14": ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"),
    "vc12": ("msvcr120.dll", "msvcp120.dll"),
    "directx": ("XINPUT1_3.dll", "X3DAudio1_7.dll", "XAPOFX1_5.dll"),
}
# din ce arhivă a pachetului DirectX vine fiecare fișier pe 64 de biți; XAudio2_7 e alături de XAPOFX1_5 și se înregistrează
DX_CABS = {"APR2007_xinput_x64.cab": ("xinput1_3.dll",), "Feb2010_X3DAudio_x64.cab": ("X3DAudio1_7.dll",), "Jun2010_XAudio_x64.cab": ("XAPOFX1_5.dll", "XAudio2_7.dll")}
_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,40}")
BROAD = ("S-1-1-0", "S-1-5-11", "S-1-5-32-545")                # Everyone, Authenticated Users, Users

_state = {"running": False, "step": "", "log": [], "error": None, "done": False}
_cache = {"t": 0.0, "v": None}
_lock = threading.Lock()


class SetupError(ark.ArkError):
    pass


# ============================================================ citire
def _config(d: Path) -> dict:
    """Configurația managerului. Fără ea nu pornim: managerul ar crea una goală, cu altă parolă și fără servere."""
    p = d / "data" / "config.json"
    if not p.exists():
        raise SetupError(f"Lipsește {p}: managerul ar porni gol, fără servere și cu altă parolă. Pune la loc dosarul data.")
    try:
        c = json.loads(p.read_text(encoding="utf-8-sig"))
        if not isinstance(c, dict) or not isinstance(c.get("servers"), list):
            raise ValueError
    except (OSError, ValueError):
        raise SetupError(f"{p} nu poate fi citit sau e deteriorat; nu pornesc managerul peste el.") from None
    if locked(c):
        raise SetupError("Parolele și codurile 2FA din ARK Manager sunt criptate cu cheia altui Windows (serverul a fost reinstalat). Pornit așa, "
                         "managerul nu te-ar lăsa să intri și nu ar porni serverele de joc. Restaurează-i datele din copia lui.")
    return c


def locked(cfg: dict) -> bool:
    """Din 8db65a7, managerul criptează secretele cu o cheie protejată de Windows (secretKeys). După reinstalare nu se mai deschide.
    Fără chei, secretele sunt în clar; dacă se deschide măcar una, managerul se descurcă singur. „Criptat de alt Windows” înseamnă
    că Windows refuză toate cheile, de trei ori, deși DPAPI funcționează."""
    keys = cfg.get("secretKeys")
    if not IS_WINDOWS or not isinstance(keys, dict) or not keys:
        return False
    for i in range(3):
        if any(secretbox.opens_here(k) for k in keys.values()):
            return False
        time.sleep(0.4 * (i < 2))
    return secretbox.works()


def _port(v, default=0) -> int:
    try:
        v = int(v)
        return v if 1 <= v <= 65535 else default
    except (TypeError, ValueError):
        return default


def node() -> tuple:
    """(dosarul Node.js, versiunea) — întâi locul obișnuit, fiindcă PATH-ul panoului e cel de la pornirea lui."""
    for exe in (NODE_DIR / "node.exe", shutil.which("node")):
        if not exe or not Path(exe).exists():
            continue
        # sarcina rulează ca SYSTEM: un node.exe din profilul unui utilizator ar putea fi schimbat de el
        if IS_WINDOWS and str(exe).lower().startswith("c:\\users\\"):
            continue
        try:
            v = subprocess.run([str(exe), "--version"], capture_output=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.decode().strip()
        except (OSError, subprocess.SubprocessError):
            continue
        if re.fullmatch(r"v\d+\.\d+\.\d+", v):
            return str(Path(exe).parent), v
    return "", ""


def _present(key: str) -> bool:
    return all((SYS32 / f).exists() for f in FILES[key])


def _protected_dirs(d: Path, cfg: dict) -> list:
    """Dosarele din care sarcina rulează programe ca SYSTEM: managerul, SteamCMD și serverele instalate."""
    out = [str(d)]
    for x in [cfg.get("steamcmdDir"), *(s.get("installDir") for s in cfg["servers"] if isinstance(s, dict))]:
        p = Path(str(x or ""))
        if x and p.is_absolute() and len(p.parts) >= 3 and p.is_dir() and not str(p).lower().startswith(("c:\\windows", "c:\\program files")) and str(p) not in out:
            out.append(str(p))
    return out


_CHECK = r"""
$in = $env:SM_IN | ConvertFrom-Json
$broad = @($in.broad)
$write = [int][Security.AccessControl.FileSystemRights]'WriteData,AppendData,Delete,DeleteSubdirectoriesAndFiles,ChangePermissions,TakeOwnership'
$open = @(foreach ($d in @($in.dirs)) {
  $acl = Get-Acl -LiteralPath $d
  $hit = $acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | Where-Object {
    $_.AccessControlType -eq 'Allow' -and $broad -contains $_.IdentityReference.Value -and (([int]$_.FileSystemRights -band $write) -or ([int]$_.FileSystemRights -band 0x50000000)) }
  if ($hit) { $d }
})
$t = Get-ScheduledTask -TaskName $in.task -ErrorAction SilentlyContinue
$task = if ($t) { @{ state = [string]$t.State; args = [string]$t.Actions[0].Arguments; boot = [bool](@($t.Triggers) | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_TaskBootTrigger' }) } } else { $null }
$rules = @(Get-NetFirewallRule -Name 'ArkManager-*' -ErrorAction SilentlyContinue | Where-Object { $_.Enabled -eq 'True' -and $_.Action -eq 'Allow' } | ForEach-Object {
  $f = $_ | Get-NetFirewallPortFilter; @{ name = $_.Name; port = [string]$f.LocalPort; proto = [string]$f.Protocol } })
@{ open = $open; task = $task; rules = $rules; cert = (Test-Path ("Cert:\LocalMachine\Root\" + $in.cert)) } | ConvertTo-Json -Compress -Depth 5
"""


def _windows(d: Path, cfg: dict) -> dict:
    from .winops import ps
    r = ps(_CHECK, {"IN": json.dumps({"dirs": _protected_dirs(d, cfg), "broad": BROAD, "task": ark.TASK, "cert": AMAZON_SHA1})}, timeout=120)
    return r if isinstance(r, dict) else {}


def _list(x) -> list:
    return x if isinstance(x, list) else [x] if x else []


def listening(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            return True
    except OSError:
        return False


def _dir() -> Path:
    d = ark.find_dir()
    if not d:
        raise SetupError("Nu am găsit ARK Server Manager.")
    if re.search(r'["%\r\n]', d):
        raise SetupError("Calea managerului conține caractere (\" sau %) cu care sarcina Windows nu poate fi creată.")
    if not (Path(d) / "service.bat").exists():
        raise SetupError(f"În {d} lipsește service.bat; actualizează întâi managerul ARK.")
    return Path(d)


def servers(cfg: dict) -> list:
    out = []
    for s in cfg["servers"]:
        if isinstance(s, dict) and _ID_RE.fullmatch(str(s.get("id") or "")) and _port(s.get("port")):
            exe = Path(str(s.get("installDir") or "")) / "ShooterGame" / "Binaries" / "Win64" / "ArkAscendedServer.exe"
            out.append({"id": s["id"], "name": str(s.get("name") or s["id"])[:80], "port": _port(s["port"]), "installed": exe.exists(),
                        "auto": bool((s.get("schedule") or {}).get("autoStart"))})
    return out


def check(force: bool = False) -> dict:
    with _lock:
        if not force and _cache["v"] and time.time() - _cache["t"] < 60:
            return _cache["v"]
        v = _check()
        _cache.update(t=time.time(), v=v)
        return v


def _check() -> dict:
    d = _dir()
    cfg = _config(d)
    w, srv = _windows(d, cfg), servers(cfg)
    ndir, nver = node()
    port = _port((cfg.get("panel") or {}).get("port"), 8080)
    rules = {r.get("name"): (str(r.get("port")), str(r.get("proto")).upper()) for r in _list(w.get("rules")) if isinstance(r, dict)}
    closed = [s for s in srv if rules.get(f"ArkManager-{s['id']}") != (str(s["port"]), "UDP")]
    t = w.get("task") or {}
    task_ok = bool(t) and str(d).lower() in str(t.get("args", "")).lower() and t.get("boot") and t.get("state") != "Disabled" and (not ndir or ndir.lower() in str(t.get("args", "")).lower())
    open_dirs = [str(x) for x in _list(w.get("open"))]
    missing = [s["name"] for s in srv if not s["installed"]]
    items = [
        {"id": "node", "name": "Node.js", "ok": bool(nver) and int(nver[1:].split(".")[0]) >= NODE_MIN, "note": nver or "lipsește; fără el managerul nu pornește"},
        {"id": "vc14", "name": "Visual C++ 2015–2022 (x64)", "ok": _present("vc14"), "note": "cerut de serverele de joc"},
        {"id": "vc12", "name": "Visual C++ 2013 (x64)", "ok": _present("vc12"), "note": "cerut de serverele de joc"},
        {"id": "directx", "name": "DirectX (iunie 2010)", "ok": _present("directx"), "note": "cerut de serverele de joc"},
        {"id": "cert", "name": "Certificatul Amazon Root CA 1", "ok": bool(w.get("cert")), "note": "pentru mod-urile CurseForge și lista de servere"},
        {"id": "acl", "name": "Dosare protejate la scriere", "ok": not open_dirs,
         "note": f"{len(open_dirs)} dosare pot fi modificate de orice cont de pe server, iar managerul rulează ca SYSTEM" if open_dirs else "doar administratorii pot schimba programele"},
        {"id": "task", "name": "Pornire automată cu Windows", "ok": bool(task_ok), "note": f"sarcina „{ark.TASK}”"},
    ]
    return {"dir": str(d), "items": items, "ready": all(i["ok"] for i in items), "panel_port": port, "listening": listening(port),
            "panel_rule": rules.get("ArkManager-Panel") == (str(port), "TCP"), "closed": [{"name": s["name"], "port": s["port"]} for s in closed],
            "servers": len(srv), "missing": missing, "auto": [s["name"] for s in srv if s["auto"] and s["installed"]]}


def state() -> dict:
    return {**{k: v for k, v in _state.items() if k != "log"}, "log": "\n".join(_state["log"][-200:])}


# ============================================================ descărcare și instalare
def _allowed(url: str) -> bool:
    u = urlparse(url)
    h = (u.hostname or "").lower()
    return u.scheme == "https" and any(h == x or (x.startswith(".") and h.endswith(x)) for x in HOSTS)


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl):
            raise SetupError(f"Descărcarea a fost trimisă spre o adresă neașteptată ({urlparse(newurl).hostname}); am oprit-o.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, timeout=60):
    if not _allowed(url):
        raise SetupError("Adresă nepermisă.")
    return urllib.request.build_opener(_Redirect).open(urllib.request.Request(url, headers={"User-Agent": "ServerManager"}), timeout=timeout)


def _download(url: str, name: str) -> Path:
    WORK.mkdir(parents=True, exist_ok=True)
    out, n = WORK / name, 0
    try:
        with _open(url) as r, open(out, "wb") as f:
            while chunk := r.read(1 << 20):
                n += len(chunk)
                if n > MAX_DOWNLOAD:
                    raise SetupError(f"{name}: fișierul descărcat e prea mare.")
                f.write(chunk)
    except OSError as e:
        raise SetupError(f"Nu am putut descărca {name}: {e}") from None
    return out


def _signed(p: Path, who: str):
    """Fișierul e semnat digital, semnătura e validă și e a producătorului așteptat."""
    from .winops import ps
    r = ps("$s = Get-AuthenticodeSignature -LiteralPath $env:SM_F; @{ status = [string]$s.Status; who = [string]$s.SignerCertificate.Subject } | ConvertTo-Json -Compress",
           {"F": str(p)}, timeout=120) or {}
    if r.get("status") != "Valid" or who not in r.get("who", ""):
        raise SetupError(f"{p.name} nu are semnătura digitală așteptată ({r.get('status')}); nu îl instalez.")


def _exec(args: list, what: str, timeout=900):
    try:
        r = subprocess.run([str(a) for a in args], capture_output=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise SetupError(f"{what}: instalarea a durat prea mult.") from None
    if r.returncode not in (0, 1638, 1641, 3010):                  # 1638: e deja una mai nouă; 1641, 3010: gata, cere repornire
        raise SetupError(f"{what}: instalarea a ieșit cu codul {r.returncode - 2 ** 32 if r.returncode >= 2 ** 31 else r.returncode}.")


def lts(index: list) -> str:
    """Cea mai nouă versiune LTS care are pachet MSI pe 64 de biți."""
    best = max((tuple(map(int, v["version"][1:].split("."))) for v in index
                if v.get("lts") and "win-x64-msi" in v.get("files", []) and re.fullmatch(r"v\d+\.\d+\.\d+", v.get("version", ""))), default=None)
    if not best:
        raise SetupError("nodejs.org nu a întors nicio versiune LTS.")
    return "v" + ".".join(map(str, best))


def install_node():
    with _open("https://nodejs.org/dist/index.json") as r:
        ver = lts(json.loads(r.read(8 << 20)))
    name = f"node-{ver}-x64.msi"
    with _open(f"https://nodejs.org/dist/{ver}/SHASUMS256.txt") as r:
        sums = dict(reversed(x.split()) for x in r.read(1 << 20).decode().splitlines() if len(x.split()) == 2)
    p = _download(f"https://nodejs.org/dist/{ver}/{name}", name)
    with open(p, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sums.get(name):
            raise SetupError("Pachetul Node.js descărcat nu corespunde sumei de control publicate.")
    _signed(p, OPENJS)
    _exec([SYS32 / "msiexec.exe", "/i", p, "/qn", "/norestart"], "Node.js")
    return ver


def install_vc(key: str):
    url, name, what = (VC14, "vc_redist_2022_x64.exe", "Visual C++ 2015–2022") if key == "vc14" else (VC12, "vc_redist_2013_x64.exe", "Visual C++ 2013")
    p = _download(url, name)
    _signed(p, MICROSOFT)
    _exec([p, "/install", "/quiet", "/norestart"], what)


def _dx_reason() -> str:
    """Ce a scris DXSETUP în jurnalele lui despre eșec."""
    out = []
    for f in ("DXError.log", "DirectX.log"):
        try:
            t = (SYS32.parent / "Logs" / f).read_text(encoding="utf-8", errors="replace")[-60000:].splitlines()
        except OSError:
            continue
        out += [x.strip()[:250] for x in t if re.search(r"fail|error|not trusted|unable|denied", x, re.I) and "succe" not in x.lower()][-4:]
    return "\n".join(out)


def _dx_files(src: Path):
    """Fără DXSETUP: doar fișierele de care au nevoie serverele de joc, din arhivele pachetului a cărui semnătură a fost deja verificată.
    Un fișier care există deja nu se atinge."""
    tmp = WORK / "directx_x64"
    tmp.mkdir(parents=True, exist_ok=True)
    for cab, names in DX_CABS.items():
        for n in names:
            if (SYS32 / n).exists():
                continue
            _exec([SYS32 / "expand.exe", src / cab, f"-F:{n}", tmp], f"DirectX ({n})", 120)
            if not (tmp / n).is_file():
                raise SetupError(f"DirectX: {n} nu a fost găsit în {cab}.")
            shutil.copyfile(tmp / n, SYS32 / n)
            if n == "XAudio2_7.dll":
                _exec([SYS32 / "regsvr32.exe", "/s", SYS32 / n], f"DirectX ({n})", 120)


def install_directx() -> str:
    """Întoarce o observație dacă programul de instalare Microsoft a eșuat și fișierele au fost puse direct."""
    p = _download(DIRECTX, "directx_jun2010.exe")
    _signed(p, MICROSOFT)
    out = WORK / "directx"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    _exec([p, "/Q", f"/T:{out}", "/C"], "DirectX (despachetare)")
    _signed(out / "DXSETUP.exe", MICROSOFT)
    try:
        _exec([out / "DXSETUP.exe", "/silent"], "DirectX")
        if _present("directx"):
            return ""
        why = "DirectX: instalarea s-a încheiat, dar fișierele lipsesc."
    except SetupError as e:
        why = str(e)
    _dx_files(out)
    return "\n".join(x for x in (why, _dx_reason()) if x)


def install_cert():
    WORK.mkdir(parents=True, exist_ok=True)
    p = WORK / "AmazonRootCA1.crt"
    p.write_text(AMAZON_PEM, encoding="ascii")
    _exec([SYS32 / "certutil.exe", "-f", "-addstore", "Root", p], "Certificatul Amazon", 120)


def protect(d: Path, cfg: dict):
    """Scoate dreptul de scriere al conturilor obișnuite; datele managerului (parole, chei) rămân doar pentru administratori."""
    tool, full = SYS32 / "icacls.exe", ["*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"]
    for x in _protected_dirs(d, cfg):
        what = f"Drepturile pe {x}"
        _exec([tool, x, "/inheritance:d", "/Q"], what)
        _exec([tool, x, "/remove:g", *("*" + s for s in BROAD), "/Q"], what)
        _exec([tool, x, "/grant:r", *full, "*S-1-5-32-545:(OI)(CI)RX", "/Q"], what)
    _exec([tool, d / "data", "/inheritance:r", "/grant:r", *full, "/Q"], "Drepturile pe datele managerului")
    _exec([tool, d / "data", "/remove:g", *("*" + s for s in BROAD), "/Q"], "Drepturile pe datele managerului")


_RULES = r"""
$rules = $env:SM_IN | ConvertFrom-Json          # separat: PowerShell 5.1 trece lista ca un singur obiect
foreach ($r in $rules) {
  Remove-NetFirewallRule -Name $r.name -ErrorAction SilentlyContinue
  New-NetFirewallRule -Name $r.name -DisplayName $r.title -Description 'Created by ARK Ascended Manager' -Direction Inbound -Protocol $r.proto -LocalPort $r.port -Action Allow -Profile Any -RemoteAddress $r.from | Out-Null
}
"""


def firewall(cfg: dict, games: bool, panel_ok: bool):
    """Portul panoului ARK se deschide doar pentru rețeaua locală; cele de joc, pentru jucători, doar dacă s-a cerut."""
    from .winops import ps
    clean = lambda s: re.sub(r"[^A-Za-z0-9 _.()-]", "", s)[:80].strip() or "server"  # noqa: E731
    rules = [] if panel_ok else [{"name": "ArkManager-Panel", "title": "ARK Manager - web panel", "proto": "TCP", "port": _port((cfg.get("panel") or {}).get("port"), 8080), "from": "LocalSubnet"}]
    if games:
        rules += [{"name": f"ArkManager-{s['id']}", "title": f"ARK Manager - {clean(s['name'])} (game port)", "proto": "UDP", "port": s["port"], "from": "Any"} for s in servers(cfg)]
    if rules:
        ps(_RULES, {"IN": json.dumps(rules)}, timeout=180)


_TASK = r"""
$a = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument $env:SM_ARGS -WorkingDirectory $env:SM_DIR
$t = New-ScheduledTaskTrigger -AtStartup
$t.Delay = 'PT30S'
$p = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -Priority 4
Register-ScheduledTask -TaskName $env:SM_T -Action $a -Trigger $t -Principal $p -Settings $s -Description 'Starts ARK Ascended Manager when Windows starts.' -Force | Out-Null
"""


def register(d: Path, node_dir: str):
    from .winops import ps
    ps(_TASK, {"ARGS": f'/c ""{d / "service.bat"}" "{node_dir}""', "DIR": str(d), "T": ark.TASK}, timeout=60)


def _tail(d: Path, n=12) -> str:
    """Sfârșitul jurnalului managerului, fără rânduri cu parole."""
    try:
        with open(d / "data" / "logs" / "manager.log", "rb") as f:
            f.seek(max(0, f.seek(0, 2) - 8000))
            rows = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    return "\n".join([x for x in rows if x.strip() and not re.search(r"password|token|webhook", x, re.I)][-n:])


# ============================================================ tot drumul
def start(user: str, games: bool):
    d = _dir()
    _config(d)                          # erorile clare apar imediat, nu în fundal
    if not IS_WINDOWS:
        raise SetupError("Disponibil doar pe Windows.")
    with _lock:
        if _state["running"]:
            raise SetupError("Pregătirea rulează deja.")
        _state.update(running=True, step="Verific ce lipsește…", log=[], error=None, done=False)
    threading.Thread(target=_run, args=(d, user, games), daemon=True, name="ark-setup").start()


def _run(d: Path, user: str, games: bool):
    say = _state["log"].append

    def step(text, fn, *a):
        _state["step"] = text
        return fn(*a)
    try:
        cfg, c = _config(d), check(True)
        bad = {i["id"] for i in c["items"] if not i["ok"]}
        if "node" in bad:
            say(f"✔ Node.js {step('Descarc și instalez Node.js…', install_node)}")
        for key, name in (("vc14", "Visual C++ 2015–2022"), ("vc12", "Visual C++ 2013")):
            if key in bad:
                step(f"Descarc și instalez {name}…", install_vc, key)
                say(f"✔ {name}")
        if "directx" in bad:
            note = step("Descarc și instalez DirectX (cam 100 MB)…", install_directx)
            if note:
                say(f"⚠ {note}")
            say("✔ DirectX (iunie 2010)" + (": fișierele cerute de ARK au fost puse direct din pachetul Microsoft" if note else ""))
        if "cert" in bad:
            step("Adaug certificatul Amazon…", install_cert)
            say("✔ Certificatul Amazon Root CA 1")
        if "acl" in bad:
            step("Protejez dosarele… poate dura câteva minute", protect, d, cfg)
            say("✔ Dosarele managerului și ale serverelor: scriere doar pentru administratori")
        step("Reguli de firewall…", firewall, cfg, games, c["panel_rule"])
        say(f"✔ Firewall: portul {c['panel_port']} al panoului ARK" + ("" if c["panel_rule"] else ", doar din rețeaua locală") + (f"; porturile de joc ({len(servers(cfg))})" if games else ""))
        ndir, nver = node()
        if not ndir:
            raise SetupError("Node.js nu răspunde după instalare.")
        if "task" in bad or "node" in bad:
            step("Creez sarcina de pornire automată…", register, d, ndir)
            say("✔ Pornire automată cu Windows")
        if listening(c["panel_port"]):
            say("✔ Managerul ARK rulează deja")
        else:
            _state["step"] = "Pornesc managerul ARK…"
            from .winops import ps
            ps("Start-ScheduledTask -TaskName $env:SM_T", {"T": ark.TASK}, timeout=60)
            end = time.time() + 300                                # la prima pornire își poate instala pachetele npm
            while not listening(c["panel_port"]):
                if time.time() > end:
                    raise SetupError("Managerul nu a răspuns în 5 minute." + (f" Sfârșitul jurnalului lui:\n{t}" if (t := _tail(d)) else ""))
                time.sleep(3)
            say(f"✔ Managerul ARK rulează pe portul {c['panel_port']}")
        _state.update(step="Gata.", done=True)
        _audit(user, "ARK: pregătit și pornit", str(d))
    except ark.ArkError as e:
        _state["error"] = str(e)
        _audit(user, "ARK: pregătirea a eșuat", str(e)[:300], False)
    except Exception as e:  # noqa: BLE001
        _state["error"] = f"Eroare: {e}"[:600]
        _audit(user, "ARK: pregătirea a eșuat", str(e)[:300], False)
    finally:
        shutil.rmtree(WORK, ignore_errors=True)
        ark.forget()
        _cache["v"] = None
        _state["running"] = False


def _audit(user: str, what: str, detail: str, ok: bool = True):
    from .auth import audit
    audit(user, what, detail, "", ok=ok)
