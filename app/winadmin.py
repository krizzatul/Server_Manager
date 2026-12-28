"""Administrare Windows: sarcini programate, conturi locale și copii de umbră (VSS).

Toate apelurile trec prin winops.ps (PowerShell cu valorile date doar prin variabile de mediu $env:SM_*), deci niciun
text venit din browser nu ajunge în codul scriptului.
"""
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from .config import BASE_DIR, CONFIG, IS_WINDOWS, save_config
from .winops import WinOpsError, _as_list, _cached, _invalidate, exact_name, ps

# ================================================================= SARCINI PROGRAMATE
_TASKS_PS = r"""
function D($d) { if ($d -and $d.Year -gt 2000) { $d.ToString('s') } else { $null } }
$all = Get-ScheduledTask
if ($env:SM_ALL -ne '1') { $all = $all | Where-Object { $_.TaskPath -notlike '\Microsoft\*' } }
@($all | ForEach-Object {
  $i = $_ | Get-ScheduledTaskInfo -ErrorAction SilentlyContinue
  [pscustomobject]@{ path = $_.TaskPath; name = $_.TaskName; state = [string]$_.State; author = $_.Author; desc = $_.Description;
    last = (D $i.LastRunTime); result = $i.LastTaskResult; next = (D $i.NextRunTime); user = $_.Principal.UserId;
    actions = (@($_.Actions | ForEach-Object { ("$($_.Execute) $($_.Arguments)").Trim() }) -join ' ; ');
    triggers = (@($_.Triggers | ForEach-Object { ($_.CimClass.CimClassName -replace '^MSFT_Task','' -replace 'Trigger$','') + $(if ($_.StartBoundary) { ' ' + ([datetime]$_.StartBoundary).ToString('HH:mm') } else { '' }) }) -join ', ') }
}) | ConvertTo-Json -Depth 3 -Compress
"""
TASK_RESULTS = {0: "Succes", 267008: "Pregătită", 267009: "Rulează acum", 267010: "Dezactivată", 267011: "N-a rulat încă",
                267012: "Fără alte rulări", 267014: "Oprită de utilizator", 2147750687: "Rulează deja altă instanță",
                2147942402: "Fișierul nu a fost găsit", 1: "Eroare (cod 1)",
                4294967295: "Închisă forțat"}
TRIG_RO = {"Daily": "zilnic", "Weekly": "săptămânal", "Monthly": "lunar", "Boot": "la pornire", "Logon": "la autentificare",
           "Time": "o dată", "Idle": "la inactivitate", "Event": "la eveniment", "SessionStateChange": "la schimbarea sesiunii",
           "Registration": "la înregistrare", "": ""}


def _protected_task(name: str) -> bool:
    return name.lower().startswith("servermanager")


def tasks(include_microsoft: bool = False) -> list:
    def run():
        out = _as_list(ps(_TASKS_PS, {"ALL": "1" if include_microsoft else "0"}, timeout=180))
        for t in out:
            r = t.get("result")
            t["result_text"] = TASK_RESULTS.get(r, f"Eroare 0x{(r or 0) & 0xFFFFFFFF:08X}") if r is not None else ""
            t["result_ok"] = r in (0, 267009, 267011, 267008, 267012)
            t["triggers"] = ", ".join(
                (TRIG_RO.get(x.split(" ")[0], x.split(" ")[0]) + (" " + x.split(" ", 1)[1] if " " in x else "")).strip()
                for x in (t.get("triggers") or "").split(", ") if x)
            t["protected"] = _protected_task(t.get("name") or "")
            t["microsoft"] = (t.get("path") or "").lower().startswith("\\microsoft\\")
        return out
    return _cached(f"tasks:{int(include_microsoft)}", 30, run)


def task_action(path: str, name: str, action: str):
    if not re.fullmatch(r"\\[^\x00-\x1f\"]{0,240}", path or "") or not re.fullmatch(r"[^\x00-\x1f\"\\/]{1,200}", name or ""):
        raise WinOpsError("Nume de sarcină invalid.")
    exact_name(name, "sarcină"), exact_name(path, "dosar de sarcini")
    if action not in ("run", "stop", "enable", "disable"):
        raise WinOpsError("Acțiune necunoscută.")
    if action == "disable" and _protected_task(name):
        raise WinOpsError("Sarcinile Server Manager nu pot fi dezactivate de aici (panoul nu ar mai porni sau nu s-ar mai putea actualiza).")
    cmd = {"run": "Start-ScheduledTask", "stop": "Stop-ScheduledTask", "enable": "Enable-ScheduledTask", "disable": "Disable-ScheduledTask"}[action]
    ps(f"{cmd} -TaskPath $env:SM_PATH -TaskName $env:SM_NAME | Out-Null", {"PATH": path, "NAME": name})
    _invalidate("tasks")


