"""Rute: Monitorizare, procese și servicii Windows."""
import psutil
from fastapi import APIRouter, Depends, Request

from .. import accessguard, gpu, winops
from ..auth import audit, require_user
from ..monitor import kill_process, monitor
from ..web import _body, _err

router = APIRouter()


# ============================ MONITORIZARE ============================
@router.get("/api/overview")
def api_overview(s=Depends(require_user)):
    return {**monitor.snapshot(), "gpu": gpu.summary()}


@router.get("/api/history")
def api_history(s=Depends(require_user)):
    return monitor.get_history()


@router.get("/api/system-errors")
def api_system_errors(s=Depends(require_user)):
    try:
        return winops.system_errors()
    except winops.WinOpsError as e:
        _err(e)


# ============================ PROCESE ============================
@router.get("/api/processes")
def api_processes(s=Depends(require_user)):
    return monitor.get_processes()


@router.post("/api/processes/{pid}/kill")
def api_kill(pid: int, s=Depends(require_user)):
    if pid in (0, 4) or pid == psutil.Process().pid:
        _err(Exception("Acest proces nu poate fi oprit din panou."))
    try:
        accessguard.check_process(pid)
        name = kill_process(pid)
        audit(s["user"], "proces oprit", f"{name} (PID {pid})", s["ip_now"])
        return {"ok": True}
    except winops.WinOpsError as e:
        _err(e)
    except psutil.Error as e:
        audit(s["user"], "proces oprit", f"PID {pid}: {e}", s["ip_now"], ok=False)
        _err(Exception(f"Nu am putut opri procesul: {e}"))


# ============================ SERVICII ============================
@router.get("/api/services")
def api_services(force: bool = False, s=Depends(require_user)):
    try:
        return winops.list_services(force)
    except winops.WinOpsError as e:
        _err(e)


@router.post("/api/services/action")
async def api_service_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    name, action = str(d.get("name", "")), str(d.get("action", ""))
    try:
        accessguard.check_service(name, str(d.get("mode", "")) if action == "startup" else action)
        if action == "startup":
            winops.service_startup(name, str(d.get("mode", "")))
            detail = f"{name} → pornire {d.get('mode')}"
        else:
            winops.service_action(name, action)
            detail = f"{name} → {action}"
        audit(s["user"], "serviciu", detail, s["ip_now"])
        return {"ok": True}
    except winops.WinOpsError as e:
        audit(s["user"], "serviciu", f"{name} → {action}: {e}", s["ip_now"], ok=False)
        _err(e)
