"""Securitate: verificări ale configurației Windows (cu reparații) și blocarea automată a atacatorilor."""
import ipaddress
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import auth
from .backup import backups
from .config import CONFIG, DATA_DIR, IS_WINDOWS, read_json, save_config, write_json
from .winops import WinOpsError, _as_list, ps


class SecurityError(Exception):
    pass


# =====================================================================================
#  VERIFICĂRI
# =====================================================================================
_CHECK_SCRIPT = r"""
function Val($lines, $key) { $l = $lines | Where-Object { $_ -match "^$key\s*=" } | Select-Object -First 1; if ($l) { ($l -split '=', 2)[1].Trim() } else { '' } }
$r = [ordered]@{}
$r.fw = @(Get-NetFirewallProfile | ForEach-Object { @{ name = $_.Name; enabled = [string]$_.Enabled } })
try { $m = Get-MpComputerStatus -ErrorAction Stop
      $r.defender = @{ ok = $true; rtp = [bool]$m.RealTimeProtectionEnabled; av = [bool]$m.AntivirusEnabled; sigAge = [int]$m.AntivirusSignatureAge } }
catch { $r.defender = @{ ok = $false; err = $_.Exception.Message } }
try { $hf = Get-HotFix -ErrorAction Stop | Where-Object { $_.InstalledOn } | Sort-Object InstalledOn -Descending | Select-Object -First 1
      $r.lastUpdate = if ($hf) { $hf.InstalledOn.ToString('s') } else { '' } } catch { $r.lastUpdate = '' }
$r.pendingReboot = (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') -or
                   (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired')
$ts = Get-ItemProperty 'HKLM:\System\CurrentControlSet\Control\Terminal Server' -ErrorAction SilentlyContinue
$rt = Get-ItemProperty 'HKLM:\System\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp' -ErrorAction SilentlyContinue
$r.rdpEnabled = ($ts.fDenyTSConnections -eq 0)
$r.rdpNla = ($rt.UserAuthentication -eq 1)
$r.rdpPort = if ($rt.PortNumber) { [int]$rt.PortNumber } else { 3389 }
$r.rdpRules = @(Get-NetFirewallPortFilter -Protocol TCP -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -contains [string]$r.rdpPort } |
  Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' } |
  ForEach-Object { @{ name = $_.Name; display = $_.DisplayName; remote = (($_ | Get-NetFirewallAddressFilter).RemoteAddress -join ',') } })
try { $r.smb1 = [bool](Get-SmbServerConfiguration -ErrorAction Stop).EnableSMB1Protocol } catch { $r.smb1 = $null }
$users = Get-LocalUser
$g = $users | Where-Object { $_.SID.Value -like '*-501' }; $r.guest = [bool]$g.Enabled
$a = $users | Where-Object { $_.SID.Value -like '*-500' }; $r.builtinAdmin = @{ name = $a.Name; enabled = [bool]$a.Enabled }
try { $r.admins = @(Get-LocalGroupMember -SID 'S-1-5-32-544' -ErrorAction Stop | ForEach-Object { $_.Name }) } catch { $r.admins = @() }
$tmp = [IO.Path]::GetTempFileName()
secedit /export /cfg $tmp /areas SECURITYPOLICY | Out-Null
$sec = Get-Content $tmp; Remove-Item $tmp -ErrorAction SilentlyContinue
$r.lockout = Val $sec 'LockoutBadCount'
$r.minPwLen = Val $sec 'MinimumPasswordLength'
$r.uac = ((Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System' -ErrorAction SilentlyContinue).EnableLUA -eq 1)
$pr = Get-NetFirewallRule -Name $env:SM_PANEL -ErrorAction SilentlyContinue
$r.panelRule = if ($pr) { (($pr | Get-NetFirewallAddressFilter).RemoteAddress -join ',') } else { '' }
try { $ap = auditpol /get /subcategory:"{0CCE9215-69AE-11D9-BED3-505054503030}" /r | Where-Object { $_ } | ConvertFrom-Csv } catch { $ap = $null }
$r.auditLogon = if ($ap) { [string]($ap | Select-Object -First 1).'Inclusion Setting' } else { '' }
[pscustomobject]$r | ConvertTo-Json -Depth 6 -Compress
"""

