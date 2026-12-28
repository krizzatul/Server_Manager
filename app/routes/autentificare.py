"""Rute: Autentificare, cont propriu și sesiuni."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .. import alerts, auth, confirm
from ..auth import (
    SESSION_COOKIE, audit, check_password, client_ip, create_session, destroy_session, get_users,
    is_locked, register_failure, require_user)
from ..config import CONFIG, IS_WINDOWS, save_config
from ..web import _body, _err, step_up_on

router = APIRouter()


@router.post("/api/login")
async def api_login(request: Request):
    """Utilizatorul, parola și codul 2FA se verifică împreună; răspunsul nu spune care e greșit. Detaliul apare doar în jurnal."""
    ip = client_ip(request)
    if is_locked(ip):
        audit("-", "login", "blocat temporar", ip, ok=False)
        raise HTTPException(429, f"Prea multe încercări. Așteaptă {CONFIG['lockout_minutes']} minute.")
    d = await _body(request)
    user = str(d.get("username", ""))[:64]
    if not get_users():
        raise HTTPException(500, "Nu există niciun utilizator. Rulează configurare.py pe server.")
    if auth.account_locked(user, ip):
        register_failure(ip)
        audit(user, "login", "cont blocat temporar", ip, ok=False)
        raise HTTPException(429, f"Contul este blocat temporar din cauza prea multor încercări greșite. Încearcă peste {CONFIG.get('account_lock_minutes', 30)} de minute.")
    if not auth.attempt(user, ip):           # numărată înainte de verificare; se șterge dacă e bună
        raise HTTPException(429, f"Prea multe încercări. Așteaptă {CONFIG['lockout_minutes']} minute.")
    known = await run_in_threadpool(check_password, user, str(d.get("password", "")))
    if not known or not await run_in_threadpool(auth.verify_code, user, str(d.get("code") or "")):
        audit(user, "login", "cod 2FA greșit, după o parolă corectă" if known else "date greșite", ip, ok=False)
        if auth.account_locked(user):
            audit(user, "cont blocat", f"{CONFIG.get('account_max_failures', 10)} încercări greșite în {CONFIG.get('account_window_minutes', 30)} min", ip, ok=False)
        raise HTTPException(401, "Utilizator, parolă sau cod 2FA greșit.")
    auth.attempt_ok(user, ip)
    token = create_session(user, ip, request.headers.get("user-agent", ""))
    prev = auth.record_login(user, ip)
    audit(user, "login", "", ip)
    try:
        alerts.on_login(user, ip)
    except Exception:
        pass
    resp = JSONResponse({"ok": True, "previous": prev})
    resp.set_cookie(SESSION_COOKIE, token, httponly=True, secure=CONFIG["secure_cookies"], samesite="strict",
                    max_age=CONFIG["session_minutes"] * 60)
    return resp


@router.post("/api/logout")
def api_logout(request: Request, s=Depends(require_user)):
    destroy_session(s["token"])
    audit(s["user"], "logout", "", s["ip_now"])
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@router.get("/api/me")
def api_me(s=Depends(require_user)):
    return {"user": s["user"], "windows": IS_WINDOWS, "ip": s["ip_now"], "step_up": step_up_on()}


@router.post("/api/account/stepup")
async def api_stepup(request: Request, s=Depends(require_user)):
    """Pornirea nu cere cod; oprirea cere întotdeauna codul 2FA (ca să nu poată fi oprită de cineva cu o sesiune furată)."""
    d = await _body(request)
    on = bool(d.get("enabled"))
    if not on and not auth.verify_code(s["user"], str(d.get("code", ""))):
        audit(s["user"], "setări", "cod 2FA greșit la oprirea confirmării cu cod", s["ip_now"], ok=False)
        raise HTTPException(403, "Cod 2FA greșit sau deja folosit.")
    sec = dict(CONFIG.get("security", {}))
    sec["step_up_2fa"] = on
    CONFIG["security"] = sec
    save_config(CONFIG)
    audit(s["user"], "setări", "cod 2FA cerut și la operațiile sensibile" if on else "cod 2FA cerut doar la autentificare", s["ip_now"])
    return {"ok": True, "step_up": on}


@router.post("/api/confirm")
async def api_confirm(request: Request, s=Depends(require_user)):
    """Parola panoului, cerută înaintea unei acțiuni care poate da control asupra serverului (răspunsul 428)."""
    d = await _body(request)
    try:
        await run_in_threadpool(confirm.unlock, s, str(d.get("password") or ""))
    except confirm.ConfirmError as e:
        _err(e)
    return {"ok": True, "minutes": confirm.UNLOCK // 60}


@router.get("/api/account/sessions")
def api_sessions(s=Depends(require_user)):
    return auth.list_sessions(s["token"])


@router.post("/api/account/sessions/revoke")
async def api_revoke(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if d.get("all_others"):
        n = auth.revoke_sessions(s["user"], keep_token=s["token"])
        audit(s["user"], "sesiuni închise", f"{n} alte sesiuni", s["ip_now"])
    else:
        n = auth.revoke_sessions(s["user"], sid=str(d.get("id", "")))
        audit(s["user"], "sesiune închisă", str(d.get("id")), s["ip_now"])
    return {"ok": True, "closed": n}


@router.post("/api/account/password")
async def api_password(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        await run_in_threadpool(confirm.unlock, s, str(d.get("current", "")), "schimbarea parolei")
    except confirm.ConfirmError as e:
        _err(e)
    try:
        await run_in_threadpool(auth.change_password, s["user"], str(d.get("current", "")), str(d.get("new", "")), str(d.get("code", "")), need_code=step_up_on())
    except ValueError as e:
        audit(s["user"], "schimbare parolă", str(e), s["ip_now"], ok=False)
        _err(e)
    n = auth.revoke_sessions(s["user"], keep_token=s["token"])
    audit(s["user"], "schimbare parolă", f"reușită; {n} alte sesiuni închise", s["ip_now"])
    return {"ok": True}
