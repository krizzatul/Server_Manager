"""Reinstalarea Windows-ului: ce trebuie pregătit înainte și ce a mai rămas de făcut după.

Înainte: lângă copia criptată a panoului (safecopy.py) stă dosarul „Reinstalare”, cu programul panoului și scriptul care îl
pune la loc pe un Windows gol. Codul e într-un repository privat, deci fără el n-ar avea de unde porni nimic.
Copia cuprinde și un inventar al Windows-ului (rețea, partajări, conturi, reguli, programe); ce depinde de Windows nu se
reface singur, dar panoul arată ce lipsește față de el.

După: panoul restaurat știe că e pe alt Windows și ține lista pașilor rămași, până sunt gata toți.
"""
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

from .config import BASE_DIR, CONFIG, DATA_DIR, IS_WINDOWS, read_json, save_config, write_json

log = logging.getLogger("servermanager")
OLD_FILE = DATA_DIR / "windows_vechi.json"
KIT = "Reinstalare"
KIT_SRC = BASE_DIR / "tools" / "kit"
FRESH = 49 * 3600                 # o copie zilnică mai veche de atât nu mai e „de azi”
_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SYSTEM_DRIVE = (os.environ.get("SystemDrive") or "C:")[:1].upper()

_INVENTORY = r"""
$ms = [ordered]@{}
function Part($f) { $t = [Diagnostics.Stopwatch]::StartNew(); try { & $f } catch { $null } finally { $ms["p$($ms.Count)"] = $t.ElapsedMilliseconds } }
$o = [ordered]@{}
$o.computer = $env:COMPUTERNAME
$o.os = Part { $w = Get-CimInstance Win32_OperatingSystem; "$($w.Caption) ($($w.BuildNumber))" }
$o.timezone = Part { (Get-TimeZone).Id }
$o.net = @(Part { Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway } | ForEach-Object { $c = $_
  @{ name = $c.InterfaceAlias; ip = @($c.IPv4Address | ForEach-Object { "$($_.IPAddress)/$($_.PrefixLength)" }); gateway = [string]$c.IPv4DefaultGateway[0].NextHop
     dns = @((Get-DnsClientServerAddress -InterfaceIndex $c.InterfaceIndex -AddressFamily IPv4).ServerAddresses)
     dhcp = [string](Get-NetIPInterface -InterfaceIndex $c.InterfaceIndex -AddressFamily IPv4).Dhcp -eq 'Enabled' } } })
$o.shares = @(Part { Get-SmbShare -Special $false | ForEach-Object { $s = $_
  @{ name = $s.Name; path = $s.Path; access = @(Get-SmbShareAccess -Name $s.Name | ForEach-Object { "$($_.AccountName): $($_.AccessRight)" }) } } })
$adm = @(Part { Get-LocalGroupMember -SID S-1-5-32-544 | ForEach-Object { [string]$_.SID } })
$o.users = @(Part { Get-LocalUser | Where-Object Enabled | ForEach-Object { @{ name = $_.Name; admin = ($adm -contains [string]$_.SID) } } })
$o.rules = @(Part { Get-NetFirewallRule -PolicyStore PersistentStore -Direction Inbound -Enabled True | Where-Object { -not $_.Group -and $_.Name -notlike 'SM-Geo-*' } | Select-Object -First 300 |
  ForEach-Object { $f = $_ | Get-NetFirewallPortFilter; @{ name = $_.DisplayName; action = [string]$_.Action; port = "$($f.Protocol) $(@($f.LocalPort) -join ',')" } } })
$o.tasks = @(Part { Get-ScheduledTask -TaskPath '\' | ForEach-Object { @{ name = $_.TaskName; run = ("$($_.Actions[0].Execute) $($_.Actions[0].Arguments)").Trim() } } })
$o.programs = @(Part { Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue |
  Where-Object { $_.DisplayName -and -not $_.SystemComponent -and -not $_.ParentKeyName } | ForEach-Object { @{ name = [string]$_.DisplayName; version = [string]$_.DisplayVersion } } })
# din registru: Get-WindowsFeature și Win32_ServerFeature au nevoie de peste un minut
$o.features = @(Part { Get-ChildItem 'HKLM:\SOFTWARE\Microsoft\ServerManager\ServicingStorage\ServerComponentCache' -ErrorAction Stop | Where-Object { $_.GetValue('InstallState') -eq 1 } | ForEach-Object { $_.PSChildName } })
$o.video = @(Part { Get-CimInstance Win32_VideoController | ForEach-Object { @{ name = $_.Name; version = $_.DriverVersion } } })
$o.volumes = @(Part { Get-Volume | Where-Object DriveLetter | ForEach-Object { @{ letter = [string]$_.DriveLetter; label = [string]$_.FileSystemLabel; size = [string]$_.Size } } })
$o.mariadb = [bool](Part { Get-Service MariaDB -ErrorAction Stop })
$o.ms = $ms
$o | ConvertTo-Json -Depth 5 -Compress
"""