# Reparațiile permise (doar acestea — nimic venit din browser nu ajunge în script)
FIXES = {
    "firewall_on": ("Set-NetFirewallProfile -All -Enabled True", "Activează firewall-ul"),
    "defender_rtp": ("Set-MpPreference -DisableRealtimeMonitoring $false", "Activează protecția în timp real"),
    "defender_sig": ("Update-MpSignature", "Actualizează semnăturile"),
    "rdp_nla": ("Set-ItemProperty 'HKLM:\\System\\CurrentControlSet\\Control\\Terminal Server\\WinStations\\RDP-Tcp' -Name UserAuthentication -Value 1",
                "Cere NLA"),
    "rdp_local": ("$port=[string]$env:SM_RDPPORT; Get-NetFirewallPortFilter -Protocol TCP | Where-Object { $_.LocalPort -contains $port } | Get-NetFirewallRule | "
                  "Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' } | Set-NetFirewallRule -RemoteAddress LocalSubnet",
                  "Permite RDP doar din rețeaua locală"),
    "smb1_off": ("Set-SmbServerConfiguration -EnableSMB1Protocol $false -Force", "Dezactivează SMBv1"),
    "guest_off": ("Get-LocalUser | Where-Object { $_.SID.Value -like '*-501' } | Disable-LocalUser", "Dezactivează contul Guest"),
    "lockout": ("net accounts /lockoutthreshold:10 /lockoutwindow:30 /lockoutduration:30 | Out-Null; if ($LASTEXITCODE) { throw 'net accounts a eșuat' }",
                "Blochează conturile după 10 încercări"),
    "minpw": ("net accounts /minpwlen:12 | Out-Null; if ($LASTEXITCODE) { throw 'net accounts a eșuat' }", "Parole de minim 12 caractere"),
    "audit_logon": ('auditpol /set /subcategory:"{0CCE9215-69AE-11D9-BED3-505054503030}" /success:enable /failure:enable | Out-Null; '
                    "if ($LASTEXITCODE) { throw 'auditpol a eșuat' }", "Activează auditarea"),
    "panel_local": ("Set-NetFirewallRule -Name $env:SM_PANEL -RemoteAddress LocalSubnet", "Panou doar din rețeaua locală"),
}

_cache: dict = {}


def _raw(force=False) -> dict:
    hit = _cache.get("raw")
    if hit and not force and time.time() - hit[0] < 60:
        return hit[1]
    data = ps(_CHECK_SCRIPT, {"PANEL": CONFIG["panel_firewall_rule"]}, timeout=120) or {}
    _cache["raw"] = (time.time(), data)
    return data


def _is_any(addr: str) -> bool:
    a = (addr or "").strip().lower()
    return a in ("", "any", "*") or "0.0.0.0/0" in a or "*" in a


