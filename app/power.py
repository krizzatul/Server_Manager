"""Repornirea și oprirea serverului din panou: imediat, peste câteva minute sau la o oră anume; anulare; starea
„repornire necesară” a Windows-ului. Folosește shutdown.exe (comanda standard Windows)."""
import json
import re
import subprocess
from datetime import datetime, timedelta

from . import alerts
from .config import DATA_DIR, IS_WINDOWS, sysexe
from .winops import WinOpsError, ps

STATE = DATA_DIR / "power.json"

_PENDING_PS = r"""
function Safe($blk) { try { & $blk } catch { $null } }
$why = @()
if (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired') { $why += 'actualizări Windows' }
if (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') { $why += 'componente Windows' }
$pfr = Safe { (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager' -Name PendingFileRenameOperations -ErrorAction Stop).PendingFileRenameOperations }
if ($pfr) { $why += 'fișiere care se înlocuiesc la repornire' }
$boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
[pscustomobject]@{ why = $why; boot = $boot.ToString('s') } | ConvertTo-Json -Compress
"""


def _shutdown(args: list) -> tuple:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run([sysexe("shutdown.exe"), *args], capture_output=True, timeout=30, creationflags=flags)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace").strip()


def _read() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(d: dict):
    STATE.write_text(json.dumps(d), encoding="utf-8")


def status() -> dict:
    st = _read()
    pend = st.get("pending")
    if pend and datetime.fromisoformat(pend["at"]) < datetime.now() - timedelta(minutes=2):
        pend = None      # a trecut ora: serverul a repornit între timp (sau programarea a fost anulată din Windows)
    # programarea făcută din Windows Update (aceeași comandă shutdown) apare și ea aici
    if not pend:
        try:
            from . import winupdate
            wu = winupdate._store().get("reboot_at")
            if wu and datetime.fromisoformat(wu) > datetime.now() - timedelta(minutes=2):
                pend = {"action": "restart", "at": wu, "by": "Windows Update", "reason": "Repornire după actualizările Windows"}
        except Exception:
            pass
    out = {"pending": pend, "needs_restart": [], "boot": None, "windows": IS_WINDOWS}
    if IS_WINDOWS:
        try:
            d = ps(_PENDING_PS, timeout=30) or {}
            out["needs_restart"] = d.get("why") or []
            if isinstance(out["needs_restart"], str):
                out["needs_restart"] = [out["needs_restart"]]
            out["boot"] = d.get("boot")
        except WinOpsError:
            pass
    return out


def schedule(action: str, when: str, minutes: int, at: str, reason: str, user: str) -> dict:
    if not IS_WINDOWS:
        raise WinOpsError("Funcționează doar pe Windows.")
    if action not in ("restart", "shutdown"):
        raise WinOpsError("Acțiune necunoscută.")
    now = datetime.now().replace(microsecond=0)
    target = None
    if when == "now":
        secs = 15            # câteva secunde ca răspunsul și alerta să apuce să plece
    elif when == "in":
        secs = max(1, min(int(minutes or 0), 60 * 24 * 7)) * 60
    elif when == "at":
        if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", at or ""):
            raise WinOpsError("Ora trebuie în format HH:MM.")
        h, m = map(int, at.split(":"))
        t = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if t <= now:
            t += timedelta(days=1)
        secs = int((t - now).total_seconds())
        target = t
    else:
        raise WinOpsError("Alege când.")
    reason = re.sub(r"[\x00-\x1f\"]", " ", (reason or "").strip())[:200] or \
        ("Repornire" if action == "restart" else "Oprire") + f" din Server Manager ({user})"
    _shutdown(["/a"])        # anulează o programare anterioară, dacă era
    code, out = _shutdown(["/r" if action == "restart" else "/s", "/t", str(secs), "/d", "p:0:0", "/c", reason])
    if code != 0:
        raise WinOpsError(f"Windows a refuzat comanda: {out}")
    at_dt = target or (now + timedelta(seconds=secs))
    pend = {"action": action, "at": at_dt.isoformat(timespec="seconds"), "by": user, "reason": reason}
    _write({"pending": pend})
    verb = "repornește" if action == "restart" else "se oprește"
    alerts.notify("power", f"Serverul {verb} " + ("acum" if when == "now" else f"la {at_dt:%H:%M}"),
                  f"Comandat din panou de {user}. Motiv: {reason}", "warn" if action == "shutdown" else "info")
    return pend


def cancel(user: str):
    if not IS_WINDOWS:
        raise WinOpsError("Funcționează doar pe Windows.")
    code, out = _shutdown(["/a"])
    pend = status().get("pending")
    _write({})
    try:
        from . import winupdate
        st = winupdate._store()
        if st.get("reboot_at"):
            st["reboot_at"] = None
            winupdate._save_store(st)
    except Exception:
        pass
    if code != 0 and "1116" not in out:      # 1116 = nu era nimic programat
        raise WinOpsError(f"Nu am putut anula: {out}")
    if pend:
        alerts.notify("power", "Repornirea/oprirea programată a fost anulată", f"Anulată din panou de {user}.", "info")
