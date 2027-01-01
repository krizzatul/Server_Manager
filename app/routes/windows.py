"""Rute: Sarcini programate, conturi Windows, copii de umbră, partajări și discuri."""
from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from .. import accessguard, disks, shares, winadmin
from ..auth import audit, require_user
from ..web import _body, _err, _need_code, _wa

router = APIRouter()


# ============================ SARCINI PROGRAMATE / CONTURI WINDOWS / COPII DE UMBRĂ ============================


@router.get("/api/tasks")
def api_tasks(all: bool = False, s=Depends(require_user)):
    return _wa(winadmin.tasks, all)


@router.post("/api/tasks/action")
async def api_tasks_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _wa(accessguard.check_task, str(d.get("name", "")), str(d.get("action", "")))
    await run_in_threadpool(_wa, winadmin.task_action, str(d.get("path", "")), str(d.get("name", "")), str(d.get("action", "")))
    audit(s["user"], f"sarcină programată: {d.get('action')}", f"{d.get('path', '')}{d.get('name', '')}", s["ip_now"])
    return {"ok": True}


@router.get("/api/winusers")
def api_winusers(s=Depends(require_user)):
    return _wa(winadmin.users)


@router.post("/api/winusers")
async def api_winusers_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    msg = await run_in_threadpool(_wa, winadmin.user_action, d, s["user"])
    audit(s["user"], "conturi Windows", msg, s["ip_now"])
    return {"ok": True, "message": msg}


@router.get("/api/vss")
def api_vss(s=Depends(require_user)):
    return _wa(winadmin.vss)


@router.get("/api/vss/browse")
def api_vss_browse(id: str, path: str = "", s=Depends(require_user)):
    return _wa(winadmin.vss_browse, id, path)


@router.post("/api/vss")
async def api_vss_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a = d.get("action")
    if a == "create":
        await run_in_threadpool(_wa, winadmin.vss_create, str(d.get("volume", "")))
        audit(s["user"], "copie de umbră creată", str(d.get("volume")), s["ip_now"])
    elif a == "delete":
        _need_code(s, d, critical=True)
        await run_in_threadpool(_wa, winadmin.vss_delete, str(d.get("id", "")))
        audit(s["user"], "copie de umbră ștearsă", str(d.get("label") or d.get("id")), s["ip_now"])
    elif a == "storage":
        await run_in_threadpool(_wa, winadmin.vss_storage, str(d.get("volume", "")), int(d.get("max_gb", 0)))
        audit(s["user"], "spațiu copii de umbră", f"{d.get('volume')} max {d.get('max_gb')} GB", s["ip_now"])
    elif a == "schedule":
        await run_in_threadpool(_wa, winadmin.vss_schedule, list(d.get("volumes") or []), list(d.get("times") or []), s["user"])
        audit(s["user"], "program copii de umbră", f"{','.join(d.get('volumes') or [])} la {','.join(d.get('times') or [])}", s["ip_now"])
    elif a == "restore":
        target = await run_in_threadpool(_wa, winadmin.vss_restore, str(d.get("id", "")), str(d.get("path", "")), s["user"])
        audit(s["user"], "restaurare din copie de umbră", f"{d.get('path')} → {target}", s["ip_now"])
        return {"ok": True, "target": target}
    else:
        _err(Exception("Acțiune necunoscută."))
    return {"ok": True}


# ============================ PARTAJĂRI DE REȚEA (SMB) ============================
@router.get("/api/shares")
def api_shares(s=Depends(require_user)):
    return _wa(shares.overview)


@router.get("/api/shares/sessions")
def api_shares_sessions(s=Depends(require_user)):
    return _wa(shares.sessions)


@router.post("/api/shares")
async def api_shares_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a = d.get("action")
    if a in ("create", "update", "remove"):
        _need_code(s, d)
        fn = {"create": lambda: shares.create(d), "update": lambda: shares.update(d), "remove": lambda: shares.remove(str(d.get("name", "")))}[a]
        msg = await run_in_threadpool(_wa, fn)
        audit(s["user"], "partajări de rețea", msg, s["ip_now"])
        return {"ok": True, "message": msg}
    if a == "close_session":
        await run_in_threadpool(_wa, shares.close_session, str(d.get("id", "")))
        audit(s["user"], "partajări: conexiune închisă", f"{d.get('user', '')} de pe {d.get('client', '')}", s["ip_now"])
    elif a == "close_file":
        await run_in_threadpool(_wa, shares.close_file, str(d.get("id", "")))
        audit(s["user"], "partajări: fișier închis", str(d.get("path", "")), s["ip_now"])
    else:
        _err(Exception("Acțiune necunoscută."))
    return {"ok": True}


# ============================ DISCURI (ca Disk Management) ============================
@router.get("/api/disks")
def api_disks(s=Depends(require_user)):
    return _wa(disks.overview)


@router.get("/api/disks/size")
def api_disks_size(disk: int, part: int, s=Depends(require_user)):
    return _wa(disks.supported_size, disk, part)


@router.post("/api/disks")
async def api_disks_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if d.get("action") not in ("rescan", "label"):
        _need_code(s, d, critical=d.get("action") in ("format", "delete"))
    msg = await run_in_threadpool(_wa, disks.action, d)
    audit(s["user"], "discuri", msg, s["ip_now"])
    return {"ok": True, "message": msg}