def checks(force=False) -> dict:
    if not IS_WINDOWS:
        raise SecurityError("Verificările Windows sunt disponibile doar pe Windows.")
    r = _raw(force)
    out = []

    def add(id, title, status, detail, why, fix=None, warn=None):
        out.append({"id": id, "title": title, "status": status, "detail": detail, "why": why,
                    "fix": fix, "fix_label": FIXES[fix][1] if fix else None, "fix_warning": warn})

    # --- firewall
    off = [p["name"] for p in r.get("fw", []) if p.get("enabled") != "True"]
    add("firewall", "Firewall Windows", "bad" if off else "ok",
        f"Oprit pe profilul: {', '.join(off)}" if off else "Activ pe toate profilurile",
        "Firewall-ul blochează conexiunile nedorite spre server. Trebuie să fie activ pe toate profilurile.",
        "firewall_on" if off else None)

    # --- Defender
    d = r.get("defender") or {}
    if not d.get("ok"):
        add("defender", "Antivirus (Microsoft Defender)", "warn", "Nu am putut citi starea Defender (alt antivirus instalat?)",
            "Dacă folosești alt antivirus, verifică-l din consola lui.")
    else:
        if not d.get("rtp"):
            add("defender", "Antivirus — protecție în timp real", "bad", "Protecția în timp real este OPRITĂ",
                "Fără protecție în timp real, fișierele infectate nu sunt oprite când sunt deschise.", "defender_rtp")
        else:
            age = d.get("sigAge", 0)
            add("defender", "Antivirus (Microsoft Defender)", "warn" if age > 3 else "ok",
                f"Protecție activă · semnături vechi de {age} zile",
                "Semnăturile antivirus trebuie actualizate zilnic ca să recunoască amenințările noi.",
                "defender_sig" if age > 3 else None)

    # --- actualizări
    lu = r.get("lastUpdate") or ""
    if lu:
        days = (datetime.now() - datetime.fromisoformat(lu)).days
        st = "bad" if days > 60 else "warn" if days > 35 else "ok"
        det = f"Ultima actualizare instalată acum {days} zile ({lu[:10]})"
    else:
        st, det = "warn", "Nu am găsit data ultimei actualizări"
    if r.get("pendingReboot"):
        st = "warn" if st == "ok" else st
        det += " · necesită repornire pentru a termina actualizările"
    add("updates", "Actualizări Windows", st, det,
        "Majoritatea atacurilor reușite folosesc vulnerabilități deja reparate prin actualizări. Instalează-le lunar (Setări → Windows Update) și repornește serverul.")

    # --- RDP
    if r.get("rdpEnabled"):
        exposed = [x for x in r.get("rdpRules", []) if _is_any(x.get("remote"))]
        if not r.get("rdpNla"):
            add("rdp_nla", "Remote Desktop — autentificare la nivel de rețea (NLA)", "bad", "NLA este dezactivat",
                "Fără NLA, oricine poate deschide o sesiune RDP înainte de autentificare — risc mare de atacuri.", "rdp_nla")
        add("rdp_exposed", "Remote Desktop — cine se poate conecta", "warn" if exposed else "ok",
            f"Portul {r.get('rdpPort')} este permis de oriunde ({len(exposed)} reguli)" if exposed else "Restrâns la anumite adrese",
            "RDP deschis spre internet e ținta nr. 1 a atacurilor cu parole. Dacă routerul nu redirecționează portul, riscul e doar în rețeaua locală; "
            "altfel restrânge-l sau folosește VPN.",
            "rdp_local" if exposed else None,
            "Dacă te conectezi la server prin Remote Desktop din afara rețelei locale, vei pierde accesul." if exposed else None)
    else:
        add("rdp", "Remote Desktop", "ok", "Dezactivat", "RDP nu este pornit, deci nu poate fi atacat.")

    # --- SMBv1
    if r.get("smb1") is not None:
        add("smb1", "Protocol vechi SMBv1", "bad" if r["smb1"] else "ok", "Activat" if r["smb1"] else "Dezactivat",
            "SMBv1 este protocolul folosit de ransomware-ul WannaCry. Nu mai e necesar pe sistemele moderne.",
            "smb1_off" if r["smb1"] else None)

    # --- conturi
    add("guest", "Contul Guest (Invitat)", "bad" if r.get("guest") else "ok", "Activat" if r.get("guest") else "Dezactivat",
        "Contul Guest permite acces fără parolă și trebuie să fie dezactivat.", "guest_off" if r.get("guest") else None)
    ba = r.get("builtinAdmin") or {}
    if ba.get("enabled") and (ba.get("name") or "").lower() in ("administrator", "administrateur", "administrador"):
        add("builtin_admin", "Contul Administrator implicit", "warn", f"Activ, cu numele standard „{ba.get('name')}”",
            "Atacatorii încearcă parole mai ales pe contul „Administrator”. Folosește un cont de administrator cu alt nume și dezactivează-l pe acesta "
            "(după ce te-ai asigurat că ai alt cont de admin funcțional).")
    admins = r.get("admins") or []
    add("admins", "Utilizatori cu drepturi de administrator", "info", ", ".join(admins) or "—",
        "Verifică lista: fiecare cont de aici controlează complet serverul. Elimină conturile care nu mai sunt folosite.")

    # --- politici
    lo = int(r.get("lockout") or 0) if str(r.get("lockout") or "0").isdigit() else 0
    add("lockout", "Blocare cont după parole greșite", "warn" if lo == 0 else "ok",
        "Dezactivată — se pot încerca parole la infinit" if lo == 0 else f"După {lo} încercări",
        "Blocarea temporară a contului oprește ghicirea parolelor prin încercări repetate.", "lockout" if lo == 0 else None,
        "Și conturile legitime se blochează 30 de minute după 10 greșeli." if lo == 0 else None)
    mp = int(r.get("minPwLen") or 0) if str(r.get("minPwLen") or "0").isdigit() else 0
    add("minpw", "Lungimea minimă a parolelor Windows", "warn" if mp < 12 else "ok", f"{mp} caractere",
        "Parolele scurte se ghicesc ușor. Se aplică la următoarea schimbare de parolă.", "minpw" if mp < 12 else None)
    al = (r.get("auditLogon") or "").lower()
    audit_ok = any(w in al for w in ("fail", "eșec", "esec", "échec", "fehler"))
    add("audit", "Înregistrarea autentificărilor eșuate", "ok" if audit_ok else "warn",
        r.get("auditLogon") or "necunoscut",
        "Fără această înregistrare nu vezi încercările de spargere a parolelor și blocarea automată nu funcționează.",
        None if audit_ok else "audit_logon")
    add("uac", "Control cont utilizator (UAC)", "ok" if r.get("uac") else "bad", "Activ" if r.get("uac") else "Dezactivat",
        "UAC împiedică programele să primească drepturi de administrator fără confirmare.")

    # --- panoul
    pr = r.get("panelRule", "")
    add("panel", "Accesul la Server Manager", "warn" if _is_any(pr) else "ok",
        "Panoul este accesibil de oriunde (portul " + str(CONFIG["port"]) + ")" if _is_any(pr) else f"Restrâns la: {pr}",
        "Panoul controlează complet serverul. Ideal, din internet sunt deschise doar porturile site-ului (80/443), iar panoul se accesează prin VPN.",
        "panel_local" if _is_any(pr) else None,
        "Dacă acum ești conectat la panou din afara rețelei locale, vei pierde accesul." if _is_any(pr) else None)

    # --- backup
    jobs = backups.jobs()
    ok_jobs = [j for j in jobs if j.get("enabled") and j.get("last_status") in ("ok", "warning") and j.get("last_run")
               and datetime.now() - datetime.fromisoformat(j["last_run"]) < timedelta(days=3)]
    same_drive = [j for j in jobs if Path(j["source"]).anchor.lower() == Path(j["dest"]).anchor.lower() and not j["dest"].startswith("\\\\")]
    if not jobs:
        add("backup", "Backup", "bad", "Niciun job de backup configurat",
            "Fără backup, un disc defect sau un ransomware înseamnă pierderea definitivă a datelor firmei.")
    else:
        st = "ok" if ok_jobs and not same_drive else "warn"
        det = f"{len(ok_jobs)} din {len(jobs)} joburi reușite în ultimele 3 zile"
        if same_drive:
            det += f" · {len(same_drive)} salvează pe același disc cu sursa"
        add("backup", "Backup", st, det,
            "Ține cel puțin o copie pe alt disc sau pe un NAS și, ideal, una în afara biroului. Un backup pe același disc nu protejează la defectarea discului sau la ransomware.")

    # --- blocare automată
    ab = ab_cfg()
    add("autoblock", "Blocare automată a atacatorilor", "ok" if ab["enabled"] else "warn",
        "Activă" if ab["enabled"] else "Oprită",
        "Blochează în firewall IP-urile care încearcă multe parole greșite (Windows, Remote Desktop sau panou).")

    order = {"bad": 0, "warn": 1, "info": 3, "ok": 2}
    out.sort(key=lambda c: order[c["status"]])
    scored = [c for c in out if c["status"] != "info"]
    score = round(100 * sum(1 for c in scored if c["status"] == "ok") / max(len(scored), 1))
    return {"checks": out, "score": score, "bad": sum(c["status"] == "bad" for c in out),
            "warn": sum(c["status"] == "warn" for c in out), "time": datetime.now().isoformat(timespec="seconds")}


