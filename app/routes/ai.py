"""Rute: AI (Ollama): modele, chei API și accesul din rețeaua locală."""
import socket

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from .. import ai, auth, hardware, storage, winops, winupdate
from ..auth import audit, require_user
from ..web import _body, _err, _need_code, _wu

router = APIRouter()


def _ai(fn, *a):
    try:
        return fn(*a)
    except (RuntimeError, winops.WinOpsError) as e:
        _err(e)


@router.get("/api/ai")
def api_ai(s=Depends(require_user)):
    return {**_ai(ai.status), "cfg": ai.public_cfg()}


@router.post("/api/ai")
async def api_ai_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a = d.get("action")
    if storage.busy() and a != "check":
        _err(Exception("Se mută modelele sau documentele; încearcă după ce termină."))
    if a == "install":
        _need_code(s, d)
        r = _ai(ai.install, s["user"])
        audit(s["user"], "AI", "instalare/actualizare Ollama", s["ip_now"])
        return r
    if a == "check":
        r = await run_in_threadpool(ai.check_update)
        audit(s["user"], "AI", f"Ollama: verificare actualizare ({r['error'] or r['available']})", s["ip_now"], ok=not r["error"])
        return r
    if a == "vcrt":
        v = await run_in_threadpool(_ai, ai.install_vcrt)
        audit(s["user"], "AI", f"Microsoft Visual C++ instalat ({v})", s["ip_now"])
        return {"ok": True, "version": v}
    if a in ("start", "stop", "restart"):
        if a in ("stop", "restart"):
            await run_in_threadpool(_ai, ai.stop_service)
        if a in ("start", "restart"):
            await run_in_threadpool(_ai, ai.start_service)
        audit(s["user"], "AI", f"Ollama: {a}", s["ip_now"])
        return {"ok": True}
    if a == "uninstall":
        _need_code(s, d)
        await run_in_threadpool(_ai, ai.uninstall)
        audit(s["user"], "AI", "Ollama dezinstalat (modelele au rămas pe disc)", s["ip_now"])
        return {"ok": True}
    if a == "settings":
        if "lan" in d and d["lan"]:
            _need_code(s, d)
        ch = await run_in_threadpool(_ai, ai.set_settings, d.get("values") or {})
        audit(s["user"], "AI", "setări: " + ", ".join(ch), s["ip_now"])
        return {"ok": True}
    _err(Exception("Acțiune necunoscută."))


@router.get("/api/ai/storage")
def api_storage(brief: int = 0, s=Depends(require_user)):
    return {"state": dict(storage._state)} if brief else storage.status()


@router.get("/api/ai/storage/folders")
def api_storage_folders(path: str = "", s=Depends(require_user)):
    try:
        return storage.browse(path)
    except storage.StorageError as e:
        _err(e)


