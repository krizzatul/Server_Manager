"""Rute: Aplicațiile legate de panou: ARK Server Manager, eSurvey AI Hub și eSurvey Dosare."""
from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from .. import ark, arkcopy, arkpublic, arksetup, dosare, hub, hubpublic, webguard
from ..auth import audit, require_user
from ..monitor import monitor
from ..winops import WinOpsError
from ..web import _body, _err, _need_code

router = APIRouter()


# ============================ ARK SERVER MANAGER ============================
@router.get("/api/ark/overview")
def api_ark(s=Depends(require_user)):
    stats = {p["pid"]: p for p in monitor.get_processes()}
    return {**ark.overview(stats), "public_url": arkpublic.url()}


@router.post("/api/ark/dir")
async def api_ark_dir(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        ark.set_dir(str(d.get("dir", "")))
    except ark.ArkError as e:
        _err(e)
    audit(s["user"], "ARK: dosarul managerului", str(d.get("dir")), s["ip_now"])
    return {"ok": True}


@router.get("/api/ark/setup")
async def api_ark_setup(force: int = 0, s=Depends(require_user)):
    """Ce îi lipsește serverului ca managerul ARK să ruleze, plus starea pregătirii în curs."""
    st = arksetup.state()
    if st["running"]:
        return {"state": st, "check": None, "error": None}
    try:
        return {"state": st, "check": await run_in_threadpool(arksetup.check, bool(force)), "error": None}
    except (ark.ArkError, WinOpsError) as e:
        return {"state": st, "check": None, "error": str(e), "nodata": arkcopy.needed()}


@router.post("/api/ark/setup")
async def api_ark_setup_start(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        await run_in_threadpool(arksetup.start, s["user"], bool(d.get("games")))
    except ark.ArkError as e:
        _err(e)
    audit(s["user"], "ARK: pregătire și pornire", "cu porturile de joc" if d.get("games") else "", s["ip_now"])
    return {"ok": True}


@router.get("/api/ark/copies")
async def api_ark_copies(dir: str = "", s=Depends(require_user)):
    """Copiile .arkbak dintr-un dosar, pentru un manager care nu are încă date."""
    folder = dir or await run_in_threadpool(arkcopy.default_dir)
    try:
        return {"dir": folder, "files": await run_in_threadpool(arkcopy.files, folder) if folder else []}
    except ark.ArkError as e:
        return {"dir": folder, "files": [], "error": str(e)}


@router.post("/api/ark/restore")
async def api_ark_restore(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    name = str(d.get("name", ""))
    try:
        r = await run_in_threadpool(arkcopy.restore, str(d.get("dir", "")), name, str(d.get("password") or ""))
    except (ark.ArkError, WinOpsError, OSError) as e:
        audit(s["user"], "ARK: restaurarea datelor", f"{name}: {e}", s["ip_now"], ok=False)
        _err(e)
    audit(s["user"], "ARK: restaurarea datelor", f"{name}: {r['servers']} servere", s["ip_now"])
    return r


@router.get("/api/ark/public")
async def api_ark_public(s=Depends(require_user)):
    return await run_in_threadpool(arkpublic.status)


@router.post("/api/ark/public")
async def api_ark_public_set(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        if d.get("enable"):
            await run_in_threadpool(arkpublic.enable, str(d.get("domain", "")), s["user"])
        else:
            await run_in_threadpool(arkpublic.disable, s["user"])
    except ark.ArkError as e:
        _err(e)
    audit(s["user"], "ARK: acces din internet", f"pornire {d.get('domain')}" if d.get("enable") else "oprire", s["ip_now"])
    return {"ok": True}


# ============================ eSURVEY AI HUB ============================
def _with_open(overview, public, ip: str) -> dict:
    o = overview()
    return {**o, "open_url": webguard.open_url(o.get("url") or "", public(), ip)}


@router.get("/api/hub/overview")
async def api_hub(s=Depends(require_user)):
    return await run_in_threadpool(_with_open, hub.overview, hubpublic.cfg, s["ip_now"])


@router.post("/api/hub/dir")
async def api_hub_dir(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        hub.set_dir(str(d.get("dir", "")))
    except hub.HubError as e:
        _err(e)
    audit(s["user"], "AI Hub: dosarul aplicației", str(d.get("dir")), s["ip_now"])
    return {"ok": True}


@router.get("/api/hub/public")
async def api_hub_public(s=Depends(require_user)):
    return await run_in_threadpool(hubpublic.status)


@router.post("/api/hub/public")
async def api_hub_public_set(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        if d.get("enable"):
            await run_in_threadpool(hubpublic.enable, str(d.get("domain", "")), s["user"])
        else:
            await run_in_threadpool(hubpublic.disable, s["user"])
    except hub.HubError as e:
        _err(e)
    audit(s["user"], "AI Hub: acces din internet", f"pornire {d.get('domain')}" if d.get("enable") else "oprire", s["ip_now"])
    return {"ok": True}


@router.get("/api/hub/update")
async def api_hub_update(force: int = 0, s=Depends(require_user)):
    return await run_in_threadpool(hub.check_update, bool(force))


@router.get("/api/hub/install")
def api_hub_install_state(s=Depends(require_user)):
    return hub.install_state()


@router.post("/api/hub/need-code")
async def api_hub_need_code(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    hub.set_need_code(d.get("on") is not False)
    audit(s["user"], "AI Hub: codul versiunii", "cerut" if hub.need_code() else "NU se cere", s["ip_now"])
    return {"need_code": hub.need_code()}


@router.post("/api/hub/install")
async def api_hub_install(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        hub.install(str(d.get("admin", "")), str(d.get("password", "")), str(d.get("token", "")), str(d.get("name", "")),
                    update=bool(d.get("update")), code=str(d.get("version_code") or ""))
    except hub.HubError as e:
        _err(e)
    audit(s["user"], "AI Hub: " + ("actualizare pornită" if d.get("update") else "instalare pornită"),
          "" if d.get("update") else f"administrator {d.get('admin', '')}", s["ip_now"])
    return {"ok": True}


# ============================ eSURVEY DOSARE ============================
D = dosare.APP


@router.get("/api/dosare/overview")
async def api_dosare(s=Depends(require_user)):
    return await run_in_threadpool(_with_open, D.overview, D.public_cfg, s["ip_now"])


@router.post("/api/dosare/dir")
async def api_dosare_dir(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        D.set_dir(str(d.get("dir", "")))
    except dosare.AppError as e:
        _err(e)
    audit(s["user"], "Dosare: dosarul aplicației", str(d.get("dir")), s["ip_now"])
    return {"ok": True}


@router.get("/api/dosare/public")
async def api_dosare_public(s=Depends(require_user)):
    return await run_in_threadpool(D.public_status)


@router.post("/api/dosare/public")
async def api_dosare_public_set(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        if d.get("enable"):
            await run_in_threadpool(D.enable_public, str(d.get("domain", "")), s["user"])
        else:
            await run_in_threadpool(D.disable_public, s["user"])
    except dosare.AppError as e:
        _err(e)
    audit(s["user"], "Dosare: acces din internet", f"pornire {d.get('domain')}" if d.get("enable") else "oprire", s["ip_now"])
    return {"ok": True}


@router.get("/api/dosare/update")
async def api_dosare_update(force: int = 0, s=Depends(require_user)):
    return await run_in_threadpool(D.check_update, bool(force))


@router.get("/api/dosare/install")
def api_dosare_install_state(s=Depends(require_user)):
    return D.install_state()


@router.post("/api/dosare/need-code")
async def api_dosare_need_code(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    D.set_need_code(d.get("on") is not False)
    audit(s["user"], "Dosare: codul versiunii", "cerut" if D.need_code() else "NU se cere", s["ip_now"])
    return {"need_code": D.need_code()}


@router.post("/api/dosare/install")
async def api_dosare_install(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        D.install(str(d.get("admin", "")), str(d.get("password", "")), str(d.get("token", "")), str(d.get("name", "")),
                  update=bool(d.get("update")), code=str(d.get("version_code") or ""))
    except dosare.AppError as e:
        _err(e)
    audit(s["user"], "Dosare: " + ("actualizare pornită" if d.get("update") else "instalare pornită"),
          "" if d.get("update") else f"administrator {d.get('admin', '')}", s["ip_now"])
    return {"ok": True}
