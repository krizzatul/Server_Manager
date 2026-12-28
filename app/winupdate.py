"""Windows Update din panou, prin interfața COM a Windows Update Agent (Microsoft.Update.Session).

Operațiile lungi (căutare, descărcare, instalare) rulează în fundal; interfața citește starea din status().
"""
import re
import subprocess
import threading
import time
from datetime import datetime, timedelta

from .config import CONFIG, DATA_DIR, IS_WINDOWS, read_json, save_config, sysexe, write_json
from .winops import WinOpsError, _as_list, ps

STATE_FILE = DATA_DIR / "winupdate.json"     # rezultatul ultimei căutări + repornirea programată
CRITERIA = "IsInstalled=0 and IsHidden=0 and Type='Software'"
RESULT = {0: "neînceput", 1: "în curs", 2: "reușit", 3: "reușit cu erori", 4: "eșuat", 5: "anulat"}
SEVERITY = {"Critical": "Critică", "Important": "Importantă", "Moderate": "Moderată", "Low": "Scăzută", "": ""}


class WUError(Exception):
    pass


_SEARCH = r"""
$s = New-Object -ComObject Microsoft.Update.Session
$s.ClientApplicationID = 'ServerManager'
$r = $s.CreateUpdateSearcher().Search($env:SM_CRIT)
@($r.Updates | ForEach-Object { [pscustomobject]@{
  id = $_.Identity.UpdateID; title = $_.Title; kb = ($_.KBArticleIDs -join ','); size = [int64]$_.MaxDownloadSize
  severity = [string]$_.MsrcSeverity; reboot = ($_.InstallationBehavior.RebootBehavior -ne 0); downloaded = [bool]$_.IsDownloaded
  categories = (($_.Categories | ForEach-Object { $_.Name }) -join ', '); date = $_.LastDeploymentChangeTime.ToString('s')
  description = [string]$_.Description; mandatory = [bool]$_.IsMandatory } }) | ConvertTo-Json -Depth 3 -Compress
"""

_SELECT = r"""
$ids = $env:SM_IDS -split ','
$s = New-Object -ComObject Microsoft.Update.Session
$s.ClientApplicationID = 'ServerManager'
$r = $s.CreateUpdateSearcher().Search($env:SM_CRIT)
$coll = New-Object -ComObject Microsoft.Update.UpdateColl
foreach ($u in $r.Updates) { if ($env:SM_IDS -eq '*' -or $ids -contains $u.Identity.UpdateID) { if (-not $u.EulaAccepted) { $u.AcceptEula() }; [void]$coll.Add($u) } }
if ($coll.Count -eq 0) { throw 'Actualizările alese nu mai sunt disponibile (poate au fost deja instalate).' }
"""

_DOWNLOAD = _SELECT + r"""
$d = $s.CreateUpdateDownloader(); $d.Updates = $coll; $res = $d.Download()
[pscustomobject]@{ result = [int]$res.ResultCode; count = $coll.Count } | ConvertTo-Json -Compress
"""

_INSTALL = _SELECT + r"""
$i = $s.CreateUpdateInstaller(); $i.Updates = $coll; $i.ForceQuiet = $true; $res = $i.Install()
$items = for ($k = 0; $k -lt $coll.Count; $k++) { [pscustomobject]@{ title = $coll.Item($k).Title; result = [int]$res.GetUpdateResult($k).ResultCode; hresult = $res.GetUpdateResult($k).HResult } }
[pscustomobject]@{ result = [int]$res.ResultCode; reboot = [bool]$res.RebootRequired; items = @($items) } | ConvertTo-Json -Depth 4 -Compress
"""

_HIDE = r"""
$s = New-Object -ComObject Microsoft.Update.Session
$r = $s.CreateUpdateSearcher().Search($env:SM_CRIT)
$n = 0
foreach ($u in $r.Updates) { if ($u.Identity.UpdateID -eq $env:SM_ID) { $u.IsHidden = $true; $n++ } }
$n
"""

_HISTORY = r"""
$se = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher()
$n = $se.GetTotalHistoryCount()
if ($n -gt 0) {
  @($se.QueryHistory(0, [Math]::Min($n, 150)) | Where-Object { $_.Title } | ForEach-Object { [pscustomobject]@{
    date = $_.Date.ToLocalTime().ToString('s'); title = $_.Title; operation = [int]$_.Operation; result = [int]$_.ResultCode
    hresult = ('0x{0:X8}' -f $_.HResult) } }) | ConvertTo-Json -Compress
}
"""

