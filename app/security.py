"""Securitate: verificări ale configurației Windows (cu reparații) și blocarea automată a atacatorilor."""
import ipaddress
import threading
import time
from datetime import datetime, timedelta

from . import auth
from .config import CONFIG, DATA_DIR, IS_WINDOWS, read_json, save_config, write_json
from .winops import WinOpsError, _as_list, protected_rules, ps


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
function T($b) { try { & $b } catch { $null } }
$sc = T { Get-SmbServerConfiguration -ErrorAction Stop }
$r.smbSign = if ($sc) { [bool]$sc.RequireSecuritySignature } else { $null }
$r.llmnr = T { (Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\DNSClient' -ErrorAction Stop).EnableMulticast }
function Proto($n) { T { (Get-ItemProperty "HKLM:\SYSTEM\CurrentControlSet\Control\SecurityProviders\SCHANNEL\Protocols\$n\Server" -ErrorAction Stop).Enabled } }
$r.tls = @{ ssl3 = (Proto 'SSL 3.0'); tls10 = (Proto 'TLS 1.0'); tls11 = (Proto 'TLS 1.1') }
$sp = T { Get-Service Spooler -ErrorAction Stop }
$r.spooler = if ($sp) { @{ status = [string]$sp.Status; start = [string]$sp.StartType; shared = @(T { Get-Printer -ErrorAction Stop | Where-Object { $_.Shared } }).Count } } else { $null }
$rg = T { Get-Service RemoteRegistry -ErrorAction Stop }
$r.remoteReg = if ($rg) { @{ status = [string]$rg.Status; start = [string]$rg.StartType } } else { $null }
$wr = T { Get-Service WinRM -ErrorAction Stop }
$r.winrm = if ($wr) { [string]$wr.Status } else { $null }
$r.ps2 = T { [bool](Get-WindowsFeature PowerShell-V2 -ErrorAction Stop).Installed }
if ($null -eq $r.ps2) { $r.ps2 = T { (Get-WindowsOptionalFeature -Online -FeatureName MicrosoftWindowsPowerShellV2Root -ErrorAction Stop).State -eq 'Enabled' } }
$lsa = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Lsa' -ErrorAction SilentlyContinue
$r.runAsPPL = $lsa.RunAsPPL
$r.restrictAnon = $lsa.RestrictAnonymous
$r.lmCompat = $lsa.LmCompatibilityLevel
$r.wdigest = T { (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\SecurityProviders\WDigest' -ErrorAction Stop).UseLogonCredential }
$r.autorun = T { (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Explorer' -ErrorAction Stop).NoDriveTypeAutoRun }
$r.fwProfiles = @(Get-NetFirewallProfile | ForEach-Object { @{ name = $_.Name; inbound = [string]$_.DefaultInboundAction; logBlocked = [string]$_.LogBlocked } })
$mp = T { Get-MpPreference -ErrorAction Stop }
$r.mpPrefs = if ($mp) { @{ pua = [int]$mp.PUAProtection; maps = [int]$mp.MAPSReporting } } else { $null }
# porturile pe care ascultă serverul și regulile de firewall care le permit
$r.listen = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
  $pid0 = $_.OwningProcess; $pr = T { Get-Process -Id $pid0 -ErrorAction Stop }
  @{ addr = [string]$_.LocalAddress; port = [int]$_.LocalPort; proc = $(if ($pr) { $pr.ProcessName } else { '' }); path = $(if ($pr) { [string]$pr.Path } else { '' }) } })
$rules = @{}
$fr = Get-Item 'HKLM:\SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules' -ErrorAction SilentlyContinue
Get-NetFirewallRule -Direction Inbound -Enabled True -Action Allow -ErrorAction SilentlyContinue | ForEach-Object { $rules[$_.InstanceID] = @{ name = $_.Name; display = $_.DisplayName; pfn = [string]$_.PackageFamilyName;
  wfd = [bool]($fr -and [string]$fr.GetValue($_.Name) -match '\|TTK\w*=(WFD|WiFiDirect)') } }
$pf = @{}; Get-NetFirewallPortFilter -All -ErrorAction SilentlyContinue | ForEach-Object { if ($rules.ContainsKey($_.InstanceID)) { $pf[$_.InstanceID] = $_ } }
$af = @{}; Get-NetFirewallAddressFilter -All -ErrorAction SilentlyContinue | ForEach-Object { if ($rules.ContainsKey($_.InstanceID)) { $af[$_.InstanceID] = $_ } }
$ap = @{}; Get-NetFirewallApplicationFilter -All -ErrorAction SilentlyContinue | ForEach-Object { if ($rules.ContainsKey($_.InstanceID)) { $ap[$_.InstanceID] = $_ } }
$r.allowRules = @($rules.Keys | ForEach-Object { $k = $_
  @{ name = $rules[$k].name; display = $rules[$k].display; proto = [string]$pf[$k].Protocol; ports = (@($pf[$k].LocalPort) -join ',');
     remote = (@($af[$k].RemoteAddress) -join ','); program = [string]$ap[$k].Program;
     pfn = $rules[$k].pfn; wfd = $rules[$k].wfd; pkg = [string]$ap[$k].Package } })
[pscustomobject]$r | ConvertTo-Json -Depth 6 -Compress
"""

# Reparațiile permise (doar acestea — nimic venit din browser nu ajunge în script)
FIXES = {
    "panel_acl": ("", "Restrânge drepturile"),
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
    "smb_sign": ("Set-SmbServerConfiguration -RequireSecuritySignature $true -Force", "Cere semnarea SMB"),
    "llmnr_off": ("if (-not (Test-Path 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows NT\\DNSClient')) { New-Item -Path 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows NT\\DNSClient' -Force | Out-Null }; "
                  "Set-ItemProperty 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows NT\\DNSClient' -Name EnableMulticast -Value 0 -Type DWord",
                  "Dezactivează LLMNR"),
    "tls_old_off": ("foreach ($p in 'SSL 2.0','SSL 3.0','TLS 1.0','TLS 1.1') { $k = \"HKLM:\\SYSTEM\\CurrentControlSet\\Control\\SecurityProviders\\SCHANNEL\\Protocols\\$p\\Server\"; "
                    "if (-not (Test-Path $k)) { New-Item -Path $k -Force | Out-Null }; Set-ItemProperty $k -Name Enabled -Value 0 -Type DWord; Set-ItemProperty $k -Name DisabledByDefault -Value 1 -Type DWord }",
                    "Dezactivează SSL 3, TLS 1.0 și 1.1"),
    "spooler_off": ("Stop-Service Spooler -Force -ErrorAction SilentlyContinue; Set-Service Spooler -StartupType Disabled", "Oprește Print Spooler"),
    "remotereg_off": ("Stop-Service RemoteRegistry -Force -ErrorAction SilentlyContinue; Set-Service RemoteRegistry -StartupType Disabled",
                      "Dezactivează Remote Registry"),
    "winrm_local": ("Get-NetFirewallPortFilter -Protocol TCP | Where-Object { $_.LocalPort -contains '5985' -or $_.LocalPort -contains '5986' } | Get-NetFirewallRule | "
                    "Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' } | Set-NetFirewallRule -RemoteAddress LocalSubnet",
                    "WinRM doar din rețeaua locală"),
    "ps2_off": ("try { Uninstall-WindowsFeature PowerShell-V2 -ErrorAction Stop | Out-Null } catch { "
                "Disable-WindowsOptionalFeature -Online -FeatureName MicrosoftWindowsPowerShellV2Root -NoRestart -ErrorAction Stop | Out-Null }",
                "Elimină PowerShell 2.0"),
    "wdigest_off": ("$k = 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\SecurityProviders\\WDigest'; if (-not (Test-Path $k)) { New-Item -Path $k -Force | Out-Null }; "
                    "Set-ItemProperty $k -Name UseLogonCredential -Value 0 -Type DWord", "Dezactivează WDigest"),
    "lsa_ppl": ("Set-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Lsa' -Name RunAsPPL -Value 1 -Type DWord", "Activează protecția LSA"),
    "restrict_anon": ("Set-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Lsa' -Name RestrictAnonymous -Value 1 -Type DWord",
                      "Interzice listarea anonimă"),
    "ntlmv2": ("Set-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Lsa' -Name LmCompatibilityLevel -Value 5 -Type DWord", "Doar NTLMv2"),
    "autorun_off": ("$k = 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\Explorer'; if (-not (Test-Path $k)) { New-Item -Path $k -Force | Out-Null }; "
                    "Set-ItemProperty $k -Name NoDriveTypeAutoRun -Value 255 -Type DWord", "Dezactivează AutoRun"),
    "fw_block_default": ("Set-NetFirewallProfile -All -DefaultInboundAction Block", "Blochează implicit conexiunile intrate"),
    "fw_log": ("Set-NetFirewallProfile -All -LogBlocked True -LogMaxSizeKilobytes 16384", "Activează jurnalul firewall"),
    "defender_extra": ("Set-MpPreference -PUAProtection Enabled -MAPSReporting Advanced -SubmitSamplesConsent SendSafeSamples",
                       "Activează protecția din cloud și PUA"),
    "risky_local": ("$ports = ([string]$env:SM_PORTS).Split(',') | Where-Object { $_ }; if (-not $ports) { return }; "
                    "Get-NetFirewallPortFilter -Protocol TCP | Where-Object { $f = $_; @($ports | Where-Object { $f.LocalPort -contains $_ }).Count } | Get-NetFirewallRule | "
                    "Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' -and $_.Name -ne $env:SM_PANEL } | "
                    "Set-NetFirewallRule -RemoteAddress LocalSubnet",
                    "Restrânge porturile riscante la rețeaua locală"),
}

# porturi care nu ar trebui să fie accesibile din internet
RISKY_PORTS = {21: "FTP", 23: "Telnet", 135: "RPC", 139: "NetBIOS", 445: "Partajare fișiere (SMB)", 1433: "SQL Server",
               3306: "MariaDB/MySQL", 3389: "Remote Desktop", 5432: "PostgreSQL", 5900: "VNC", 5985: "WinRM", 5986: "WinRM",
               6379: "Redis", 9200: "Elasticsearch", 11211: "Memcached", 27017: "MongoDB"}


CATEGORY = {
    "exposure": "Rețea și firewall", "firewall": "Rețea și firewall", "fw_default": "Rețea și firewall", "fw_log": "Rețea și firewall",
    "smb1": "Rețea și firewall", "smb_sign": "Rețea și firewall", "llmnr": "Rețea și firewall", "tls_old": "Rețea și firewall",
    "rdp": "Acces la distanță", "rdp_nla": "Acces la distanță", "rdp_exposed": "Acces la distanță", "winrm": "Acces la distanță",
    "remote_reg": "Acces la distanță", "panel": "Server Manager", "panel_routes": "Server Manager", "panel_rate": "Server Manager",
    "autoblock": "Server Manager", "panel_acl": "Server Manager", "guest": "Conturi și parole", "builtin_admin": "Conturi și parole", "admins": "Conturi și parole",
    "lockout": "Conturi și parole", "minpw": "Conturi și parole", "ntlm": "Conturi și parole", "wdigest": "Conturi și parole",
    "lsa_ppl": "Conturi și parole", "restrict_anon": "Conturi și parole", "audit": "Conturi și parole",
    "defender": "Protecție Windows", "defender_extra": "Protecție Windows", "updates": "Protecție Windows", "uac": "Protecție Windows",
    "ps2": "Protecție Windows", "autorun": "Protecție Windows", "spooler": "Protecție Windows", "backup": "Date și backup",
}
CAT_ORDER = ["Rețea și firewall", "Acces la distanță", "Conturi și parole", "Protecție Windows", "Server Manager", "Date și backup", "Altele"]


def _remote_is_public(remote: str) -> bool:
    """True dacă o regulă permite și adrese din internet (nu doar rețeaua locală / adrese private)."""
    parts = [x.strip() for x in (remote or "").split(",") if x.strip()]
    if not parts:
        return True
    for x in parts:
        xl = x.lower()
        if xl in ("any", "*", "internet", "defaultgateway"):
            return True
        if xl in ("localsubnet", "localsubnet4", "localsubnet6", "intranet", "dns", "dhcp", "wins", "playtonet", "rmtintranet"):
            continue
        try:
            first = x.split("-")[0].split("/")[0]
            if not ipaddress.ip_address(first).is_private:
                return True
        except ValueError:
            return True
    return False


def _norm_path(p: str) -> str:
    p = p.strip().lower()
    for var, val in (("%systemroot%", "c:\\windows"), ("%windir%", "c:\\windows"), ("%programfiles(x86)%", "c:\\program files (x86)"),
                     ("%programfiles%", "c:\\program files"), ("%systemdrive%", "c:")):
        p = p.replace(var, val)
    return p


def _package_ok(ru: dict, path: str) -> bool:
    """Windows creează reguli „orice port, orice program” pentru aplicațiile din pachete (ex. „Windows Feature Experience Pack”),
    dar legate de pachet: PackageFamilyName (Nume_editor) sau SID-ul pachetului. Ele nu deschid nimic pentru celelalte programe."""
    pfn, pkg = (ru.get("pfn") or "").strip().lower(), (ru.get("pkg") or "").strip().lower()
    if pfn:
        name, _, pub = pfn.rpartition("_")
        # C:\Windows\SystemApps\Nume_editor\… sau C:\Program Files\WindowsApps\Nume_versiune_arhitectură__editor\…
        return any(d.startswith(name + "_") and d.endswith("_" + pub) for d in path.split("\\")[:-1])
    if pkg.startswith("s-1-15-"):
        return "\\windowsapps\\" in path or "\\systemapps\\" in path
    return True


def exposure(r: dict) -> list:
    """Porturile TCP pe care ascultă serverul pe toate interfețele și pe care firewall-ul le permite din internet."""
    rules = r.get("allowRules") or []
    seen, out = set(), []
    for l in r.get("listen") or []:
        addr = (l.get("addr") or "").lower()
        if addr.startswith("127.") or addr in ("::1",):
            continue
        port, path = int(l.get("port") or 0), _norm_path(l.get("path") or "")
        if (port, l.get("proc")) in seen:
            continue
        item = None
        for ru in rules:
            if ru.get("wfd"):          # valabilă doar pentru Wi-Fi Direct (marcajul TTK din registru; Get-NetFirewall… nu-l arată)
                continue
            if (ru.get("proto") or "Any").upper() not in ("TCP", "ANY"):
                continue
            ports = [x.strip() for x in (ru.get("ports") or "Any").split(",")]
            port_ok = "Any" in ports or str(port) in ports or any("-" in x and x.split("-")[0].isdigit() and int(x.split("-")[0]) <= port <= int(x.split("-")[1]) for x in ports)
            prog = _norm_path(ru.get("program") or "Any")
            prog_ok = prog == "any" or (path and prog == path) or (prog == "system" and l.get("proc") == "System")
            if port_ok and prog_ok and _package_ok(ru, path) and _remote_is_public(ru.get("remote")):
                if item:                   # mai multe reguli pentru același port: restrângerea uneia nu ajunge
                    item["more"] += 1
                    continue
                seen.add((port, l.get("proc")))
                item = {"port": port, "proc": l.get("proc") or "", "rule": ru.get("display") or ru.get("name"), "rule_name": ru.get("name"),
                        "risky": RISKY_PORTS.get(port), "more": 0}
                out.append(item)
    out.sort(key=lambda x: (not x["risky"], x["port"]))
    return out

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

    def add(id, title, status, detail, why, fix=None, warn=None, items=None):
        out.append({"id": id, "title": title, "status": status, "detail": detail, "why": why, "cat": CATEGORY.get(id, "Altele"),
                    "fix": fix, "fix_label": FIXES[fix][1] if fix else None, "fix_warning": warn, "items": items})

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
            "Remote Desktop va merge doar din rețeaua locală: dacă îl folosești din afară, îl pierzi până ajungi în rețea. Panoul rămâne accesibil." if exposed else None)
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
    pub = CONFIG.get("public", {})
    if _is_any(pr) and pub.get("active"):        # ales de tine: nu se recomandă o schimbare care ar tăia accesul din afară
        add("panel", "Accesul la Server Manager", "ok", f"Accesibil din internet pe {pub.get('domain')}, cu parolă și cod 2FA",
            "Ai activat adresa publică, deci panoul răspunde de oriunde. Dacă vrei să-l limitezi la anumite adrese, folosește „Permis de la” din "
            "Setări → Acces și securitate; din afara lor nu vei mai putea intra.")
    else:
        add("panel", "Accesul la Server Manager", "warn" if _is_any(pr) else "ok",
            "Panoul este accesibil de oriunde (portul " + str(CONFIG["port"]) + ")" if _is_any(pr) else f"Restrâns la: {pr}",
            "Panoul controlează complet serverul. Ideal, din internet sunt deschise doar porturile site-ului (80/443), iar panoul se accesează prin VPN.",
            "panel_local" if _is_any(pr) else None,
            "Dacă acum ești conectat la panou din afara rețelei locale, vei pierde accesul." if _is_any(pr) else None)

    # --- expunere spre internet
    exp = exposure(r)
    risky = [e for e in exp if e["risky"] and e["port"] != r.get("rdpPort")]
    _cache["risky_ports"] = sorted({str(e["port"]) for e in risky})
    expected = {int(CONFIG["port"]), 80, 443, int(CONFIG.get("public", {}).get("port") or 0)}
    other = [e for e in exp if not e["risky"] and e["port"] not in expected]
    add("exposure", "Porturi deschise spre internet", "bad" if risky else "warn" if other else "ok",
        (f"{len(risky)} porturi riscante permise de oriunde: " + ", ".join(f"{e['port']} ({e['risky']})" for e in risky)) if risky else
        (f"{len(exp)} porturi permise de oriunde; verifică dacă toate trebuie să fie publice" if other else
         "Doar porturile panoului și ale site-ului sunt permise de oriunde"),
        "Firewall-ul Windows permite aceste porturi de la orice adresă. Sunt accesibile din internet dacă routerul le redirecționează "
        "(sau dacă serverul are IP public direct). Serviciile ca partajarea de fișiere, baza de date, WinRM sau RDP nu trebuie să fie publice.",
        "risky_local" if risky else None,
        "Serviciile respective vor merge doar din rețeaua locală (ex: partajarea de fișiere sau baza de date nu vor mai fi accesibile din afară)." if risky else None,
        items=[{**e, "protected": e["rule_name"] in protected_rules()} for e in exp])

    # --- protocoale și servicii de rețea
    if r.get("smbSign") is not None:
        add("smb_sign", "Semnarea SMB (partajarea de fișiere)", "ok" if r["smbSign"] else "warn", "Obligatorie" if r["smbSign"] else "Neobligatorie",
            "Fără semnare, cineva din rețea poate intercepta și modifica traficul de partajare a fișierelor (atacuri „relay”).",
            None if r["smbSign"] else "smb_sign", "Dispozitivele foarte vechi (ex: NAS-uri sau imprimante de dinainte de 2010) s-ar putea să nu mai acceseze partajările.")
    llmnr_off = str(r.get("llmnr")) == "0"
    add("llmnr", "LLMNR (rezolvare de nume în rețeaua locală)", "ok" if llmnr_off else "warn", "Dezactivat" if llmnr_off else "Activ",
        "LLMNR permite unui atacator din rețea să se dea drept alt calculator și să fure parole (atacul „Responder”). DNS-ul obișnuit îl înlocuiește complet.",
        None if llmnr_off else "llmnr_off")
    t = r.get("tls") or {}
    old_on = [n for k, n in (("ssl3", "SSL 3.0"), ("tls10", "TLS 1.0"), ("tls11", "TLS 1.1")) if str(t.get(k)) != "0"]
    add("tls_old", "Protocoale de criptare vechi", "warn" if old_on else "ok",
        ("Permise: " + ", ".join(old_on)) if old_on else "Doar TLS 1.2 și mai noi",
        "SSL 3.0, TLS 1.0 și 1.1 au slăbiciuni cunoscute. Windows le acceptă implicit pentru Remote Desktop și alte servicii.",
        "tls_old_off" if old_on else None,
        "Necesită repornirea serverului. Clienții foarte vechi (Windows 7 neactualizat, programe vechi) nu se vor mai putea conecta." if old_on else None)
    sp = r.get("spooler")
    if sp:
        running = sp.get("status") == "Running"
        add("spooler", "Serviciul de imprimare (Print Spooler)", "warn" if running and not sp.get("shared") else "ok" if not running else "info",
            "Pornit" + (f", {sp['shared']} imprimante partajate" if sp.get("shared") else ", nicio imprimantă partajată") if running else "Oprit",
            "Print Spooler a avut vulnerabilități grave (PrintNightmare). Pe un server care nu partajează imprimante e mai sigur oprit.",
            "spooler_off" if running and not sp.get("shared") else None, "Nu vei mai putea tipări direct de pe server.")
    rg = r.get("remoteReg")
    if rg:
        on = rg.get("status") == "Running" or rg.get("start") not in ("Disabled",)
        st_ro = {"Running": "Pornit", "Stopped": "Oprit"}.get(rg.get("status"), rg.get("status"))
        start_ro = {"Automatic": "automată", "Manual": "manuală (pornește la cerere)", "Disabled": "dezactivată"}.get(rg.get("start"), rg.get("start"))
        add("remote_reg", "Remote Registry", "warn" if on else "ok", f"{st_ro}, pornire {start_ro}",
            "Permite citirea registrului Windows prin rețea. Nu e necesar pe un server administrat local sau prin acest panou.",
            "remotereg_off" if on else None)
    if r.get("winrm") == "Running":
        wexp = [e for e in exp if e["port"] in (5985, 5986)]
        add("winrm", "WinRM (administrare PowerShell la distanță)", "warn" if wexp else "ok",
            "Pornit și permis de oriunde" if wexp else "Pornit, restrâns",
            "WinRM permite rularea de comenzi pe server prin rețea. Dacă nu îl folosești din afară, restrânge-l la rețeaua locală.",
            "winrm_local" if wexp else None)

    # --- protecția Windows
    if r.get("ps2") is not None:
        add("ps2", "PowerShell 2.0", "warn" if r["ps2"] else "ok", "Instalat" if r["ps2"] else "Eliminat",
            "Versiunea veche de PowerShell nu are jurnalizare și e folosită de atacatori ca să ocolească antivirusul.", "ps2_off" if r["ps2"] else None)
    wd = str(r.get("wdigest"))
    add("wdigest", "WDigest (parole în memorie)", "bad" if wd == "1" else "ok", "Activ — parolele stau în clar în memorie" if wd == "1" else "Dezactivat",
        "Cu WDigest activ, un atacator care ajunge pe server poate citi parolele în clar (ex: cu Mimikatz).", "wdigest_off" if wd == "1" else None)
    ppl = str(r.get("runAsPPL")) in ("1", "2")
    add("lsa_ppl", "Protecția procesului LSA", "ok" if ppl else "warn", "Activă" if ppl else "Inactivă",
        "Protejează procesul care ține parolele și tichetele de autentificare împotriva programelor care încearcă să le citească.",
        None if ppl else "lsa_ppl", "Necesită repornirea serverului.")
    ra = str(r.get("restrictAnon")) in ("1", "2")
    add("restrict_anon", "Acces anonim la lista de conturi și partajări", "ok" if ra else "warn", "Interzis" if ra else "Permis parțial",
        "Fără restricție, oricine din rețea poate afla numele conturilor și partajărilor fără parolă — primul pas al unui atac.",
        None if ra else "restrict_anon")
    lm = int(r["lmCompat"]) if str(r.get("lmCompat") or "").isdigit() else 3
    add("ntlm", "Autentificare NTLM", "ok" if lm >= 5 else "warn", f"Nivel {lm}" + (" (doar NTLMv2)" if lm >= 5 else " (se acceptă și LM/NTLMv1 vechi)"),
        "Versiunile vechi LM și NTLMv1 se sparg în câteva minute. Windows modern folosește oricum NTLMv2.",
        None if lm >= 5 else "ntlmv2", "Dispozitivele foarte vechi (de dinainte de Windows Vista) nu se vor mai putea autentifica.")
    ar = str(r.get("autorun"))
    add("autorun", "Pornirea automată de pe stick-uri (AutoRun)", "ok" if ar == "255" else "warn", "Dezactivată" if ar == "255" else "Permisă",
        "Un stick USB infectat poate rula programe singur la introducere.", None if ar == "255" else "autorun_off")
    fwp = r.get("fwProfiles") or []
    allow_in = [p["name"] for p in fwp if (p.get("inbound") or "").lower() == "allow"]
    add("fw_default", "Firewall — conexiuni intrate nepermise explicit", "bad" if allow_in else "ok",
        ("Permise implicit pe profilul: " + ", ".join(allow_in)) if allow_in else "Blocate implicit",
        "Implicit, firewall-ul trebuie să blocheze orice conexiune intrată care nu are o regulă care s-o permită.",
        "fw_block_default" if allow_in else None, "Programele care primeau conexiuni fără regulă (rar) se vor opri până le adaugi o regulă.")
    nolog = [p["name"] for p in fwp if p.get("logBlocked") != "True"]
    add("fw_log", "Jurnalul conexiunilor blocate", "warn" if nolog else "ok", "Dezactivat" if nolog else "Activ pe toate profilurile",
        "Jurnalul arată cine încearcă să se conecteze și e blocat — util pentru a vedea atacurile și pentru statisticile din Trafic și acces.",
        "fw_log" if nolog else None)
    mpp = r.get("mpPrefs")
    if mpp:
        weak = mpp.get("pua") != 1 or mpp.get("maps") == 0
        add("defender_extra", "Antivirus — protecție din cloud și programe nedorite", "warn" if weak else "ok",
            ("Programe nedorite (PUA): " + ("blocate" if mpp.get("pua") == 1 else "nu se blochează") + " · protecție din cloud: " +
             ("activă" if mpp.get("maps") else "oprită")),
            "Protecția din cloud recunoaște amenințările noi în câteva secunde, iar PUA blochează programele care nu sunt viruși, dar fac rău (adware, mineri).",
            "defender_extra" if weak else None)

    # --- panoul
    try:
        from . import ratelimit
        from .main import route_audit
        ra_ = route_audit()
        add("panel_routes", "Rutele panoului", "bad" if ra_["unprotected"] else "ok",
            ("Fără autentificare: " + ", ".join(ra_["unprotected"])) if ra_["unprotected"] else
            f"Toate cele {ra_['total'] - ra_['public']} rute cer autentificare (în afară de {ra_['public']} publice: login, imagini, formularul site-ului)",
            "Fiecare funcție a panoului trebuie să ceară autentificare. Verificarea se face automat la fiecare versiune.")
        rs = ratelimit.status()
        add("panel_rate", "Limitarea cererilor spre panou", "ok",
            f"Max. {rs['api_per_min']} cereri/minut pe IP · scanerele ({rs['probe_limit']} cereri suspecte în {rs['probe_window_min']} min) sunt oprite"
            + (f" · {len(rs['banned'])} oprite acum" if rs["banned"] else ""),
            "Oprește încercările automate de a ghici adrese sau parole ale panoului și le trimite blocării automate din firewall.")
    except Exception:
        pass

    # --- drepturile pe dosarul panoului (cod rulat ca SYSTEM, secrete în data\)
    try:
        from . import hardening
        h = hardening.status()
        if h.get("applicable"):
            add("panel_acl", "Drepturi pe dosarul Server Manager", "ok" if h.get("ok") else "bad",
                "Doar SYSTEM și Administratorii pot modifica panoul și citi datele lui" if h.get("ok")
                else (f"Datele panoului sunt accesibile și pentru: {', '.join(h['exposed_to'])}" if h.get("exposed_to")
                      else h.get("error") or "Drepturile nu au fost încă restrânse"),
                "Codul panoului rulează ca SYSTEM, iar data\\ conține parolele, secretele 2FA și cheile. Un cont Windows obișnuit "
                "nu trebuie să le poată citi sau modifica.", None if h.get("ok") else "panel_acl")
    except Exception:
        pass

    # --- backup: și copiile pe care și le fac singure aplicațiile
    from . import backupcheck
    b = backupcheck.check()
    add("backup", "Copii de siguranță", b["status"], b["detail"],
        "Ține cel puțin o copie pe alt disc sau pe un NAS și, ideal, una în afara biroului. O copie pe același disc nu ajută la defectarea discului sau la ransomware.")
    out[-1]["copies"] = b["rows"]

    # --- blocare automată
    ab = ab_cfg()
    add("autoblock", "Blocare automată a atacatorilor", "ok" if ab["enabled"] else "warn",
        "Activă" if ab["enabled"] else "Oprită",
        "Blochează în firewall IP-urile care încearcă multe parole greșite (Windows, Remote Desktop sau panou).")

    order = {"bad": 0, "warn": 1, "info": 3, "ok": 2}
    out.sort(key=lambda c: order[c["status"]])
    scored = [c for c in out if c["status"] != "info"]
    score = round(100 * sum(1 for c in scored if c["status"] == "ok") / max(len(scored), 1))
    return {"checks": out, "categories": CAT_ORDER, "score": score, "bad": sum(c["status"] == "bad" for c in out),
            "warn": sum(c["status"] == "warn" for c in out), "time": datetime.now().isoformat(timespec="seconds")}


def _panel_ports() -> set[int]:
    """Porturile prin care se ajunge la panou: al lui, cel public și cele ale serverului web."""
    return {int(CONFIG["port"]), int(CONFIG.get("public", {}).get("port") or 0), 80, 443} - {0}


def _opens_panel(ports: str) -> bool:
    for x in (ports or "Any").replace(" ", "").split(","):
        a, _, b = x.partition("-")
        if x.lower() in ("any", "*", "") or a.isdigit() and any(int(a) <= p <= int(b if b.isdigit() else a) for p in _panel_ports()):
            return True
    return False


def guard_remote(user_ip: str, rule: str = "", ports: list[str] | None = None):
    """Cine e conectat din afara rețelei locale poate restrânge doar reguli de care panoul nu are nevoie, ca să nu-și taie accesul.
    Se dă numele regulii sau porturile ale căror reguli urmează să fie schimbate."""
    if _is_private(user_ip):
        return
    want = {str(p) for p in ports or []}
    hit = [x for x in _as_list(_raw(True).get("allowRules"))
           if (x["name"].lower() == rule.lower() if rule else want & set((x.get("ports") or "").split(",")))]
    if rule and not hit:
        raise SecurityError("Nu am găsit regula printre cele pornite care permit intrarea. Apasă „Verifică din nou”.")
    for x in hit:
        if _opens_panel(x.get("ports")):
            raise SecurityError(f"Ești conectat din afara rețelei locale, iar regula „{x.get('display') or x['name']}” acoperă și porturile panoului: "
                                "ai putea pierde accesul. Fă această schimbare din birou.")


def apply_fix(fix_id: str, user_ip: str):
    if not IS_WINDOWS:
        raise SecurityError("Disponibil doar pe Windows.")
    if fix_id not in FIXES:
        raise SecurityError("Reparație necunoscută.")
    if fix_id == "panel_local" and CONFIG.get("public", {}).get("active"):
        raise SecurityError("Adresa publică a panoului e activă: restrângerea ți-ar tăia accesul din afara rețelei. Dacă asta vrei, folosește „Permis de la” din Setări.")
    if fix_id == "panel_local" and not _is_private(user_ip):
        raise SecurityError("Ești conectat din afara rețelei locale — această schimbare te-ar deconecta. Fă-o din birou.")
    if fix_id in ("rdp_local", "risky_local", "winrm_local"):
        try:
            guard_remote(user_ip, ports={"rdp_local": [_cache.get("raw", (0, {}))[1].get("rdpPort", 3389)], "winrm_local": ["5985", "5986"],
                                         "risky_local": _cache.get("risky_ports", [])}[fix_id])
        except WinOpsError as e:
            raise SecurityError(str(e))
    if fix_id == "panel_acl":
        from . import hardening
        try:
            hardening.apply()
        except Exception as e:  # noqa: BLE001
            raise SecurityError(f"Nu am putut restrânge drepturile: {e}")
        CONFIG["acl_version"] = hardening.ACL_VERSION
        from .config import save_config
        save_config(CONFIG)
        return
    raw = _cache.get("raw", (0, {}))[1]
    try:
        ps(FIXES[fix_id][0], {"PANEL": CONFIG["panel_firewall_rule"], "RDPPORT": raw.get("rdpPort", 3389),
                              "PORTS": ",".join(_cache.get("risky_ports", []))}, timeout=300)
    except WinOpsError as e:
        raise SecurityError(str(e))
    _cache.pop("raw", None)
    if fix_id == "panel_local":
        from . import webguard, website
        try:
            webguard.set_allowed("LocalSubnet")
        except (website.SiteError, OSError) as e:
            raise SecurityError(f"Regula din firewall e schimbată, dar serverul web nu a preluat-o pentru adresa fără port: {e}")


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
_ab_status = {"last_run": None, "last_error": None, "last_seen": {}, "sources": []}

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
    try:
        ipaddress.ip_network(ip, strict=False)
    except ValueError:                       # „*” ar șterge toate blocările
        raise SecurityError("Adresă IP invalidă.") from None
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


_BLOCK = ("$p=@{Name=$env:SM_N; DisplayName=$env:SM_D; Direction='Inbound'; Action='Block'; Group='ServerManager-AutoBlock'; RemoteAddress=$env:SM_IP; Profile='Any'};"
          "Remove-NetFirewallRule -Name $env:SM_N -ErrorAction SilentlyContinue; New-NetFirewallRule @p | Out-Null")


def block(ip: str, reason: str, count: int = 0, hours: int | None = None, by: str = "automat"):
    ok, why = can_block(ip) if by == "automat" else (True, "")
    if not ok:
        return False
    hours = ab_cfg()["block_hours"] if hours is None else hours
    ps(_BLOCK, {"N": _rule_name(ip), "D": f"Blocat automat: {ip}", "IP": ip})
    now = datetime.now()
    with _ab_lock:
        st = _state()
        st["blocked"][ip] = {"since": now.isoformat(timespec="seconds"), "reason": reason, "count": count, "by": by,
                             "expires": (now + timedelta(hours=hours)).isoformat(timespec="seconds") if hours else None}
        st["history"].insert(0, {"time": now.isoformat(timespec="seconds"), "ip": ip, "action": "blocat", "reason": reason, "count": count, "by": by})
        _save_state(st)
    auth.audit(by, "blocare automată" if by == "automat" else "blocare IP", f"{ip} — {reason} ({count})", "")
    _log_attack(ip, reason, by)
    if by == "automat":
        try:
            from . import alerts
            alerts.on_block(ip, reason)
        except Exception:
            pass
    return True


def reblock():
    """După restaurarea pe alt Windows: IP-urile blocate sunt în lista panoului, dar regulile lor de firewall nu mai există."""
    now = datetime.now()
    for ip, v in list(_state()["blocked"].items()):
        if not v.get("expires") or datetime.fromisoformat(v["expires"]) > now:
            ps(_BLOCK, {"N": _rule_name(ip), "D": f"Blocat automat: {ip}", "IP": ip})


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


ATTACK_FILE = DATA_DIR / "attacks.json"


def _log_attack(ip: str, reason: str, by: str):
    """Istoric lung al blocărilor (pentru statistici pe zile și țări)."""
    try:
        from . import geoip
        cc = geoip.country(ip) if geoip.available() else None
    except Exception:
        cc = None
    with _ab_lock:
        h = read_json(ATTACK_FILE, [])
        h.insert(0, {"time": datetime.now().isoformat(timespec="seconds"), "ip": ip, "reason": reason, "by": by, "cc": cc})
        write_json(ATTACK_FILE, h[:20000])


def attack_stats(days: int = 30) -> dict:
    from collections import Counter
    from . import geoip
    h = read_json(ATTACK_FILE, [])
    since = (datetime.now() - timedelta(days=days)).isoformat()
    recent = [x for x in h if x["time"] >= since]
    for x in recent:
        if not x.get("cc") and geoip.available():
            x["cc"] = geoip.country(x["ip"])
    per_day = Counter(x["time"][:10] for x in recent)
    day_list = [((datetime.now() - timedelta(days=i)).date().isoformat()) for i in range(days - 1, -1, -1)]
    kind = lambda r: "scanare panou" if "scanare" in r else "parole greșite" if "autentific" in r else "manual" if not r else "altele"
    return {"total": len(recent), "all_time": len(h),
            "per_day": [{"day": d, "count": per_day.get(d, 0)} for d in day_list],
            "countries": [{"cc": c or "", "count": n} for c, n in Counter(x.get("cc") for x in recent).most_common(15)],
            "reasons": [{"reason": r, "count": n} for r, n in Counter(kind(x.get("reason") or "") for x in recent).most_common()],
            "recent": recent[:100]}


def ab_overview() -> dict:
    st = _state()
    blocked = [{"ip": ip, **v} for ip, v in st["blocked"].items()]
    blocked.sort(key=lambda x: x["since"], reverse=True)
    return {"config": ab_cfg(), "blocked": blocked, "history": st["history"][:200], "status": {
        "last_run": _ab_status["last_run"], "last_error": _ab_status["last_error"],
        "sources": _ab_status["sources"],
        "watching": sorted(({"ip": k, "count": sum(v.values()), "where": _where(v)} for k, v in _ab_status["last_seen"].items()),
                           key=lambda x: -x["count"])[:20]}}


def _where(by_src: dict[str, int]) -> str:
    """{"AI Hub": 3, "Dosare": 2} → „AI Hub 3, Dosare 2”; o singură sursă rămâne fără număr."""
    if len(by_src) == 1:
        return next(iter(by_src))
    return ", ".join(f"{k} {n}" for k, n in sorted(by_src.items(), key=lambda x: -x[1]))


def _forgiven(minutes: int) -> set[str]:
    """IP-urile deblocate de mână de curând: greșelile lor vechi sunt încă în jurnale și i-ar bloca la loc într-un minut."""
    since = (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    return {h["ip"] for h in _state()["history"] if h["action"] == "deblocat" and h.get("by") != "automat" and h["time"] >= since}


def _ab_cycle():
    c = ab_cfg()
    now = datetime.now()
    # 1) deblochează ce a expirat
    for ip, v in list(_state()["blocked"].items()):
        if v.get("expires") and datetime.fromisoformat(v["expires"]) < now:
            unblock(ip)
    if not c["enabled"]:
        _ab_status["last_seen"], _ab_status["sources"] = {}, []
        return
    # 2) adună eșecurile: Windows (4625 + RDP 140) + panou + AI Hub și Dosare (din jurnalele lor)
    counts: dict[str, dict[str, int]] = {}

    def add(src: str, ip: str, n: int):
        by_src = counts.setdefault(ip, {})
        by_src[src] = by_src.get(src, 0) + n
    for item in _as_list(ps(_FAIL_SCRIPT, {"MIN": c["window_minutes"]}, timeout=120)):
        add("Windows", item["ip"], int(item["count"]))
    for ip, n in auth.recent_ip_failures(c["window_minutes"] * 60).items():
        add("Server Manager", ip, n)
    from . import applogins
    apps, sources = applogins.failures(c["window_minutes"])
    for name, ips in apps.items():
        for ip, n in ips.items():
            add(name, ip, n)
    _ab_status["last_seen"] = counts
    _ab_status["sources"] = [{"name": "Windows", "error": None}, {"name": "Server Manager", "error": None}, *sources]
    skip = set(_state()["blocked"]) | _forgiven(c["window_minutes"])
    for ip, by_src in counts.items():
        n = sum(by_src.values())
        if n >= c["threshold"] and ip not in skip:
            block(ip, f"{n} autentificări eșuate în {c['window_minutes']} min ({_where(by_src)})", n)
    # scanere: multe cereri spre adrese inexistente sau protejate ale panoului
    from . import ratelimit
    for ip, n in ratelimit.recent_probes(ratelimit.PROBE_WINDOW).items():
        if ip not in skip:
            block(ip, f"{n} cereri suspecte spre panou (scanare)", n)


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