def machine_id() -> str:
    """Se schimbă la fiecare instalare de Windows. Păstrăm doar amprenta."""
    if not IS_WINDOWS:
        return ""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            return hashlib.sha256(str(winreg.QueryValueEx(k, "MachineGuid")[0]).encode()).hexdigest()[:24]
    except OSError:
        return ""


def _models() -> list:
    from . import ai
    try:
        return sorted(m["name"] for m in ai.api("/api/tags", timeout=5).get("models") or [])
    except (RuntimeError, KeyError, TypeError):
        return []


def inventory() -> dict:
    if not IS_WINDOWS:
        return {}
    from . import appbackup, hub
    from .dosare import APP
    from .winops import ps
    v = ps(_INVENTORY, timeout=180)
    if not isinstance(v, dict):
        raise RuntimeError("inventarul Windows nu a putut fi citit")
    return {**v, "machine": machine_id(), "models": _models(), "ark_backup": appbackup.ARK.read().get("dest") or "", "apps": [k for k, x in (("hub", hub), ("dosare", APP)) if x.find_dir()], "time": datetime.now().isoformat(timespec="seconds")}


# ============================================================ kitul de lângă copii
def _kit_text(inv: dict) -> str:
    from . import hub, updater
    from .dosare import APP
    net = next((n for n in inv.get("net") or [] if isinstance(n, dict)), {})
    pub = CONFIG.get("public", {})
    rows = [
        "REINSTALAREA SERVERULUI", "=======================", "",
        f"Scris de Server Manager {updater.current_version()} la {datetime.now():%d.%m.%Y %H:%M}. Se rescrie la fiecare copie.", "",
        "ÎNAINTE DE REINSTALARE",
        "  1. În panou, Backup -> Reinstalare: toate verificările trebuie să fie verzi.",
        "  2. Fă o copie nouă în Panou și aplicații, în AI Hub, în eSurvey Dosare și în ARK Manager.",
        "  3. Copiază dosarele cu copii și pe un disc extern. La instalarea Windows șterge DOAR partiția sistemului.",
        "  4. Ai nevoie de: parola copiilor panoului, a copiilor AI Hub, a copiilor Dosare, a copiilor ARK Manager și telefonul cu codurile 2FA.", "",
        "DUPĂ INSTALAREA WINDOWS-ULUI",
        f"  1. Numele calculatorului: {inv.get('computer') or '-'}. Fusul orar: {inv.get('timezone') or '-'}.",
        f"  2. Rețeaua: IP {', '.join(net.get('ip') or []) or '-'}, gateway {net.get('gateway') or '-'}, DNS {', '.join(net.get('dns') or []) or '-'}"
        + (" (dat de router prin DHCP: păstrează rezervarea)" if net.get("dhcp") else " (setat de mână)") + ".",
        "     Router-ul și ClouDNS trimit spre acest IP; cu altul nu merg nici accesul din internet, nici numele din birou.",
        f"  3. Literele discurilor: {', '.join(str(v.get('letter')) + ': ' + str(v.get('label') or '') for v in inv.get('volumes') or [] if isinstance(v, dict)) or '-'}. Pune-le la fel.",
        "  4. Dublu clic pe REINSTALARE.cmd din acest dosar. Cere parola copiilor panoului, instalează Python și panoul și",
        "     readuce conturile, setările și site-ul. Intri cu parola și codul 2FA de dinainte.",
        f"  5. Deschide https://localhost:{pub.get('port') or CONFIG.get('port', 8443)} pe server și urmează lista din Backup -> Reinstalare:",
        "     accesul din internet, AI Hub, eSurvey Dosare, ARK, Ollama și ce lipsește din Windows.", "",
        "ADRESE", f"  Panou: {pub.get('domain') or '-'}   AI Hub: {(pub.get('hub') or {}).get('domain') or '-'}   Dosare: {(pub.get('dosare') or {}).get('domain') or '-'}   ARK: {(pub.get('ark') or {}).get('domain') or '-'}",
        f"  Dosare instalate în: panou {BASE_DIR}, AI Hub {hub.find_dir() or '-'}, eSurvey Dosare {APP.find_dir() or '-'}", ""]
    return "\r\n".join(rows)