# ================================================================= CONTURI WINDOWS
_USERS_PS = r"""
function D($d) { if ($d) { ([datetime]$d).ToString('s') } else { $null } }
function Members($sid) {
  $g = Get-LocalGroup -SID $sid -ErrorAction SilentlyContinue
  if (-not $g) { return @() }
  try { @(Get-LocalGroupMember -SID $sid -ErrorAction Stop | ForEach-Object { ($_.Name -split '\\')[-1] }) }
  catch { @((net localgroup $g.Name) | Select-Object -Skip 6 | Where-Object { $_ -and $_ -notmatch 'command completed' }) }
}
$adm = Members 'S-1-5-32-544'; $rdp = Members 'S-1-5-32-555'
[pscustomobject]@{
  users = @(Get-LocalUser | ForEach-Object { [pscustomobject]@{ name = $_.Name; full = $_.FullName; desc = $_.Description; enabled = [bool]$_.Enabled;
    sid = [string]$_.SID; last = (D $_.LastLogon); pwdSet = (D $_.PasswordLastSet); pwdExpires = (D $_.PasswordExpires);
    pwdRequired = [bool]$_.PasswordRequired; locked = $false; admin = ($adm -contains $_.Name); rdp = ($rdp -contains $_.Name) } })
  rdpGroup = @($rdp)
} | ConvertTo-Json -Depth 4 -Compress
"""
BUILTIN_RIDS = {"500": "administratorul încorporat", "501": "contul Guest", "503": "contul DefaultAccount", "504": "contul WDAGUtilityAccount"}
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,19}$")


def users() -> dict:
    def run():
        d = ps(_USERS_PS, timeout=90) or {}
        lst = _as_list(d.get("users"))
        for u in lst:
            rid = (u.get("sid") or "").rsplit("-", 1)[-1]
            u["builtin"] = BUILTIN_RIDS.get(rid)
        return {"users": lst}
    return _cached("users", 20, run)


def _find(name: str) -> dict:
    for u in users()["users"]:
        if u["name"].lower() == (name or "").lower():
            return u
    raise WinOpsError("Contul nu există.")


def _enabled_admins(excluding: str = "") -> list:
    return [u for u in users()["users"] if u["admin"] and u["enabled"] and u["name"].lower() != excluding.lower()]


def user_action(d: dict, by: str) -> str:
    a = d.get("action")
    name = str(d.get("name", "")).strip()
    if a == "create":
        if not _NAME_RE.match(name):
            raise WinOpsError("Nume invalid (litere, cifre, . _ - și spațiu; cel mult 20 de caractere).")
        pw = str(d.get("password", ""))
        if len(pw) < 12:
            raise WinOpsError("Parola trebuie să aibă cel puțin 12 caractere.")
        ps("$p = ConvertTo-SecureString $env:SM_PW -AsPlainText -Force; "
           "New-LocalUser -Name $env:SM_NAME -Password $p -FullName $env:SM_FULL -Description $env:SM_DESC | Out-Null; "
           "Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $env:SM_NAME -ErrorAction SilentlyContinue; "
           "if ($env:SM_ADMIN -eq '1') { Add-LocalGroupMember -SID 'S-1-5-32-544' -Member $env:SM_NAME }; "
           "if ($env:SM_RDP -eq '1') { Add-LocalGroupMember -SID 'S-1-5-32-555' -Member $env:SM_NAME }",
           {"NAME": name, "PW": pw, "FULL": str(d.get("full", ""))[:60], "DESC": str(d.get("desc", ""))[:48],
            "ADMIN": "1" if d.get("admin") else "0", "RDP": "1" if d.get("rdp") else "0"})
        _invalidate("users")
        return f"cont creat: {name}" + (" (administrator)" if d.get("admin") else "")
    u = _find(name)
    if a == "password":
        pw = str(d.get("password", ""))
        if len(pw) < 12:
            raise WinOpsError("Parola trebuie să aibă cel puțin 12 caractere.")
        ps("$p = ConvertTo-SecureString $env:SM_PW -AsPlainText -Force; Set-LocalUser -Name $env:SM_NAME -Password $p", {"NAME": u["name"], "PW": pw})
        msg = f"parolă schimbată: {u['name']}"
    elif a in ("enable", "disable"):
        if a == "disable" and u["admin"] and not _enabled_admins(u["name"]):
            raise WinOpsError("E ultimul administrator activ: dezactivarea lui te-ar lăsa fără acces de administrator la server.")
        ps(("Enable" if a == "enable" else "Disable") + "-LocalUser -Name $env:SM_NAME", {"NAME": u["name"]})
        msg = f"cont {'activat' if a == 'enable' else 'dezactivat'}: {u['name']}"
    elif a in ("admin_on", "admin_off", "rdp_on", "rdp_off"):
        sid = "S-1-5-32-544" if a.startswith("admin") else "S-1-5-32-555"
        if a == "admin_off" and not _enabled_admins(u["name"]):
            raise WinOpsError("E ultimul administrator activ: nu poate fi scos din grupul Administratori.")
        verb = "Add" if a.endswith("_on") else "Remove"
        ps(f"{verb}-LocalGroupMember -SID '{sid}' -Member $env:SM_NAME", {"NAME": u["name"]})
        msg = f"{u['name']}: " + {"admin_on": "adăugat la Administratori", "admin_off": "scos din Administratori",
                                   "rdp_on": "poate folosi Remote Desktop", "rdp_off": "nu mai poate folosi Remote Desktop"}[a]
    elif a == "delete":
        if u.get("builtin"):
            raise WinOpsError(f"Nu șterg {u['builtin']}; îl poți dezactiva.")
        if u["admin"] and not _enabled_admins(u["name"]):
            raise WinOpsError("E ultimul administrator activ.")
        ps("Remove-LocalUser -Name $env:SM_NAME", {"NAME": u["name"]})
        msg = f"cont șters: {u['name']}"
    else:
        raise WinOpsError("Acțiune necunoscută.")
    _invalidate("users")
    return msg


