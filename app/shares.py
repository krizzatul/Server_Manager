"""Partajări de rețea (SMB): listă, creare, drepturi, ștergere, conexiuni active și fișiere deschise.

Valorile venite din browser ajung în PowerShell doar prin $env:SM_* (JSON pentru liste), niciodată în textul scriptului.
"""
import json
import os
import re
from pathlib import Path

from . import files
from .config import BASE_DIR
from . import winops
from .winops import WinOpsError, _as_list, _cached, _invalidate, ps

# Grupuri predefinite (după SID, ca să meargă pe Windows în orice limbă)
GROUPS = {
    "S-1-5-32-544": "Administratori",
    "S-1-5-32-545": "Utilizatori (toate conturile locale)",
    "S-1-1-0": "Oricine (Everyone)",
}
RIGHTS = {"Full": "Control total", "Change": "Citire și scriere", "Read": "Doar citire"}
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,78}\$?$")
_SYSTEM_DIRS = ("windows", "program files", "program files (x86)", "programdata", "users", "system volume information",
                "$recycle.bin", "recovery", "boot", "efi")

_LIST_PS = r"""
function Safe($blk) { try { & $blk } catch { $null } }
$cfg = Safe { Get-SmbServerConfiguration }
$svc = Safe { (Get-Service LanmanServer).Status.ToString() }
$shares = @(Get-SmbShare | ForEach-Object {
  $s = $_
  [pscustomobject]@{ name = $s.Name; path = $s.Path; desc = $s.Description; special = [bool]$s.Special; users = [int]$s.CurrentUsers;
    abe = ($s.FolderEnumerationMode -eq 'AccessBased'); encrypt = [bool]$s.EncryptData; caching = [string]$s.CachingMode;
    access = @(Safe { Get-SmbShareAccess -Name $s.Name } | ForEach-Object {
      $sid = Safe { (New-Object Security.Principal.NTAccount($_.AccountName)).Translate([Security.Principal.SecurityIdentifier]).Value }
      [pscustomobject]@{ account = $_.AccountName; sid = $sid; type = [string]$_.AccessControlType; right = [string]$_.AccessRight } }) }
})
[pscustomobject]@{
  shares = $shares; service = $svc; computer = $env:COMPUTERNAME;
  smb1 = $(if ($cfg) { [bool]$cfg.EnableSMB1Protocol } else { $null });
  signing = $(if ($cfg) { [bool]$cfg.RequireSecuritySignature } else { $null });
  encrypt = $(if ($cfg) { [bool]$cfg.EncryptData } else { $null });
  ips = @(Safe { Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.InterfaceAlias -notlike 'vEthernet*' } | ForEach-Object { $_.IPAddress } })
} | ConvertTo-Json -Depth 6 -Compress
"""

_SESS_PS = r"""
function Safe($blk) { try { & $blk } catch { $null } }
[pscustomobject]@{
  sessions = @(Safe { Get-SmbSession } | ForEach-Object { [pscustomobject]@{ id = [string]$_.SessionId; client = $_.ClientComputerName; user = $_.ClientUserName;
    opens = [int]$_.NumOpens; seconds = [int64]$_.SecondsExists; idle = [int64]$_.SecondsIdle; dialect = $_.Dialect; encrypted = [bool]$_.Encrypted } });
  files = @(Safe { Get-SmbOpenFile } | ForEach-Object { [pscustomobject]@{ id = [string]$_.FileId; path = $_.Path; share = $_.ShareRelativePath;
    client = $_.ClientComputerName; user = $_.ClientUserName; locks = [int]$_.Locks } })
} | ConvertTo-Json -Depth 4 -Compress
"""

# Primește lista de drepturi ca JSON în $env:SM_ACC: [{"sid": "...", "user": "...", "right": "Full|Change|Read"}]
_RESOLVE_PS = r"""
function AccName($a) {
  if ($a.sid) { return (New-Object Security.Principal.SecurityIdentifier($a.sid)).Translate([Security.Principal.NTAccount]).Value }
  return "$env:COMPUTERNAME\$($a.user)"
}
$acc = @($env:SM_ACC | ConvertFrom-Json)
$full = @($acc | Where-Object { $_.right -eq 'Full' } | ForEach-Object { AccName $_ })
$chg  = @($acc | Where-Object { $_.right -eq 'Change' } | ForEach-Object { AccName $_ })
$rd   = @($acc | Where-Object { $_.right -eq 'Read' } | ForEach-Object { AccName $_ })
function GrantNtfs {
  if ($env:SM_NTFS -ne '1') { return }
  foreach ($n in $full) { $null = icacls $env:SM_PATH /grant "${n}:(OI)(CI)F" /C /Q }
  foreach ($n in $chg)  { $null = icacls $env:SM_PATH /grant "${n}:(OI)(CI)M" /C /Q }
  foreach ($n in $rd)   { $null = icacls $env:SM_PATH /grant "${n}:(OI)(CI)RX" /C /Q }
}
"""