def write_kit(dest: Path, inv: dict) -> Path:
    """Scrie (sau reînnoiește) dosarul „Reinstalare” din dosarul copiilor. Scriptul din el va rula ca Administrator, deci
    dosarul e închis pentru scriere tuturor celorlalți înainte de a pune ceva în el."""
    from . import updater
    kit = dest / KIT
    kit.mkdir(exist_ok=True)
    if IS_WINDOWS and not str(dest).startswith("\\\\"):          # pe un NAS, drepturile se stabilesc din NAS
        from .hardening import ADMINS, SYSTEM, _icacls
        _icacls(str(kit), "/inheritance:r", "/grant:r", f"{SYSTEM}:(OI)(CI)F", f"{ADMINS}:(OI)(CI)F", "/Q")
    tmp = kit / "ServerManager.zip.tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for d in updater.MANAGED_DIRS:
            for p in sorted((BASE_DIR / d).rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts:
                    z.write(p, p.relative_to(BASE_DIR).as_posix())
        for f in updater.MANAGED_FILES:
            if (BASE_DIR / f).exists():
                z.write(BASE_DIR / f, f)
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() or not {"app/main.py", "instalare.ps1", "requirements.lock"} <= set(z.namelist()):
            raise OSError("arhiva kitului nu se recitește corect")
    os.replace(tmp, kit / "ServerManager.zip")
    for f in ("REINSTALARE.ps1", "REINSTALARE.cmd"):
        shutil.copyfile(KIT_SRC / f, kit / f)
    (kit / "CITESTE-MA.txt").write_text(_kit_text(inv), encoding="utf-8-sig", newline="")
    (kit / "versiune.txt").write_text(updater.current_version(), encoding="ascii")
    return kit


# ============================================================ după restaurare
def restored(old: dict, conf: dict, created: str, fresh: bool = False):
    """Chemată după ce setările panoului au fost puse la loc: reține ce era pe Windows-ul vechi și nu se reface singur."""
    if not fresh and old.get("machine") and old["machine"] == machine_id():
        return                                                  # același Windows: o simplă revenire la o copie
    if not fresh and not old.get("machine") and CONFIG.get("public", {}).get("active"):
        return
    pub = conf.get("public") if isinstance(conf.get("public"), dict) else {}
    CONFIG["reinstall"] = {"time": datetime.now().isoformat(timespec="seconds"), "from": created,
                           "public": {k: pub[k] for k in ("domain", "extra") if pub.get(k)}
                           | {k: pub[k]["domain"] for k in ("hub", "dosare", "ark") if isinstance(pub.get(k), dict) and pub[k].get("domain")} if pub.get("active") else {}}
    if old:
        write_json(OLD_FILE, old)
    save_config(CONFIG)


def resume():
    """La pornirea panoului restaurat pe alt Windows: regulile de firewall ținute de panou se refac din setări."""
    if not IS_WINDOWS or not CONFIG.get("reinstall") or CONFIG["reinstall"].get("rules"):
        return

    def run():
        from . import geoblock, geoip, security
        try:
            security.reblock()
            g = geoblock.cfg()
            if g["restrict"]["enabled"] or g["block"]["enabled"]:
                if not geoip.available():
                    geoip.download()
                geoblock.apply_async("după reinstalare")
            CONFIG["reinstall"]["rules"] = True
            save_config(CONFIG)
        except Exception as e:  # noqa: BLE001 — se reia la următoarea pornire
            log.warning("regulile de firewall nu s-au refăcut după reinstalare: %r", e)
    threading.Thread(target=run, daemon=True, name="reinstall").start()


def done():
    CONFIG.pop("reinstall", None)
    save_config(CONFIG)
    OLD_FILE.unlink(missing_ok=True)


# ============================================================ verificarea de dinainte
_disks = {"t": 0.0, "v": {}}


def _disk_of(path: str):
    """Numărul discului pe care stă calea; „rețea” pentru \\\\server\\..., None dacă nu se poate afla."""
    p = str(path or "")
    if p.startswith("\\\\"):
        return "rețea"
    if not re.match(r"[A-Za-z]:", p):
        return None
    if IS_WINDOWS and time.time() - _disks["t"] > 600:
        from .winops import WinOpsError, ps
        try:
            r = ps("@(Get-Partition | Where-Object DriveLetter | ForEach-Object { @{ l = [string]$_.DriveLetter; d = [int]$_.DiskNumber } }) | ConvertTo-Json -Compress", timeout=60)
            _disks.update(t=time.time(), v={x["l"].upper(): x["d"] for x in (r if isinstance(r, list) else [r]) if isinstance(x, dict)})
        except WinOpsError:
            pass
    return _disks["v"].get(p[0].upper())


def _place(path: str) -> tuple:
    """(nivel, text) despre locul unei copii: pe partiția sistemului s-ar pierde la reinstalare."""
    p = str(path or "")
    if not p:
        return "bad", "nu e ales niciun dosar"
    if p[:1].upper() == SYSTEM_DRIVE and p[1:2] == ":":
        return "bad", f"{p} e pe discul Windows-ului și se pierde la reinstalare"
    d = _disk_of(p)
    if d not in (None, "rețea") and d == _disk_of(SYSTEM_DRIVE + ":"):
        return "warn", f"{p} e pe altă partiție a aceluiași disc: rezistă la reinstalare dacă ștergi doar partiția sistemului, dar nu la defectarea discului"
    return "ok", p


def _age(iso: str) -> float:
    try:
        return time.time() - datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return 1e12


def _when(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]} {iso[11:16]}" if iso else "niciodată"