# ================================================================= COPII DE UMBRĂ (VSS)
_VSS_PS = r"""
$vols = @(Get-CimInstance Win32_Volume | Where-Object { $_.DriveLetter -and $_.DriveType -eq 3 } | ForEach-Object {
  [pscustomobject]@{ id = $_.DeviceID; letter = $_.DriveLetter; label = $_.Label; size = [int64]$_.Capacity; free = [int64]$_.FreeSpace } })
$snaps = @(Get-CimInstance Win32_ShadowCopy -ErrorAction SilentlyContinue | ForEach-Object {
  [pscustomobject]@{ id = $_.ID; vol = $_.VolumeName; created = $_.InstallDate.ToString('s'); device = $_.DeviceObject; client = [bool]$_.ClientAccessible } })
$store = @(Get-CimInstance Win32_ShadowStorage -ErrorAction SilentlyContinue | ForEach-Object {
  [pscustomobject]@{ vol = $_.Volume.DeviceID; on = $_.DiffVolume.DeviceID; used = [int64]$_.UsedSpace; alloc = [int64]$_.AllocatedSpace; max = [int64]$_.MaxSpace } })
$t = Get-ScheduledTask -TaskName 'ServerManager-VSS' -ErrorAction SilentlyContinue
[pscustomobject]@{ volumes = $vols; snaps = $snaps; storage = $store; task = [bool]$t } | ConvertTo-Json -Depth 4 -Compress
"""
_SNAP_RE = re.compile(r"^\{[0-9A-Fa-f-]{36}\}$")
_LETTER_RE = re.compile(r"^[C-Zc-z]:$")


def vss() -> dict:
    def run():
        d = ps(_VSS_PS, timeout=120) or {}
        vols = _as_list(d.get("volumes"))
        by_id = {v["id"]: v for v in vols}
        snaps = _as_list(d.get("snaps"))
        for s in snaps:
            s["letter"] = by_id.get(s.get("vol"), {}).get("letter", "")
        store = _as_list(d.get("storage"))
        for st in store:
            st["letter"] = by_id.get(st.get("vol"), {}).get("letter", "")
            st["on_letter"] = by_id.get(st.get("on"), {}).get("letter", "")
        snaps.sort(key=lambda s: s.get("created") or "", reverse=True)
        return {"volumes": vols, "snaps": snaps, "storage": store, "schedule": CONFIG.get("vss", {"volumes": [], "times": []}),
                "task": bool(d.get("task"))}
    return _cached("vss", 15, run)


def vss_create(letter: str):
    if not _LETTER_RE.match(letter or ""):
        raise WinOpsError("Volum invalid.")
    ps("$r = Invoke-CimMethod -ClassName Win32_ShadowCopy -MethodName Create -Arguments @{ Volume = ($env:SM_VOL + '\\'); Context = 'ClientAccessible' }; "
       "if ($r.ReturnValue -ne 0) { throw \"Windows a refuzat copia de umbră (cod $($r.ReturnValue)). Verifică spațiul alocat copiilor pe acest volum.\" }",
       {"VOL": letter.upper()}, timeout=300)
    _invalidate("vss")