def apply_fix(fix_id: str, user_ip: str):
    if not IS_WINDOWS:
        raise SecurityError("Disponibil doar pe Windows.")
    if fix_id not in FIXES:
        raise SecurityError("Reparație necunoscută.")
    if fix_id in ("panel_local", "rdp_local") and not _is_private(user_ip):
        raise SecurityError("Ești conectat din afara rețelei locale — această schimbare te-ar deconecta. Fă-o din birou.")
    raw = _cache.get("raw", (0, {}))[1]
    try:
        ps(FIXES[fix_id][0], {"PANEL": CONFIG["panel_firewall_rule"], "RDPPORT": raw.get("rdpPort", 3389)}, timeout=180)
    except WinOpsError as e:
        raise SecurityError(str(e))
    _cache.clear()


def _is_private(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private or a.is_loopback
    except ValueError:
        return False


# =====================================================================================
#  BLOCARE AUTOMATĂ
# =====================================================================================
AB_FILE = DATA_DIR / "autoblock.json"
AB_DEFAULT = {"enabled": False, "threshold": 10, "window_minutes": 15, "block_hours": 24,
              "whitelist": [], "block_private": False}
_ab_lock = threading.Lock()
_ab_status = {"last_run": None, "last_error": None, "last_seen": {}}

_FAIL_SCRIPT = r"""
$since = (Get-Date).AddMinutes(-[int]$env:SM_MIN)
$ips = New-Object System.Collections.Generic.List[string]
try { Get-WinEvent -FilterHashtable @{LogName='Security'; Id=4625; StartTime=$since} -MaxEvents 20000 -ErrorAction Stop |
      ForEach-Object { $ips.Add([string]$_.Properties[19].Value) } } catch { if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { throw } }
try { Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-RemoteDesktopServices-RdpCoreTS/Operational'; Id=140; StartTime=$since} -MaxEvents 20000 -ErrorAction Stop |
      ForEach-Object { $ips.Add([string]$_.Properties[0].Value) } } catch { }
$ips | Where-Object { $_ -and $_ -ne '-' } | Group-Object | ForEach-Object { @{ ip = $_.Name; count = $_.Count } } | ConvertTo-Json -Compress
"""


def ab_cfg() -> dict:
    c = dict(AB_DEFAULT)
    c.update(CONFIG.get("autoblock", {}))
    return c


def ab_save_cfg(d: dict) -> dict:
    c = ab_cfg()
    try:
        c["enabled"] = bool(d.get("enabled", c["enabled"]))
        c["threshold"] = max(3, min(int(d.get("threshold", c["threshold"])), 1000))
        c["window_minutes"] = max(1, min(int(d.get("window_minutes", c["window_minutes"])), 1440))
        c["block_hours"] = max(0, min(int(d.get("block_hours", c["block_hours"])), 24 * 365))
        c["block_private"] = bool(d.get("block_private", c["block_private"]))
    except (TypeError, ValueError):
        raise SecurityError("Valori invalide.")
    wl = d.get("whitelist", c["whitelist"])
    if isinstance(wl, str):
        wl = [x.strip() for x in wl.replace("\n", ",").split(",") if x.strip()]
    for x in wl:
        try:
            ipaddress.ip_network(x, strict=False)
        except ValueError:
            raise SecurityError(f"Adresă invalidă în lista albă: {x}")
    c["whitelist"] = wl
    CONFIG["autoblock"] = c
    save_config(CONFIG)
    if c["enabled"] and IS_WINDOWS:
        try:  # fără auditarea eșecurilor nu avem ce citi
            ps(FIXES["audit_logon"][0])
        except WinOpsError:
            pass
    return c


def _state() -> dict:
    return read_json(AB_FILE, {"blocked": {}, "history": []})


def _save_state(st: dict):
    st["history"] = st["history"][:500]
    write_json(AB_FILE, st)


def _rule_name(ip: str) -> str:
    return "SM-AB-" + ip.replace(":", "_").replace("/", "_")


def can_block(ip: str) -> tuple[bool, str]:
    c = ab_cfg()
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False, "adresă invalidă"
    if a.is_loopback or a.is_unspecified:
        return False, "adresă locală"
    if a.is_private and not c["block_private"]:
        return False, "rețea locală"
    for w in c["whitelist"]:
        if a in ipaddress.ip_network(w, strict=False):
            return False, "în lista albă"
    if ip in auth.session_ips():
        return False, "are o sesiune activă în panou"
    return True, ""


def block(ip: str, reason: str, count: int = 0, hours: int | None = None, by: str = "automat"):
    ok, why = can_block(ip) if by == "automat" else (True, "")
    if not ok:
        return False
    hours = ab_cfg()["block_hours"] if hours is None else hours
    ps("$p=@{Name=$env:SM_N; DisplayName=$env:SM_D; Direction='Inbound'; Action='Block'; Group='ServerManager-AutoBlock'; RemoteAddress=$env:SM_IP; Profile='Any'};"
       "Remove-NetFirewallRule -Name $env:SM_N -ErrorAction SilentlyContinue; New-NetFirewallRule @p | Out-Null",
       {"N": _rule_name(ip), "D": f"Blocat automat: {ip}", "IP": ip})
    now = datetime.now()
    with _ab_lock:
        st = _state()
        st["blocked"][ip] = {"since": now.isoformat(timespec="seconds"), "reason": reason, "count": count, "by": by,
                             "expires": (now + timedelta(hours=hours)).isoformat(timespec="seconds") if hours else None}
        st["history"].insert(0, {"time": now.isoformat(timespec="seconds"), "ip": ip, "action": "blocat", "reason": reason, "count": count, "by": by})
        _save_state(st)
    auth.audit(by, "blocare automată" if by == "automat" else "blocare IP", f"{ip} — {reason} ({count})", "")
    if by == "automat":
        try:
            from . import alerts
            alerts.on_block(ip, reason)
        except Exception:
            pass
    return True


def unblock(ip: str, by: str = "automat", why: str = "expirat"):
    try:
        ps("Remove-NetFirewallRule -Name $env:SM_N -ErrorAction SilentlyContinue", {"N": _rule_name(ip)})
    except WinOpsError:
        pass
    with _ab_lock:
        st = _state()
        st["blocked"].pop(ip, None)
        st["history"].insert(0, {"time": datetime.now().isoformat(timespec="seconds"), "ip": ip, "action": "deblocat", "reason": why, "count": 0, "by": by})
        _save_state(st)


def ab_overview() -> dict:
    st = _state()
    blocked = [{"ip": ip, **v} for ip, v in st["blocked"].items()]
    blocked.sort(key=lambda x: x["since"], reverse=True)
    return {"config": ab_cfg(), "blocked": blocked, "history": st["history"][:200], "status": {
        "last_run": _ab_status["last_run"], "last_error": _ab_status["last_error"],
        "watching": sorted(({"ip": k, "count": v} for k, v in _ab_status["last_seen"].items()), key=lambda x: -x["count"])[:20]}}


def _ab_cycle():
    c = ab_cfg()
    now = datetime.now()
    # 1) deblochează ce a expirat
    for ip, v in list(_state()["blocked"].items()):
        if v.get("expires") and datetime.fromisoformat(v["expires"]) < now:
            unblock(ip)
    if not c["enabled"]:
        _ab_status["last_seen"] = {}
        return
    # 2) adună eșecurile: Windows (4625 + RDP 140) + panou
    counts: dict[str, int] = {}
    for item in _as_list(ps(_FAIL_SCRIPT, {"MIN": c["window_minutes"]}, timeout=120)):
        counts[item["ip"]] = counts.get(item["ip"], 0) + int(item["count"])
    for ip, n in auth.recent_ip_failures(c["window_minutes"] * 60).items():
        counts[ip] = counts.get(ip, 0) + n
    _ab_status["last_seen"] = counts
    blocked = _state()["blocked"]
    for ip, n in counts.items():
        if n >= c["threshold"] and ip not in blocked:
            block(ip, f"{n} autentificări eșuate în {c['window_minutes']} min", n)


def start_autoblock():
    if not IS_WINDOWS:
        return

    def loop():
        while True:
            try:
                _ab_cycle()
                _ab_status["last_error"] = None
            except Exception as e:
                _ab_status["last_error"] = str(e)[:300]
            _ab_status["last_run"] = datetime.now().isoformat(timespec="seconds")
            time.sleep(60)
    threading.Thread(target=loop, daemon=True, name="autoblock").start()