def _worst(*x) -> str:
    return max(x, key=("ok", "info", "warn", "bad").index)


def _row(key: str, name: str, level: str, text: str, act=None) -> dict:
    return {"key": key, "name": name, "level": level, "text": text, "act": act}


def _panel_rows() -> list:
    from . import safecopy, updater
    c, act = safecopy.cfg(), {"label": "Deschide", "tab": "setari"}
    if not c["dest"] or not c["passphrase"]:
        return [_row("panou", "Copia panoului", "bad", "Nu e configurată: conturile, setările și tokenurile s-ar pierde.", act)]
    lvl, where = _place(c["dest"])
    good = next((h for h in safecopy.history() if h.get("status") == "ok"), {})
    last = str(good.get("time") or "")
    old = _age(last) > (FRESH if len(c["days"]) == 7 else 8 * 86400)
    out = [_row("panou", "Copia panoului", _worst(lvl, "ok" if c["enabled"] else "warn", "bad" if not last else "warn" if old else "ok"),
                f"Ultima reușită: {_when(last)}. {where}." + ("" if c["enabled"] else " Programul e oprit.") + (f" {good['note']}." if good.get("note") else ""), act)]
    kit = Path(c["dest"]) / KIT
    try:
        ver = (kit / "versiune.txt").read_text(encoding="ascii").strip()
        ok = (kit / "ServerManager.zip").is_file() and (kit / "REINSTALARE.cmd").is_file()
    except OSError:
        ver, ok = "", False
    out.append(_row("kit", "Kitul de reinstalare", "ok" if ok and ver == updater.current_version() else "warn" if ok else "bad",
                    f"{kit}, cu panoul {ver}." if ok else "Lipsește. Se scrie la următoarea copie a panoului.", None if ok else act))
    out.append(_row("site", "Site-ul firmei", "ok" if good.get("site") else "warn",
                    "E în copia panoului." if good.get("site") else "Nu e în ultima copie a panoului; fă o copie nouă.", None if good.get("site") else act))
    return out