_INFO = r"""
$au = New-Object -ComObject Microsoft.Update.AutoUpdate
$svc = Get-Service wuauserv -ErrorAction SilentlyContinue
[pscustomobject]@{
  lastSearch = if ($au.Results.LastSearchSuccessDate) { ([datetime]$au.Results.LastSearchSuccessDate).ToLocalTime().ToString('s') } else { '' }
  lastInstall = if ($au.Results.LastInstallationSuccessDate) { ([datetime]$au.Results.LastInstallationSuccessDate).ToLocalTime().ToString('s') } else { '' }
  rebootPending = (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') -or
                  (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired')
  service = if ($svc) { [string]$svc.Status } else { '' }
  serviceStart = if ($svc) { [string]$svc.StartType } else { '' }
} | ConvertTo-Json -Compress
"""

_state = {"busy": False, "phase": "", "step": "", "error": None, "last_install": None}
_lock = threading.Lock()


def _need_windows():
    if not IS_WINDOWS:
        raise WUError("Windows Update e disponibil doar pe Windows.")


def cfg() -> dict:
    c = {"auto_check": True, "check_time": "05:10", "auto_install": False, "install_day": 6, "install_time": "03:00",
         "auto_reboot": False}
    c.update(CONFIG.get("winupdate", {}))
    return c


def save_cfg(d: dict) -> dict:
    c = cfg()
    for k in ("check_time", "install_time"):
        if k in d:
            if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(d[k])):
                raise WUError("Ora trebuie în format HH:MM.")
            c[k] = str(d[k])
    for k in ("auto_check", "auto_install", "auto_reboot"):
        if k in d:
            c[k] = bool(d[k])
    if "install_day" in d:
        day = int(d["install_day"])
        if not -1 <= day <= 6:
            raise WUError("Zi invalidă.")
        c["install_day"] = day      # -1 = în fiecare zi
    CONFIG["winupdate"] = c
    save_config(CONFIG)
    return c


def _store() -> dict:
    return read_json(STATE_FILE, {"updates": [], "checked": None, "reboot_at": None, "last_install": None})


def _save_store(st: dict):
    write_json(STATE_FILE, st)


def status() -> dict:
    st = _store()
    info = None
    if IS_WINDOWS:
        try:
            info = ps(_INFO, timeout=30)
        except WinOpsError:
            info = None
    reboot_at = st.get("reboot_at")
    if reboot_at and datetime.fromisoformat(reboot_at) < datetime.now() - timedelta(minutes=10):
        reboot_at = None   # a trecut (serverul a repornit între timp)
    return {"windows": IS_WINDOWS, "updates": st["updates"], "checked": st["checked"], "info": info,
            "reboot_at": reboot_at, "last_install": st.get("last_install"), "state": dict(_state), "config": cfg()}


def count_available() -> int:
    return len(_store()["updates"])


# ============================================================ operații în fundal
def _run_bg(phase: str, fn):
    with _lock:
        if _state["busy"]:
            raise WUError("O operație Windows Update rulează deja.")
        _state.update(busy=True, phase=phase, step="", error=None)

    def run():
        try:
            fn()
        except (WinOpsError, WUError) as e:
            _state["error"] = str(e)
        except Exception as e:
            _state["error"] = f"Eroare neașteptată: {e}"
        finally:
            _state.update(busy=False, phase="", step="")
    threading.Thread(target=run, daemon=True).start()


def check():
    _need_windows()

    def do():
        _state["step"] = "Caut actualizări (poate dura câteva minute)…"
        items = _as_list(ps(_SEARCH, {"CRIT": CRITERIA}, timeout=1800))
        for u in items:
            u["severity_ro"] = SEVERITY.get(u.get("severity") or "", u.get("severity") or "")
        st = _store()
        st.update(updates=items, checked=datetime.now().isoformat(timespec="seconds"))
        _save_store(st)
    _run_bg("check", do)


def install(ids: list[str] | str, user: str = "", reboot_after: bool = False):
    _need_windows()
    if ids != "*":
        ids = [i for i in ids if re.match(r"^[0-9a-fA-F-]{36}$", i)]
        if not ids:
            raise WUError("Nicio actualizare selectată.")
    id_arg = "*" if ids == "*" else ",".join(ids)

    def do():
        _state["step"] = "Descarc actualizările…"
        d = ps(_DOWNLOAD, {"CRIT": CRITERIA, "IDS": id_arg}, timeout=7200) or {}
        if d.get("result") not in (2, 3):
            raise WUError(f"Descărcarea a eșuat ({RESULT.get(d.get('result'), d.get('result'))}).")
        _state["step"] = f"Instalez {d.get('count')} actualizări (nu opri serverul)…"
        r = ps(_INSTALL, {"CRIT": CRITERIA, "IDS": id_arg}, timeout=10800) or {}
        items = [dict(i, result_ro=RESULT.get(i.get("result"), str(i.get("result")))) for i in _as_list(r.get("items"))]
        summary = {"time": datetime.now().isoformat(timespec="seconds"), "result": RESULT.get(r.get("result"), "?"),
                   "reboot": bool(r.get("reboot")), "items": items, "user": user}
        st = _store()
        st["last_install"] = summary
        installed = {i["title"] for i in items if i.get("result") in (2, 3)}
        st["updates"] = [u for u in st["updates"] if u["title"] not in installed]
        _save_store(st)
        _state["last_install"] = summary
        try:
            from .auth import audit
            audit(user or "automat", "Windows Update: instalare", f"{summary['result']}; {len(installed)} instalate"
                  + ("; necesită repornire" if summary["reboot"] else ""), "")
        except Exception:
            pass
        if reboot_after and summary["reboot"]:
            schedule_reboot(5, user or "automat", "Repornire după actualizările Windows")
    _run_bg("install", do)


