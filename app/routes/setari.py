"""Rute: Setările panoului: aspect, utilizatori, acces, adresă publică."""
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from .. import accessguard, auth, confirm, publicaccess, runtime, settings
from ..auth import audit, require_user
from ..config import IS_WINDOWS
from ..web import _body, _err, _need_code

router = APIRouter()


@router.get("/ui/public")
def ui_public():
    u = settings.ui()
    return {"title": u["display_title"], "wallpaper": u["wallpaper"]}


@router.get("/ui/wallpaper")
def ui_wallpaper():
    p = settings.wallpaper_file()
    if not p:
        raise HTTPException(404, "Not Found")
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


@router.get("/api/settings/ui")
def api_set_ui(s=Depends(require_user)):
    return settings.ui()


@router.post("/api/settings/ui")
async def api_set_ui_save(request: Request, s=Depends(require_user)):
    try:
        u = settings.save_ui(await _body(request))
        audit(s["user"], "setări: aspect", f"fundal {u['wallpaper']}, titlu „{u['title']}”", s["ip_now"])
        return u
    except settings.SettingsError as e:
        _err(e)


@router.post("/api/settings/wallpaper")
async def api_set_wallpaper(request: Request, file: UploadFile = File(...), s=Depends(require_user)):
    try:
        u = settings.save_wallpaper(await file.read())
        audit(s["user"], "setări: fundal propriu", file.filename or "", s["ip_now"])
        return u
    except settings.SettingsError as e:
        _err(e)


@router.get("/api/settings/users")
def api_users(s=Depends(require_user)):
    return settings.users_list(s["user"])


@router.post("/api/settings/users/begin")
async def api_users_begin(request: Request, s=Depends(require_user)):
    d = await _body(request)
    purpose = "move" if d.get("purpose") == "move" else "new"
    if purpose == "move":   # schimbarea factorului 2FA: parola + codul de pe telefonul actual
        try:                # greșelile se numără ca la autentificare, altfel o sesiune furată ar putea ghici parola aici
            await run_in_threadpool(confirm.unlock, s, str(d.get("password", "")), "mutarea 2FA")
        except confirm.ConfirmError as e:
            raise HTTPException(403, str(e))
    _need_code(s, d, critical=True)          # după parola bună, confirmarea e deja dată
    return settings.totp_begin(purpose, s["user"] if purpose == "move" else str(d.get("username", "")).strip()[:32])


@router.post("/api/settings/users/create")
async def api_users_create(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        settings.user_create(str(d.get("token", "")), str(d.get("username", "")).strip(), str(d.get("password", "")), str(d.get("new_code", "")))
        audit(s["user"], "utilizator nou", str(d.get("username")), s["ip_now"])
        return {"ok": True}
    except settings.SettingsError as e:
        _err(e)


@router.post("/api/settings/users/delete")
async def api_users_delete(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        n = settings.user_delete(s["user"], str(d.get("username", "")))
        audit(s["user"], "utilizator șters", f"{d.get('username')} ({n} sesiuni închise)", s["ip_now"])
        return {"ok": True}
    except settings.SettingsError as e:
        _err(e)


@router.post("/api/settings/users/move")
async def api_users_move(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        settings.totp_move(s["user"], str(d.get("token", "")), str(d.get("new_code", "")))
        n = auth.revoke_sessions(s["user"], keep_token=s["token"])
        audit(s["user"], "2FA mutat pe alt telefon", f"{n} alte sesiuni închise", s["ip_now"])
        return {"ok": True}
    except settings.SettingsError as e:
        _err(e)


@router.get("/api/settings/access")
def api_access(s=Depends(require_user)):
    return {**settings.access(), "my_ip": s["ip_now"], "windows": IS_WINDOWS}


@router.post("/api/settings/access")
async def api_access_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        r = settings.save_access(d, s["ip_now"])
        audit(s["user"], "setări: acces panou",
              f"port {r['port']}, adrese: {d.get('allowed') if d.get('allowed') is not None else 'neschimbate'}", s["ip_now"])
        return r
    except settings.SettingsError as e:
        _err(e)


@router.get("/api/settings/public")
def api_public(s=Depends(require_user)):
    return publicaccess.status()


@router.post("/api/settings/public")
async def api_public_set(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if "extra" not in d and not d.get("enable"):
        try:
            accessguard.check_public_off(s["ip_now"])
        except accessguard.WinOpsError as e:
            _err(e)
    _need_code(s, d, critical=True)
    try:
        if "extra" in d:
            publicaccess.set_extra(str(d.get("extra") or ""), s["user"])
        elif d.get("enable"):
            publicaccess.enable(str(d.get("domain", "")), s["user"])
            audit(s["user"], "adresă publică: activare pornită", str(d.get("domain")), s["ip_now"])
        else:
            publicaccess.disable(s["user"])
    except publicaccess.PublicError as e:
        _err(e)
    return {"ok": True}


@router.get("/api/settings/roots")
def api_roots_get(s=Depends(require_user)):
    return settings.roots_info()


@router.post("/api/settings/roots")
async def api_roots_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        r = settings.save_roots(d.get("roots"))
        audit(s["user"], "setări: dosare permise", ", ".join(r), s["ip_now"])
        return {"roots": r}
    except settings.SettingsError as e:
        _err(e)


@router.get("/api/settings/system")
def api_system(s=Depends(require_user)):
    return settings.system_info()


@router.post("/api/settings/restart")
def api_restart(s=Depends(require_user)):
    audit(s["user"], "repornire panou", "", s["ip_now"])
    runtime.request_restart(1.0)
    return {"ok": True}


@router.post("/api/settings/cert")
async def api_cert(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        settings.regenerate_cert()
        audit(s["user"], "certificat HTTPS regenerat", "", s["ip_now"])
        return {"ok": True}
    except settings.SettingsError as e:
        _err(e)