def _app_row(b) -> dict | None:
    s = b.read()
    if not s["found"]:
        return None
    if s["warn"]:
        return _row(b.key, s["name"], "bad", s["warn"])
    lvl, where = _place(s["dest"])
    old = _age(s["last_ok"]) > (FRESH if len(s["days"]) == 7 else 8 * 86400)
    return _row(b.key, s["name"], _worst(lvl, "bad" if not s["last_ok"] else "warn" if old or s["error"] else "ok"),
                f"Ultima copie reușită: {_when(s['last_ok'])}. {where}." + (f" Ultima încercare a eșuat: {s['error']}" if s["error"] else ""))


def _ark_rows() -> list:
    from . import appbackup, ark, safecopy
    d = ark.find_dir()
    if not d:
        return []
    good = next((h for h in safecopy.history() if h.get("status") == "ok"), {})
    out = [_row("ark", "Programul ARK Manager", "ok" if good.get("ark") else "bad", "E în copia panoului; conturile și setările sunt în copia lui proprie." if good.get("ark")
                else "Nu e în ultima copie a panoului; fă o copie nouă.", None if good.get("ark") else {"label": "Deschide", "tab": "setari"})]
    out.insert(0, {**_app_row(appbackup.ARK), "key": "arkcopie"})
    try:
        c = json.loads((Path(d) / "data" / "config.json").read_text(encoding="utf-8-sig"))
        dest, servers = str(c.get("backupDir") or ""), [s for s in c.get("servers") or [] if isinstance(s, dict)]
    except (OSError, ValueError, AttributeError):
        return [*out, _row("arklumi", "Lumile ARK", "warn", "Configurația managerului nu poate fi citită.")]
    lvl, where = _place(dest)
    late, seen = [], []
    for s in servers:
        try:
            last = max((f.stat().st_mtime for f in (Path(dest) / str(s.get("id"))).iterdir() if f.is_file()), default=0)
        except OSError:
            last = 0
        name = str(s.get("name") or s.get("id"))[:60]
        if last:
            seen.append((last, name))
        else:
            late.append(name)
    if servers:
        out.append(_row("arklumi", "Lumile ARK", _worst(lvl, "warn" if late else "ok"), f"Backup-urile managerului: {where}."
                        + (f" Cel mai vechi „ultim backup”: {min(seen)[1]}, {_when(datetime.fromtimestamp(min(seen)[0]).isoformat())}." if seen else "")
                        + (f" Fără niciun backup: {', '.join(late)}." if late else "") + " Jocul se descarcă din nou din manager."))
    return out


def _other_rows() -> list:
    from . import ai, backup, database, hub
    from .dosare import APP
    out = []
    if CONFIG.get("db", {}).get("password"):
        b = database.cfg()["backup"]
        lvl, where = _place(b["dest"] or str(database.backup_dest()))
        out.append(_row("db", "Bazele de date MariaDB", _worst(lvl, "ok" if b["enabled"] else "bad"),
                        (f"Backup: {where}." if b["enabled"] else "Backup-ul automat e oprit.") + " Utilizatorii bazelor se creează din nou după reinstalare.",
                        {"label": "Deschide", "app": "bd"}))
    m = _models()
    if m:
        d = ai.cfg()["models_dir"]
        here = d[:1].upper() != SYSTEM_DRIVE
        out.append(_row("modele", "Modelele AI", "ok" if here else "info", f"{len(m)} modele în {d}." + (" Rămân pe disc; Ollama le găsește după reinstalare." if here else " Se descarcă din nou după reinstalare.")))
    jobs = [j for j in backup.backups.jobs() if j.get("enabled")]
    out.append(_row("foldere", "Lucrările și alte foldere", "info", (f"{len(jobs)} joburi active în Foldere. " if jobs else "Niciun job activ în Foldere. ")
                    + f"Tot ce ții pe {SYSTEM_DRIVE}: și nu e într-o copie se pierde: Desktop, Documente, lucrări.", {"label": "Deschide", "tab": "dosare"}))
    apps = [(n, x) for n, x in (("AI Hub", hub), ("eSurvey Dosare", APP)) if x.find_dir()]
    bad = [n for n, x in apps if x.check_update().get("error")]
    if apps:
        out.append(_row("github", "Accesul la GitHub", "warn" if bad else "ok", f"Nu merge pentru {' și '.join(bad)}: după reinstalare de acolo se instalează. Verifică tokenul." if bad
                        else "Tokenul merge; după reinstalare, aplicațiile se instalează de acolo din panou."))
    out.append(_row("parole", "De verificat de tine", "info", "Parolele celor patru feluri de copii și codurile 2FA sunt notate și în afara serverului, iar dosarele cu copii sunt și pe un disc extern."))
    return out