def hide(update_id: str):
    _need_windows()
    if not re.match(r"^[0-9a-fA-F-]{36}$", update_id):
        raise WUError("Identificator invalid.")
    try:
        ps(_HIDE, {"CRIT": CRITERIA, "ID": update_id}, timeout=1800)
    except WinOpsError as e:
        raise WUError(str(e))
    st = _store()
    st["updates"] = [u for u in st["updates"] if u["id"] != update_id]
    _save_store(st)


def history() -> list[dict]:
    _need_windows()
    try:
        items = _as_list(ps(_HISTORY, timeout=120))
    except WinOpsError as e:
        raise WUError(str(e))
    op = {1: "Instalare", 2: "Dezinstalare", 3: "Altă operație"}
    for i in items:
        i["operation_ro"] = op.get(i.get("operation"), "?")
        i["result_ro"] = RESULT.get(i.get("result"), str(i.get("result")))
    return items


# ============================================================ repornire
def _shutdown(args: list[str]):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run([sysexe("shutdown.exe"), *args], capture_output=True, timeout=30, creationflags=flags)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace").strip()


def schedule_reboot(minutes: int, user: str, reason: str = "Repornire programată din Server Manager"):
    _need_windows()
    minutes = max(1, min(int(minutes), 60 * 24 * 7))
    _shutdown(["/a"])   # anulează o eventuală repornire programată anterior (ignorăm eroarea dacă nu era)
    code, out = _shutdown(["/r", "/t", str(minutes * 60), "/d", "p:2:17", "/c", reason[:500]])
    if code != 0:
        raise WUError(f"Nu am putut programa repornirea: {out}")
    st = _store()
    st["reboot_at"] = (datetime.now() + timedelta(minutes=minutes)).isoformat(timespec="minutes")
    _save_store(st)
    try:
        from .auth import audit
        audit(user, "repornire server programată", st["reboot_at"], "")
    except Exception:
        pass
    return st["reboot_at"]


def reboot_at(hhmm: str, user: str):
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", hhmm or ""):
        raise WUError("Ora trebuie în format HH:MM.")
    now = datetime.now()
    h, m = map(int, hhmm.split(":"))
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if t <= now:
        t += timedelta(days=1)
    return schedule_reboot(max(1, round((t - now).total_seconds() / 60)), user)


def cancel_reboot():
    _need_windows()
    code, out = _shutdown(["/a"])
    st = _store()
    st["reboot_at"] = None
    _save_store(st)
    if code != 0 and "1116" not in out:   # 1116 = nu era nicio repornire programată
        raise WUError(f"Nu am putut anula: {out}")


# ============================================================ automatizare
def start_scheduler():
    if not IS_WINDOWS:
        return

    def loop():
        fired = {}
        while True:
            try:
                c = cfg()
                now = datetime.now()
                hm, today = now.strftime("%H:%M"), now.strftime("%Y-%m-%d")
                if c["auto_check"] and hm == c["check_time"] and fired.get("check") != today and not _state["busy"]:
                    fired["check"] = today
                    check()
                if (c["auto_install"] and hm == c["install_time"] and fired.get("install") != today and not _state["busy"]
                        and (c["install_day"] == -1 or now.weekday() == c["install_day"])):
                    fired["install"] = today

                    def search_then_install():
                        items = _as_list(ps(_SEARCH, {"CRIT": CRITERIA}, timeout=1800))
                        st = _store()
                        st.update(updates=items, checked=datetime.now().isoformat(timespec="seconds"))
                        _save_store(st)
                    try:
                        search_then_install()
                        if _store()["updates"]:
                            install("*", "automat", reboot_after=c["auto_reboot"])
                    except Exception as e:
                        _state["error"] = f"Instalarea automată a eșuat: {e}"
            except Exception:
                pass
            time.sleep(20)
    threading.Thread(target=loop, daemon=True, name="winupdate").start()