_CREATE_PS = _RESOLVE_PS + r"""
if (Get-SmbShare -Name $env:SM_NAME -ErrorAction SilentlyContinue) { throw "Există deja o partajare cu numele $env:SM_NAME." }
if (-not ($full + $chg + $rd)) { throw "Alege cel puțin un cont care are acces." }
$p = @{ Name = $env:SM_NAME; Path = $env:SM_PATH; Description = $env:SM_DESC; CachingMode = 'None';
        FolderEnumerationMode = $(if ($env:SM_ABE -eq '1') { 'AccessBased' } else { 'Unrestricted' }) }
if ($full) { $p.FullAccess = $full }; if ($chg) { $p.ChangeAccess = $chg }; if ($rd) { $p.ReadAccess = $rd }
if ($env:SM_ENC -eq '1') { $p.EncryptData = $true }
New-SmbShare @p | Out-Null
GrantNtfs
"""

_UPDATE_PS = _RESOLVE_PS + r"""
$s = Get-SmbShare -Name $env:SM_NAME
if (-not ($full + $chg + $rd)) { throw "Alege cel puțin un cont care are acces." }
Set-SmbShare -Name $env:SM_NAME -Description $env:SM_DESC -EncryptData ([bool]($env:SM_ENC -eq '1')) -Force `
  -FolderEnumerationMode $(if ($env:SM_ABE -eq '1') { 'AccessBased' } else { 'Unrestricted' })
$want = @{}
foreach ($n in $full) { $want[$n] = 'Full' }; foreach ($n in $chg) { $want[$n] = 'Change' }; foreach ($n in $rd) { $want[$n] = 'Read' }
# întâi acordăm drepturile noi, apoi retragem ce nu mai trebuie (partajarea nu rămâne niciun moment fără acces)
foreach ($k in $want.Keys) { Grant-SmbShareAccess -Name $env:SM_NAME -AccountName $k -AccessRight $want[$k] -Force | Out-Null }
foreach ($a in @(Get-SmbShareAccess -Name $env:SM_NAME)) {
  if ($a.AccessControlType -ne 'Allow' -or -not $want.ContainsKey($a.AccountName)) {
    Revoke-SmbShareAccess -Name $env:SM_NAME -AccountName $a.AccountName -Force | Out-Null
    if ($a.AccessControlType -eq 'Deny') { Unblock-SmbShareAccess -Name $env:SM_NAME -AccountName $a.AccountName -Force -ErrorAction SilentlyContinue | Out-Null }
  }
}
$env:SM_PATH = $s.Path
GrantNtfs
"""


def _smb_firewall() -> list:
    """Regulile de firewall active care lasă portul 445 deschis spre orice adresă."""
    out = []
    try:
        for r in winops.list_firewall_rules():
            if str(r.get("enabled")) != "True" or r.get("direction") != "Inbound" or r.get("action") != "Allow":
                continue
            ports = [x.strip() for x in str(r.get("localPort") or "").split(",")]
            if "445" not in ports:
                continue
            if str(r.get("remoteAddress") or "Any") in ("Any", "*"):
                out.append({"name": r.get("name"), "display": r.get("display") or r.get("name"), "profile": r.get("profile")})
    except Exception:
        pass
    return out


def overview() -> dict:
    def run():
        d = ps(_LIST_PS, timeout=120) or {}
        shares = _as_list(d.get("shares"))
        for s in shares:
            s["access"] = _as_list(s.get("access"))
            for a in s["access"]:
                a["label"] = GROUPS.get(a.get("sid") or "", a.get("account"))
                a["everyone"] = a.get("sid") == "S-1-1-0"
            s["risky"] = any(a["everyone"] and a.get("type") == "Allow" and a.get("right") in ("Full", "Change") for a in s["access"])
        shares.sort(key=lambda s: (s["special"], s["name"].lower()))
        return {"shares": shares, "service": d.get("service"), "computer": d.get("computer") or "",
                "ips": _as_list(d.get("ips")), "smb1": d.get("smb1"), "signing": d.get("signing"), "encrypt": d.get("encrypt"),
                "groups": GROUPS, "rights": RIGHTS}
    return {**_cached("shares", 15, run), "open_rules": _smb_firewall()}


def sessions() -> dict:
    d = ps(_SESS_PS, timeout=60) or {}
    return {"sessions": _as_list(d.get("sessions")), "files": _as_list(d.get("files"))}