def readiness() -> dict:
    from . import appbackup
    rows = _panel_rows() + [r for r in (_app_row(b) for b in (appbackup.HUB, appbackup.DOSARE)) if r] + _ark_rows() + _other_rows()
    return {"rows": rows, "level": _worst(*(r["level"] if r["level"] != "info" else "ok" for r in rows)), "after": after()}


# ============================================================ lista de după
def _plain(name: str) -> str:
    """Numele unui program fără versiune: „Python 3.12.4 (64-bit)” și „Python 3.12.10 (64-bit)” sunt același program."""
    return re.sub(r"[\d.]{2,}|\(.*?\)", "", str(name)).strip(" -").lower()


def compare(old: dict, new: dict) -> list:
    def names(d, k):
        return [str(x.get("name") if isinstance(x, dict) else x) for x in d.get(k) or [] if x]
    out = []
    for k, title in (("shares", "Partajări"), ("users", "Conturi Windows"), ("rules", "Reguli de firewall"), ("tasks", "Sarcini programate"),
                     ("programs", "Programe"), ("features", "Roluri și funcții Windows")):
        have = {_plain(x) if k == "programs" else x.lower() for x in names(new, k)}
        miss = sorted({x for x in names(old, k) if (_plain(x) if k == "programs" else x.lower()) not in have})
        if miss:
            info = {str(x.get("name")): x for x in old.get(k) or [] if isinstance(x, dict)}
            extra = {"shares": lambda x: x.get("path"), "rules": lambda x: f"{x.get('action')} {x.get('port')}", "tasks": lambda x: x.get("run"), "programs": lambda x: x.get("version")}.get(k)
            out.append({"title": title, "items": [{"name": n, "info": str(extra(info[n]) or "")[:160] if extra and n in info else ""} for n in miss[:200]]})
    return out


def _net(d: dict) -> set:
    return {ip.split("/")[0] for n in d.get("net") or [] if isinstance(n, dict) for ip in n.get("ip") or []}


_now = {"t": 0.0, "v": None}


def _current(force=False) -> dict:
    if force or not _now["v"] or time.time() - _now["t"] > 900:
        _now.update(t=time.time(), v=inventory())
    return _now["v"]