def vss_delete(snap_id: str):
    if not _SNAP_RE.match(snap_id or ""):
        raise WinOpsError("Copie invalidă.")
    ps("Get-CimInstance Win32_ShadowCopy | Where-Object { $_.ID -eq $env:SM_ID } | Remove-CimInstance", {"ID": snap_id}, timeout=120)
    _invalidate("vss")


def vss_storage(letter: str, max_gb: int):
    if not _LETTER_RE.match(letter or ""):
        raise WinOpsError("Volum invalid.")
    if not 1 <= int(max_gb) <= 100000:
        raise WinOpsError("Mărime invalidă.")
    ps("$v = $env:SM_VOL; $m = $env:SM_MAX + 'GB'; "
       "$o = vssadmin resize shadowstorage /for=$v /on=$v /maxsize=$m 2>&1; "
       "if ($LASTEXITCODE -ne 0) { $o = vssadmin add shadowstorage /for=$v /on=$v /maxsize=$m 2>&1; "
       "if ($LASTEXITCODE -ne 0) { throw ($o -join ' ') } }", {"VOL": letter.upper(), "MAX": int(max_gb)}, timeout=120)
    _invalidate("vss")


def vss_schedule(volumes: list, times: list, by: str):
    vols = sorted({v.upper() for v in volumes if _LETTER_RE.match(v or "")})
    tms = sorted({t for t in times if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t or "")})
    if len(tms) > 6:
        raise WinOpsError("Cel mult 6 ore pe zi.")
    script = BASE_DIR / "tools" / "vss_snapshot.ps1"
    if vols and tms:
        ps("$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -File \"' + $env:SM_SCRIPT + '\" -Volumes ' + $env:SM_VOLS); "
           "$t = @($env:SM_TIMES -split ',' | ForEach-Object { New-ScheduledTaskTrigger -Daily -At $_ }); "
           "$p = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest; "
           "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1); "
           "Register-ScheduledTask -TaskName 'ServerManager-VSS' -Action $a -Trigger $t -Principal $p -Settings $s -Force "
           "-Description 'Copii de umbră programate din Server Manager' | Out-Null",
           {"SCRIPT": str(script), "VOLS": ",".join(vols), "TIMES": ",".join(tms)}, timeout=120)
    else:
        ps("Unregister-ScheduledTask -TaskName 'ServerManager-VSS' -Confirm:$false -ErrorAction SilentlyContinue", timeout=60)
    CONFIG["vss"] = {"volumes": vols, "times": tms}
    save_config(CONFIG)
    _invalidate("vss")
    _invalidate("tasks")


# ---------- răsfoire și restaurare din copii (citire directă prin calea \\?\GLOBALROOT\Device\HarddiskVolumeShadowCopyN)
def _snap(snap_id: str) -> dict:
    if not _SNAP_RE.match(snap_id or ""):
        raise WinOpsError("Copie invalidă.")
    s = next((x for x in vss()["snaps"] if x["id"] == snap_id), None)
    if not s or not s.get("device"):
        raise WinOpsError("Copia nu mai există.")
    return s


def _inside(snap: dict, rel: str) -> Path:
    rel = (rel or "").replace("/", "\\").strip("\\")
    parts = [p for p in rel.split("\\") if p]
    if any(p in ("..", ".") or ":" in p for p in parts):
        raise WinOpsError("Cale invalidă.")
    sep = "\\" if IS_WINDOWS else "/"
    return snap["device"] + sep + sep.join(parts), parts


def _names(folder) -> set:
    with os.scandir(folder) as it:
        return {e.name.lower() for e in it}


def _original(s: dict, parts: list) -> Path:
    """Locul de pe disc al unui element din copie. Fiecare nume trebuie să fie exact cel din copie: un nume scurt
    (SERVER~1) sau cu punct la final ar deschide același dosar, dar ar ocoli verificările după nume."""
    cur = Path(s["device"] + ("\\" if IS_WINDOWS else "/"))
    for x in parts:
        try:
            if x.lower() not in _names(cur):
                raise WinOpsError("Elementul nu există în copie.")
        except OSError as e:
            raise WinOpsError(f"Nu pot citi dosarul din copie: {e}") from None
        cur = cur / x
        if cur.is_symlink() or getattr(os.lstat(cur), "st_file_attributes", 0) & 0x400:
            raise WinOpsError("Legăturile spre alte dosare nu se deschid din copii.")
    return Path(s["letter"] + os.sep, *parts)