def _check_path(path: str) -> str:
    try:
        p = files.safe_path(path)
    except files.FileError as e:
        raise WinOpsError(f"{e} Poți partaja doar dosare din locațiile permise ale panoului (cele din aplicația Fișiere).")
    if not p.is_dir():
        raise WinOpsError("Dosarul nu există.")
    rp = Path(os.path.realpath(p))
    if rp.parent == rp:
        raise WinOpsError("Nu partajez un disc întreg; alege un dosar de pe el.")
    if rp.parts and len(rp.parts) >= 2 and rp.parts[1].lower() in _SYSTEM_DIRS:
        raise WinOpsError("Dosarele de sistem (Windows, Program Files, Users…) nu se partajează.")
    panel = Path(os.path.realpath(BASE_DIR))
    if rp == panel or panel in rp.parents or rp in panel.parents:
        raise WinOpsError("Dosarul panoului conține parole și chei; nu poate fi partajat (nici un dosar care îl cuprinde).")
    if files.holds_secrets(rp):
        raise WinOpsError("Dosarul cuprinde parole sau chei ale unei aplicații; partajează un subdosar.")
    return str(rp)


def _check_access(acc: list, local_users: set) -> list:
    out = []
    for a in acc or []:
        right = a.get("right")
        if right not in RIGHTS:
            raise WinOpsError("Drept necunoscut.")
        if a.get("sid"):
            if a["sid"] not in GROUPS:
                raise WinOpsError("Grup necunoscut.")
            out.append({"sid": a["sid"], "right": right})
        else:
            u = str(a.get("user", ""))
            if u.lower() not in local_users:
                raise WinOpsError(f"Contul {u} nu există pe server.")
            out.append({"user": u, "right": right})
    if not out:
        raise WinOpsError("Alege cel puțin un cont care are acces.")
    return out


def _local_users() -> set:
    from . import winadmin
    return {u["name"].lower() for u in winadmin.users()["users"] if u.get("enabled")}


def create(d: dict) -> str:
    name = str(d.get("name", "")).strip()
    if not _NAME_RE.match(name):
        raise WinOpsError("Nume invalid: litere, cifre, spațiu . _ - (opțional $ la final pentru partajare ascunsă), cel mult 80 de caractere.")
    path = _check_path(str(d.get("path", "")))
    acc = _check_access(d.get("access"), _local_users())
    ps(_CREATE_PS, {"NAME": name, "PATH": path, "DESC": str(d.get("desc", ""))[:200], "ACC": json.dumps(acc),
                    "ABE": "1" if d.get("abe", True) else "0", "ENC": "1" if d.get("encrypt") else "0",
                    "NTFS": "1" if d.get("ntfs", True) else "0"}, timeout=600)
    _invalidate("shares")
    return f"partajare creată: {name} → {path} ({_acc_text(acc)})"


def _existing(name: str) -> dict:
    s = next((x for x in overview()["shares"] if x["name"].lower() == (name or "").lower()), None)
    if not s:
        raise WinOpsError("Partajarea nu există.")
    if s["special"]:
        raise WinOpsError("Partajările de sistem ale Windows (C$, ADMIN$, IPC$) nu se modifică de aici.")
    return s


def update(d: dict) -> str:
    s = _existing(str(d.get("name", "")))
    acc = _check_access(d.get("access"), _local_users())
    ps(_UPDATE_PS, {"NAME": s["name"], "DESC": str(d.get("desc", ""))[:200], "ACC": json.dumps(acc),
                    "ABE": "1" if d.get("abe") else "0", "ENC": "1" if d.get("encrypt") else "0",
                    "NTFS": "1" if d.get("ntfs", True) else "0", "PATH": ""}, timeout=600)
    _invalidate("shares")
    return f"partajare modificată: {s['name']} ({_acc_text(acc)})"


def remove(name: str) -> str:
    s = _existing(name)
    ps("Remove-SmbShare -Name $env:SM_NAME -Force", {"NAME": s["name"]}, timeout=60)
    _invalidate("shares")
    return f"partajare oprită: {s['name']} ({s['path']}); fișierele au rămas pe disc"


def close_session(sid: str):
    if not re.fullmatch(r"\d{1,20}", sid or ""):
        raise WinOpsError("Sesiune invalidă.")
    ps("Close-SmbSession -SessionId ([uint64]$env:SM_ID) -Force", {"ID": sid}, timeout=30)


def close_file(fid: str):
    if not re.fullmatch(r"\d{1,20}", fid or ""):
        raise WinOpsError("Fișier invalid.")
    ps("Close-SmbOpenFile -FileId ([uint64]$env:SM_ID) -Force", {"ID": fid}, timeout=30)


def _acc_text(acc: list) -> str:
    return ", ".join(f"{GROUPS.get(a.get('sid'), a.get('user'))}: {RIGHTS[a['right']].lower()}" for a in acc)
