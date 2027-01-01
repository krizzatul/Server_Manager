"""Operații Windows prin PowerShell: servicii, firewall, evenimente de acces, erori sistem.

Valorile venite din browser NU sunt niciodată lipite în textul scriptului: le transmitem prin
variabile de mediu ($env:SM_*), deci nu există risc de injecție de comenzi.
"""
import base64
import json
import os
import re
import subprocess
import time
from collections import Counter
from pathlib import Path

from .config import CONFIG, IS_WINDOWS, sysexe


class WinOpsError(Exception):
    pass


def ps(script: str, args: dict | None = None, timeout: int = 60):
    if not IS_WINDOWS:
        raise WinOpsError("Funcția este disponibilă doar pe Windows.")
    env = dict(os.environ)
    for k, v in (args or {}).items():
        env[f"SM_{k}"] = str(v)
    full = (
        "$ErrorActionPreference='Stop';"
        "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;"
        "$ProgressPreference='SilentlyContinue';"
        "try {\n" + script + "\n} catch { [Console]::Out.Write((@{__error=$_.Exception.Message} | ConvertTo-Json -Compress)); exit 1 }\n"
        # fără „exit 0” explicit, PowerShell iese cu 1 dacă ultima comandă a avut o eroare ne-fatală
        # (ex: „nu există evenimente”), deși scriptul a reușit
        "exit 0"
    )
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    # -EncodedCommand evită orice problemă de ghilimele pe linia de comandă
    encoded = base64.b64encode(full.encode("utf-16-le")).decode("ascii")
    r = subprocess.run(
        [sysexe("powershell.exe"), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        capture_output=True, env=env, timeout=timeout, creationflags=flags,
    )
    out = r.stdout.decode("utf-8", errors="replace").strip()
    if r.returncode != 0:
        try:
            msg = json.loads(out)["__error"]
        except Exception:
            msg = _decode_stderr(r.stderr.decode("utf-8", errors="replace")) or out
        raise WinOpsError(_clean_error(msg) if msg else f"PowerShell a ieșit cu codul {r.returncode} fără mesaj")
    if not out:
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return out


def _decode_stderr(err: str) -> str:
    """PowerShell pornit cu -EncodedCommand scrie erorile în format CLIXML; extragem textul din el."""
    err = err.strip()
    if "#< CLIXML" not in err:
        return err
    import html
    parts = re.findall(r'<S S="Error">(.*?)</S>', err, re.S)
    text = "".join(parts).replace("_x000D_", "").replace("_x000A_", "\n")
    return html.unescape(text).strip()


def _clean_error(err: str) -> str:
    lines = [l for l in err.splitlines() if l.strip() and not l.strip().startswith(("At line", "+ ", "CategoryInfo", "FullyQualifiedErrorId"))]
    return " ".join(lines)[:500] or "Eroare PowerShell"


def _as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


_cache: dict[str, tuple[float, object]] = {}


def _cached(key: str, ttl: float, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = fn()
    _cache[key] = (time.time(), val)
    return val


def _invalidate(prefix: str):
    for k in list(_cache):
        if k.startswith(prefix):
            _cache.pop(k)


# =========================== SERVICII ===========================
def list_services(force=False):
    if force:
        _invalidate("svc")
    return _cached("svc", 10, lambda: _as_list(ps(
        "Get-CimInstance Win32_Service | ForEach-Object { [pscustomobject]@{"
        "name=$_.Name; display=$_.DisplayName; state=$_.State; start=$_.StartMode;"
        "pid=$_.ProcessId; account=$_.StartName; description=$_.Description } } | ConvertTo-Json -Compress"
    )))


def exact_name(name: str, what: str = "") -> str:
    """Un singur obiect Windows, cu numele lui exact. Comenzile PowerShell acceptă și modele („*”, „Server?”), care ar atinge
    dintr-o dată toate serviciile sau regulile, inclusiv cele protejate."""
    if not name or re.search(r"[*?\[\]`\x00-\x1f]", name):
        raise WinOpsError("Nume invalid" + (f" de {what}" if what else "") + ": trebuie numele exact, fără * ? [ ] `.")
    return name


def service_action(name: str, action: str):
    exact_name(name, "serviciu")
    cmds = {
        "start": "Start-Service -Name $env:SM_NAME",
        "stop": "Stop-Service -Name $env:SM_NAME -Force",
        "restart": "Restart-Service -Name $env:SM_NAME -Force",
    }
    if action not in cmds:
        raise WinOpsError("Acțiune necunoscută")
    ps(cmds[action], {"NAME": name}, timeout=90)
    _invalidate("svc")


def service_startup(name: str, mode: str):
    exact_name(name, "serviciu")
    if mode not in ("Automatic", "Manual", "Disabled"):
        raise WinOpsError("Mod de pornire invalid")
    ps("Set-Service -Name $env:SM_NAME -StartupType $env:SM_MODE", {"NAME": name, "MODE": mode})
    _invalidate("svc")


# =========================== FIREWALL ===========================
_FW_LIST = r"""
$pf = @{}; Get-NetFirewallPortFilter -All | ForEach-Object { $pf[$_.InstanceID] = $_ }
$af = @{}; Get-NetFirewallAddressFilter -All | ForEach-Object { $af[$_.InstanceID] = $_ }
$ap = @{}; Get-NetFirewallApplicationFilter -All | ForEach-Object { $ap[$_.InstanceID] = $_ }
Get-NetFirewallRule | ForEach-Object {
  $p = $pf[$_.Name]; $a = $af[$_.Name]; $g = $ap[$_.Name]
  [pscustomobject]@{
    name=$_.Name; display=$_.DisplayName; group=$_.DisplayGroup
    enabled=[string]$_.Enabled; direction=[string]$_.Direction; action=[string]$_.Action
    profile=[string]$_.Profile
    protocol=$(if($p){[string]$p.Protocol}else{''})
    localPort=$(if($p){($p.LocalPort -join ',')}else{''})
    remotePort=$(if($p){($p.RemotePort -join ',')}else{''})
    remoteAddress=$(if($a){($a.RemoteAddress -join ',')}else{''})
    program=$(if($g){[string]$g.Program}else{''})
  }
} | ConvertTo-Json -Compress
"""


def list_firewall_rules(force=False):
    if force:
        _invalidate("fw")
    return _cached("fw_rules", 30, lambda: _as_list(ps(_FW_LIST, timeout=120)))


def firewall_profiles():
    return _cached("fw_prof", 10, lambda: _as_list(ps(
        "Get-NetFirewallProfile | ForEach-Object { [pscustomobject]@{"
        "name=$_.Name; enabled=[string]$_.Enabled; inbound=[string]$_.DefaultInboundAction;"
        "outbound=[string]$_.DefaultOutboundAction; logBlocked=[string]$_.LogBlocked;"
        "logAllowed=[string]$_.LogAllowed; logFile=[Environment]::ExpandEnvironmentVariables($_.LogFileName) } } | ConvertTo-Json -Compress"
    )))


PROTECTED_WEB_RULES = ("ServerManager-Web-HTTP", "ServerManager-Web-HTTPS", "ServerManager-Web-HTTP3")


def protected_rules() -> list[str]:
    return [CONFIG["panel_firewall_rule"], *PROTECTED_WEB_RULES]


def _protect(name: str):
    name = exact_name(name, "regulă").strip().lower()             # Windows nu ține cont de majuscule
    if name.startswith("sm-geo-"):
        raise WinOpsError("Regulile de blocare pe țări se administrează din Firewall → Blocare pe țări.")
    if name == CONFIG["panel_firewall_rule"].lower():
        raise WinOpsError("Regula care permite accesul la panou nu poate fi modificată de aici (te-ai bloca singur).")
    if name in [x.lower() for x in PROTECTED_WEB_RULES]:
        raise WinOpsError("Regula serverului web se administrează din aplicația „Site web” (pornire/oprire).")


def check_rule(name: str):
    """Regula poate fi modificată din panou? (nume exact, nu e a panoului sau a serverului web)"""
    _protect(name)


def firewall_rule_toggle(name: str, enable: bool):
    _protect(name)
    ps(("Enable" if enable else "Disable") + "-NetFirewallRule -Name $env:SM_NAME", {"NAME": name})
    _invalidate("fw")


def firewall_rule_delete(name: str):
    _protect(name)
    ps("Remove-NetFirewallRule -Name $env:SM_NAME", {"NAME": name})
    _invalidate("fw")


_PORT_RE = re.compile(r"^(Any|\d{1,5}(-\d{1,5})?(,\d{1,5}(-\d{1,5})?)*)$")
_ADDR_RE = re.compile(r"^(Any|LocalSubnet|[0-9A-Fa-f.:/\-]+(,[0-9A-Fa-f.:/\-]+)*)$")


def firewall_rule_create(d: dict) -> str:
    display = (d.get("display") or "").strip()
    if not display or len(display) > 100:
        raise WinOpsError("Numele regulii este obligatoriu (max 100 caractere).")
    direction = d.get("direction")
    action = d.get("action")
    protocol = d.get("protocol", "TCP")
    profile = d.get("profile", "Any")
    local_port = (d.get("localPort") or "Any").replace(" ", "")
    remote_addr = (d.get("remoteAddress") or "Any").replace(" ", "")
    program = (d.get("program") or "").strip()
    if direction not in ("Inbound", "Outbound"):
        raise WinOpsError("Direcție invalidă")
    if action not in ("Allow", "Block"):
        raise WinOpsError("Acțiune invalidă")
    if protocol not in ("TCP", "UDP", "Any"):
        raise WinOpsError("Protocol invalid")
    if profile not in ("Any", "Domain", "Private", "Public"):
        raise WinOpsError("Profil invalid")
    if not _PORT_RE.match(local_port):
        raise WinOpsError("Port invalid (ex: 80 sau 80,443 sau 5000-5100)")
    if protocol == "Any" and local_port != "Any":
        raise WinOpsError("Pentru porturi alege TCP sau UDP.")
    if not _ADDR_RE.match(remote_addr):
        raise WinOpsError("Adresă invalidă (ex: 1.2.3.4, 10.0.0.0/24, LocalSubnet, Any)")
    name = "SM-" + str(int(time.time() * 1000))
    script = (
        "$p=@{Name=$env:SM_NAME; DisplayName=$env:SM_DISPLAY; Direction=$env:SM_DIR; Action=$env:SM_ACT;"
        "Profile=$env:SM_PROF; Group='ServerManager'; RemoteAddress=($env:SM_ADDR -split ',')};"
        "if($env:SM_PROTO -ne 'Any'){ $p.Protocol=$env:SM_PROTO };"
        "if($env:SM_PORT -ne 'Any'){ $p.LocalPort=($env:SM_PORT -split ',') };"
        "if($env:SM_PROG){ $p.Program=$env:SM_PROG };"
        "New-NetFirewallRule @p | Out-Null"
    )
    ps(script, {"NAME": name, "DISPLAY": display, "DIR": direction, "ACT": action, "PROF": profile,
                "ADDR": remote_addr, "PROTO": protocol, "PORT": local_port, "PROG": program})
    _invalidate("fw")
    return name


def firewall_rule_restrict(name: str):
    """Restrânge o regulă care permite intrarea la rețeaua locală (nu se mai poate ajunge la port din internet)."""
    _protect(name)
    ps("$r = Get-NetFirewallRule -Name $env:SM_NAME -ErrorAction Stop; "
       "if ($r.Direction -ne 'Inbound' -or $r.Action -ne 'Allow') { throw 'Doar regulile care permit intrarea pot fi restrânse.' }; "
       "Set-NetFirewallRule -Name $env:SM_NAME -RemoteAddress LocalSubnet", {"NAME": name})
    _invalidate("fw")


def firewall_set_logging(enable: bool):
    ps("Set-NetFirewallProfile -All -LogBlocked $env:SM_V -LogMaxSizeKilobytes 16384", {"V": "True" if enable else "False"})
    _invalidate("fw")


def firewall_blocked(limit_lines: int = 5000):
    """Citește jurnalul firewall (pfirewall.log) și rezumă conexiunile blocate."""
    profiles = firewall_profiles()
    files = {p.get("logFile") for p in profiles if p.get("logFile")}
    entries = []
    for f in files:
        path = Path(f)
        if not path.exists():
            continue
        entries.extend(_tail_firewall_log(path, limit_lines))
    entries.sort(key=lambda e: e["time"], reverse=True)
    drops = [e for e in entries if e["action"] == "DROP"]
    top_ips = Counter(e["src"] for e in drops if e["dir"] == "RECEIVE").most_common(15)
    top_ports = Counter(f'{e["proto"]}/{e["dport"]}' for e in drops if e["dir"] == "RECEIVE").most_common(15)
    logging_on = any(p.get("logBlocked") == "True" for p in profiles)
    return {
        "logging": logging_on,
        "recent": drops[:300],
        "top_ips": [{"ip": ip, "count": c} for ip, c in top_ips],
        "top_ports": [{"port": p, "count": c} for p, c in top_ports],
        "total": len(drops),
    }


def _tail_firewall_log(path: Path, n: int):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(size - 1_500_000, 0))
            data = f.read().decode("utf-8", errors="replace").splitlines()[-n:]
    except PermissionError:
        raise WinOpsError("Nu pot citi jurnalul firewall — panoul trebuie să ruleze ca administrator/SYSTEM.")
    out = []
    for line in data:
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 8:
            continue
        # date time action protocol src-ip dst-ip src-port dst-port ... path
        out.append({
            "time": f"{parts[0]} {parts[1]}", "action": parts[2], "proto": parts[3],
            "src": parts[4], "dst": parts[5], "sport": parts[6], "dport": parts[7],
            "dir": parts[-1] if parts[-1] in ("SEND", "RECEIVE") else "",
        })
    return out


# =========================== ACCES (evenimente de logon) ===========================
_LOGON_SCRIPT = r"""
$h = [int]$env:SM_HOURS
try { $ev = Get-WinEvent -FilterHashtable @{LogName='Security'; Id=4624,4625; StartTime=(Get-Date).AddHours(-$h)} -MaxEvents 3000 -ErrorAction Stop }
catch { if ($_.FullyQualifiedErrorId -like 'NoMatchingEventsFound*') { $ev = @() } else { throw } }
$ev | ForEach-Object {
  $e = $_; $x = [xml]$e.ToXml(); $d = @{}
  foreach ($n in $x.Event.EventData.Data) { $d[$n.Name] = $n.'#text' }
  $lt = [int]$d['LogonType']
  if ($e.Id -eq 4625 -or $lt -eq 10 -or ($lt -eq 3 -and $d['IpAddress'] -and $d['IpAddress'] -notin @('-','::1','127.0.0.1'))) {
    [pscustomobject]@{ time=$e.TimeCreated.ToString('s'); ok=($e.Id -eq 4624); user=$d['TargetUserName'];
      domain=$d['TargetDomainName']; ip=$d['IpAddress']; type=$lt; process=$d['ProcessName'] }
  }
} | ConvertTo-Json -Compress
"""

LOGON_TYPES = {2: "Local", 3: "Rețea (SMB etc.)", 4: "Batch", 5: "Serviciu", 7: "Deblocare", 8: "Rețea text clar",
               10: "Remote Desktop", 11: "Local (cache)"}


def logon_events(hours: int = 24):
    hours = max(1, min(int(hours), 24 * 14))

    def load():
        try:
            items = _as_list(ps(_LOGON_SCRIPT, {"HOURS": hours}, timeout=120))
        except WinOpsError as e:
            if "privilege" in str(e).lower() or "unauthorized" in str(e).lower():
                raise WinOpsError("Jurnalul Security necesită drepturi de administrator.")
            raise
        for it in items:
            it["type_name"] = LOGON_TYPES.get(it.get("type"), str(it.get("type")))
        failed = [i for i in items if not i["ok"]]
        top = Counter(i.get("ip") or "-" for i in failed).most_common(15)
        users = Counter(i.get("user") or "-" for i in failed).most_common(10)
        return {
            "events": items[:500],
            "failed_count": len(failed),
            "ok_count": len(items) - len(failed),
            "top_failed_ips": [{"ip": a, "count": c} for a, c in top],
            "top_failed_users": [{"user": a, "count": c} for a, c in users],
        }

    return _cached(f"logon{hours}", 30, load)


# =========================== ERORI SISTEM ===========================
def system_errors(hours: int = 24):
    return _cached("syserr", 60, lambda: _as_list(ps(
        "Get-WinEvent -FilterHashtable @{LogName='System','Application'; Level=1,2; StartTime=(Get-Date).AddHours(-[int]$env:SM_H)}"
        " -MaxEvents 100 -ErrorAction SilentlyContinue | ForEach-Object { [pscustomobject]@{"
        "time=$_.TimeCreated.ToString('s'); log=$_.LogName; source=$_.ProviderName; id=$_.Id; level=$_.LevelDisplayName;"
        "message=([string]$_.Message -split \"`n\")[0].Trim() } } | ConvertTo-Json -Compress",
        {"H": hours}, timeout=60)))