@router.post("/api/ai/storage")
async def api_storage_move(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    what, target = d.get("what"), str(d.get("dir") or "")
    try:
        if what == "models":
            await run_in_threadpool(storage.move_models, target, d.get("adopt") is True)
        elif what == "docs":
            await run_in_threadpool(storage.move_docs, target)
        else:
            _err(Exception("Alege ce muți."))
    except storage.StorageError as e:
        _err(e)
    audit(s["user"], "AI: " + ("dosarul modelelor" if what == "models" else "dosarul documentelor"), target or "implicit", s["ip_now"])
    return {"ok": True}


@router.get("/api/ai/log/download")
def api_ai_log_download(s=Depends(require_user)):
    p = ai.AI_DIR / "ollama.log"
    if not p.exists():
        _err(Exception("Jurnalul nu există încă (Ollama nu a pornit niciodată din panou)."), 404)
    audit(s["user"], "AI", "jurnal Ollama descărcat", s["ip_now"])
    from datetime import datetime as _dt
    return FileResponse(p, filename=f"ollama-{socket.gethostname()}-{_dt.now():%Y%m%d-%H%M}.log", media_type="text/plain")


@router.get("/api/ai/log")
def api_ai_log(lines: int = 300, s=Depends(require_user)):
    return {"text": ai.log_tail(lines)}


@router.get("/api/ai/models")
def api_ai_models(s=Depends(require_user)):
    return _ai(ai.models)


@router.get("/api/ai/library")
def api_ai_library(q: str = "", cap: str = "", sort: str = "", s=Depends(require_user)):
    return _ai(ai.library, q, cap, sort)


@router.get("/api/ai/library/tags")
def api_ai_library_tags(name: str, s=Depends(require_user)):
    return _ai(ai.library_tags, name)


@router.get("/api/ai/models/show")
def api_ai_model_show(name: str, s=Depends(require_user)):
    return _ai(ai.show, name)


@router.post("/api/ai/models")
async def api_ai_models_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a, name = d.get("action"), str(d.get("name", ""))
    if storage.busy() and a != "cancel":
        _err(Exception("Se mută modelele sau documentele; încearcă după ce termină."))
    if a == "pull":
        _ai(ai.pull, name)
        audit(s["user"], "AI", f"descărcare model {name}", s["ip_now"])
    elif a == "cancel":
        ai.cancel_pull(name)
    elif a == "delete":
        await run_in_threadpool(_ai, ai.delete, name)
        audit(s["user"], "AI", f"model șters: {name}", s["ip_now"])
    elif a in ("load", "unload"):
        await run_in_threadpool(_ai, ai.load, name, a == "unload")
    else:
        _err(Exception("Acțiune necunoscută."))
    return {"ok": True}


@router.post("/api/ai/keys")
async def api_ai_keys(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if d.get("action") == "create":
        _need_code(s, d, critical=True)
        raw = ai.key_create(str(d.get("name", "")))
        audit(s["user"], "AI", f"cheie API creată: {d.get('name', '')}", s["ip_now"])
        return {"ok": True, "key": raw}
    if d.get("action") == "delete":
        ai.key_delete(str(d.get("id", "")))
        audit(s["user"], "AI", f"cheie API ștearsă: {d.get('id', '')}", s["ip_now"])
        return {"ok": True}
    _err(Exception("Acțiune necunoscută."))


async def _ai_lan(request: Request, kind: str, path: str):
    ip = auth.client_ip(request)
    c = ai.cfg()
    if not c["lan"]:
        return JSONResponse({"error": "Accesul AI din rețea e oprit din panou."}, status_code=403)
    if not ai.lan_ip(ip):
        return JSONResponse({"error": "Accesul AI e permis doar din rețeaua locală."}, status_code=403)
    raw = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip() or request.headers.get("x-api-key", "")
    if not ai.check_key(raw, ip):
        return JSONResponse({"error": "Cheie API lipsă sau greșită."}, status_code=401)
    allowed = ai.ALLOWED_V1 if kind == "v1" else ai.ALLOWED_NATIVE
    if (request.method, path.strip("/")) not in allowed:
        return JSONResponse({"error": "Operație nepermisă prin acces din rețea."}, status_code=403)
    body = await request.body()
    if len(body) > 20 * 1024 * 1024:
        return JSONResponse({"error": "Cerere prea mare."}, status_code=413)
    target = ("/v1/" if kind == "v1" else "/api/") + path.strip("/")
    status_, ctype, gen = await run_in_threadpool(ai.proxy, request.method, target, body)
    return StreamingResponse(gen, status_code=status_, media_type=ctype, headers={"Cache-Control": "no-store"})


@router.api_route("/ai/v1/{path:path}", methods=["GET", "POST"])
async def ai_lan_v1(path: str, request: Request):
    return await _ai_lan(request, "v1", path)


@router.api_route("/ai/api/{path:path}", methods=["GET", "POST"])
async def ai_lan_native(path: str, request: Request):
    return await _ai_lan(request, "native", path)


@router.get("/api/hardware")
def api_hardware(refresh: int = 0, s=Depends(require_user)):
    try:
        return hardware.info(bool(refresh))
    except winops.WinOpsError as e:
        _err(e)


@router.get("/api/winupdate/status")
def api_wu_status(s=Depends(require_user)):
    return winupdate.status()


@router.get("/api/winupdate/count")
def api_wu_count(s=Depends(require_user)):
    return {"count": winupdate.count_available()}


@router.post("/api/winupdate/check")
def api_wu_check(s=Depends(require_user)):
    _wu(winupdate.check)
    audit(s["user"], "Windows Update: verificare", "", s["ip_now"])
    return {"ok": True}


@router.post("/api/winupdate/install")
async def api_wu_install(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d)
    ids = "*" if d.get("all") else [str(x) for x in d.get("ids", [])]
    _wu(winupdate.install, ids, s["user"], bool(d.get("reboot_after")))
    audit(s["user"], "Windows Update: instalare pornită", "toate" if ids == "*" else f"{len(ids)} actualizări", s["ip_now"])
    return {"ok": True}


@router.post("/api/winupdate/hide")
async def api_wu_hide(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _wu(winupdate.hide, str(d.get("id", "")))
    audit(s["user"], "Windows Update: actualizare ascunsă", str(d.get("title", d.get("id"))), s["ip_now"])
    return {"ok": True}


@router.get("/api/winupdate/history")
def api_wu_history(s=Depends(require_user)):
    return _wu(winupdate.history)


@router.post("/api/winupdate/reboot")
async def api_wu_reboot(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if d.get("cancel"):
        _wu(winupdate.cancel_reboot)
        audit(s["user"], "repornire server anulată", "", s["ip_now"])
        return {"ok": True, "reboot_at": None}
    _need_code(s, d)
    at = _wu(winupdate.reboot_at, str(d["at"]), s["user"]) if d.get("at") else _wu(winupdate.schedule_reboot, int(d.get("minutes", 1)), s["user"])
    return {"ok": True, "reboot_at": at}


@router.post("/api/winupdate/config")
async def api_wu_cfg(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if d.get("auto_install"):
        _need_code(s, d)
    c = _wu(winupdate.save_cfg, d)
    audit(s["user"], "Windows Update: setări", f"verificare {'zilnic ' + c['check_time'] if c['auto_check'] else 'oprită'}; "
          f"instalare automată {'da' if c['auto_install'] else 'nu'}", s["ip_now"])
    return c