def after(force: bool = False) -> dict | None:
    """Pașii rămași după o restaurare pe alt Windows; None dacă nu e cazul."""
    from . import ai, appbackup, ark, arkcopy, arkpublic, arksetup, hub, hubpublic, website
    from .dosare import APP
    from .winops import WinOpsError
    r = CONFIG.get("reinstall")
    if not r:
        return None
    old, pub, rows = read_json(OLD_FILE, {}), r.get("public") or {}, []
    try:
        new = _current(force)
    except Exception as e:  # noqa: BLE001
        log.warning("inventarul Windows: %r", e)
        new = {}
    if old.get("net") and new:
        same = bool(_net(old) & _net(new))
        rows.append(_row("ip", "Adresa IP a serverului", "ok" if same else "bad", f"{', '.join(sorted(_net(new)))}, ca înainte." if same else
                         f"Era {', '.join(sorted(_net(old)))}, acum e {', '.join(sorted(_net(new))) or 'necunoscută'}. Router-ul și ClouDNS trimit spre adresa veche.",
                         None if same else {"label": "Rețea", "app": "retea"}))
    active = CONFIG.get("public", {})
    on = bool(active.get("active")) and not active.get("pending")
    if website.cfg().get("enabled") and not pub.get("domain"):
        ok = website.is_running()
        rows.append(_row("site", "Site-ul firmei", "ok" if ok else "bad", "Pornit." if ok else "Fișierele sunt la loc; instalează și pornește serverul web.", None if ok else {"label": "Deschide", "app": "site"}))
    if pub.get("domain"):
        rows.append(_row("public", "Accesul din internet la panou", "ok" if on else "bad", f"https://{active.get('domain')}:{active.get('port')}" if on
                         else f"Era pe {pub['domain']}. Pornește-l primul: celelalte aplicații folosesc același server web.", None if on else {"label": "Pornește", "public": "panou", "domain": pub["domain"]}))
        left = [d for d in pub.get("extra") or [] if d not in (active.get("extra") or [])]
        if left:
            rows.append(_row("extra", "Alte adrese ale panoului", "bad", ", ".join(left), {"label": "Adaugă", "public": "extra", "domain": " ".join([*(active.get("extra") or []), *left])} if on else None))
    for key, app, web in (("hub", hub, hubpublic.cfg), ("dosare", APP, APP.public_cfg)):
        b = appbackup.ALL[key]
        was = CONFIG.get(key, {}).get("dir") or pub.get(key) or key in (old.get("apps") or [])
        d = app.find_dir()
        if not d and not was:
            continue
        got = d and any(x.get("kind") == "restaurare" and x.get("status") == "ok" for x in appbackup._history(d))
        rows.append(_row(key, b.name, "ok" if got else "bad", "Instalat, cu datele restaurate." if got else f"Instalat. Datele se restaurează din {b.where}." if d
                         else "Instalează-l, apoi restaurează-i datele din copia lui.", None if got else {"label": "Deschide", "app": "ai" if key == "hub" else "dosare"}))
        if pub.get(key):
            ok = bool(web().get("domain")) and not web().get("pending")
            rows.append(_row(key + "_public", f"{b.name} din internet", "ok" if ok else "bad", pub[key] if ok else f"Era pe {pub[key]}." + ("" if on and got else " Se pornește după panou și după restaurarea datelor."),
                             None if ok or not (on and got) else {"label": "Pornește", "public": key, "domain": pub[key]}))
    if CONFIG.get("ark", {}).get("dir") or ark.find_dir():
        try:
            ok = arksetup.check()["ready"] and arksetup.check()["listening"]
            text = "Pregătit și pornit." if ok else "Deschide-l și apasă „Pregătește și pornește”."
        except WinOpsError as e:
            ok, text = False, f"Nu am putut verifica: {str(e)[:200]}"
        except ark.ArkError as e:
            ok, text = False, ("Programul e la loc, dar datele lui nu pot fi folosite pe acest Windows. Deschide-l și restaurează-le din copia lui (.arkbak)." if arkcopy.needed()
                               else f"{e} Programul se pune la loc din copia panoului (Panou și aplicații → Restaurează).")
        rows.append(_row("ark", "ARK Manager", "ok" if ok else "bad", text, None if ok else {"label": "Deschide", "app": "ark"}))
        if pub.get("ark"):
            there = arkpublic.url() != ""
            rows.append(_row("ark_public", "ARK Manager din internet", "ok" if there else "bad", pub["ark"] if there else f"Era pe {pub['ark']}." + ("" if on and ok else " Se pornește după panou și după ce managerul rulează."),
                             None if there or not (on and ok) else {"label": "Pornește", "public": "ark", "domain": pub["ark"]}))
    if old.get("models"):
        miss = sorted(set(old["models"]) - set(_models()))
        rows.append(_row("modele", "Ollama și modelele AI", "bad" if miss else "ok", ("Lipsesc: " + ", ".join(miss) + ". Instalează Ollama; dacă modelele au rămas pe disc, apar singure.") if miss
                         else f"Toate cele {len(old['models'])} modele sunt la loc.", {"label": "Deschide", "app": "ai"} if miss else None))
    if old.get("mariadb") and not (new or {}).get("mariadb"):
        rows.append(_row("db", "MariaDB", "bad", "Era instalat. Instalează-l din panou, apoi restaurează bazele din backup-ul lor.", {"label": "Deschide", "app": "bd"}))
    gpu = [v for v in old.get("video") or [] if isinstance(v, dict) and "nvidia" in str(v.get("name")).lower()]
    if gpu and not ai.driver_version():
        rows.append(_row("video", "Driverul plăcii video", "bad", f"{gpu[0].get('name')} avea driverul {gpu[0].get('version')}. Instalează-l de pe nvidia.com; fără el modelele rulează pe procesor."))
    return {"time": r["time"], "from": r["from"], "rows": rows, "missing": compare(old, new) if new else [], "left": sum(x["level"] == "bad" for x in rows)}