def _vss_guard(s: dict, parts: list, restore: bool = False) -> Path:
    """Aceleași reguli ca în Fișiere: ce nu se citește sau nu se scrie acolo nu se scoate nici din copia de umbră."""
    from . import files
    orig = _original(s, parts)
    real = files._real(orig)
    try:
        for p in (orig, real):
            files.guard_read(p)
        if restore:
            files.safe_path(str(orig))
            for p in (orig, real):
                files.guard_write(p)
            if files.holds_secrets(orig) or files.holds_secrets(real):
                raise files.FileError("Dosarul cuprinde parole sau date protejate ale unei aplicații. Restaurează doar subdosarul de care ai nevoie; "
                                      "datele aplicațiilor se restaurează din Backup → Panou și aplicații.")
    except files.FileError as e:
        raise WinOpsError(str(e)) from None
    return orig


def _no_links(folder, names):
    out = []
    for n in names:
        try:
            st = os.lstat(os.path.join(folder, n))
            if os.path.islink(os.path.join(folder, n)) or getattr(st, "st_file_attributes", 0) & 0x400:
                out.append(n)
        except OSError:
            pass
    return out


def vss_browse(snap_id: str, rel: str) -> dict:
    s = _snap(snap_id)
    p, parts = _inside(s, rel)
    if parts and s.get("letter"):
        _vss_guard(s, parts)
    base = p
    items = []
    try:
        with os.scandir(base) as it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                    items.append({"name": e.name, "dir": e.is_dir(follow_symlinks=False), "size": st.st_size if not e.is_dir() else None,
                                  "mtime": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")})
                except OSError:
                    continue
    except OSError as e:
        raise WinOpsError(f"Nu pot citi dosarul din copie: {e}")
    items.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return {"letter": s["letter"], "created": s["created"], "path": "\\".join(parts), "items": items[:5000]}


def vss_restore(snap_id: str, rel: str, by: str) -> str:
    """Copiază un fișier sau dosar din copie lângă original, cu sufixul „(restaurat …)” — nu suprascrie nimic."""
    s = _snap(snap_id)
    src, parts = _inside(s, rel)
    if not parts:
        raise WinOpsError("Alege un fișier sau un dosar, nu tot volumul.")
    if not s.get("letter"):
        raise WinOpsError("Volumul copiei nu are literă.")
    orig = _vss_guard(s, parts, restore=True)
    stamp = (s.get("created") or "")[:16].replace("T", " ").replace(":", "-")
    target = orig.with_name(f"{orig.stem} (restaurat {stamp}){orig.suffix}") if not os.path.isdir(src) else orig.with_name(f"{orig.name} (restaurat {stamp})")
    n = 2
    while target.exists():
        target = target.with_name(f"{target.stem.rsplit(' #', 1)[0]} #{n}{target.suffix}")
        n += 1
    target.parent.mkdir(parents=True, exist_ok=True)
    if os.path.isdir(src):
        shutil.copytree(src, target, ignore=_no_links)      # o legătură din copie ar aduce fișiere din alt loc
    else:
        shutil.copy2(src, target)
    return str(target)


class vss_temp:
    """Copie de umbră temporară a unui volum, pentru citiri consistente (backup); se șterge la ieșire.
    with vss_temp("D") as device: ... citește device + "\\cale" ..."""

    def __init__(self, letter: str):
        if not _LETTER_RE.match(letter or ""):
            raise WinOpsError("Volum invalid.")
        self.letter, self.id = letter.upper(), ""

    def __enter__(self) -> str:
        d = ps("$r = Invoke-CimMethod -ClassName Win32_ShadowCopy -MethodName Create -Arguments @{ Volume = ($env:SM_VOL + '\\'); Context = 'ClientAccessible' }; "
               "if ($r.ReturnValue -ne 0) { throw \"cod $($r.ReturnValue)\" }; "
               "$s = Get-CimInstance Win32_ShadowCopy | Where-Object { $_.ID -eq $r.ShadowID }; "
               "@{ id = $r.ShadowID; device = $s.DeviceObject } | ConvertTo-Json -Compress",
               {"VOL": self.letter}, timeout=600) or {}
        self.id = d.get("id") or ""
        if not d.get("device"):
            self.__exit__(None, None, None)
            raise WinOpsError("Copia de umbră nu are dispozitiv.")
        return d["device"]

    def __exit__(self, *a):
        if self.id and _SNAP_RE.match(self.id):
            try:
                ps("Get-CimInstance Win32_ShadowCopy | Where-Object { $_.ID -eq $env:SM_ID } | Remove-CimInstance", {"ID": self.id}, timeout=300)
            except WinOpsError:
                pass
        _invalidate("vss")
        return False
