"""Server Manager — panou web pentru administrarea unui server Windows."""
import os
import shutil
import socket
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import psutil
from starlette.concurrency import run_in_threadpool
# Verificarea certificatelor HTTPS prin Windows, nu prin lista proprie a lui Python. Un Windows proaspăt instalat
# are puține certificate rădăcină și le aduce la nevoie; Python nu știe să i le ceară și eșua cu
# CERTIFICATE_VERIFY_FAILED (ex. la descărcarea Caddy de pe GitHub sau la actualizări).
try:
    import truststore
    truststore.inject_into_ssl()
except Exception:  # noqa: BLE001  (fără biblioteca nouă, totul merge ca înainte)
    pass

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import ai, airag, alerts, ark, hub, disks, geoblock, gpu, geoip, hardening, hardware, idrac, memtest, network, perflog, power, ratelimit, shares, trafficlog, winadmin, database, files, publicaccess, runtime, security, settings, updater, website, winops, winupdate
from . import auth
from .auth import (SESSION_COOKIE, audit, check_login, clear_failures, client_ip, create_session,
                   destroy_session, get_session, get_users, is_locked, read_audit, register_failure, require_user)
from .backup import BackupError, backups
from .config import CONFIG, IS_WINDOWS, STATIC_DIR, load_config, resolve_path, save_config
from .monitor import connections, kill_process, monitor

_started = False


@asynccontextmanager
async def lifespan(_app):
    global _started
    if not _started:  # la repornirea din Setări serverul web pornește din nou în același proces
        _started = True
        monitor.start()
        hardening.ensure()
        try:
            from . import secretbox
            secretbox.migrate()
        except Exception as e:  # noqa: BLE001
            import logging
            logging.getLogger("servermanager").warning("criptarea secretelor a eșuat: %s", e)
        backups.start_scheduler()
        security.start_autoblock()
        database.start_scheduler()
        winupdate.start_scheduler()
        updater.finish_pending()
        updater.start_auto_check()
        alerts.start()
        idrac.start_poller()
        geoblock.monthly()
        trafficlog.start()
        perflog.start()
        gpu.start()
        ai.start_watch()
        airag.start_auto()
        threading.Thread(target=lambda: website.cloudips.refresh(), daemon=True).start()
    publicaccess.resume()         # la fiecare pornire: termină/verifică trecerea pe adresa publică
    yield


app = FastAPI(title="Server Manager", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

# Mărimea maximă a corpului cererii, verificată din antet ÎNAINTE de a citi ceva (încărcările se scriu altfel întâi
# în fișiere temporare, deci un fișier uriaș ar putea umple discul de sistem).
_MB = 1024 * 1024
BODY_LIMITS = {"/api/files/upload": None, "/api/ai/docs/upload": 210 * _MB, "/api/ai/chat/image": 16 * _MB,
               "/api/update/upload": 101 * _MB, "/api/settings/wallpaper": 16 * _MB, "/api/site/deploy": 510 * _MB}
DEFAULT_BODY_LIMIT = 16 * _MB
AI_BODY_LIMIT = 64 * _MB


def _body_too_big(request: Request, path: str):
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    limit = BODY_LIMITS.get(path, AI_BODY_LIMIT if path.startswith("/ai/") else DEFAULT_BODY_LIMIT)
    if limit is None:   # Fișiere: limită din setări (implicit 20 GB)
        limit = int(CONFIG.get("max_upload_gb", 20)) * 1024 * _MB
    cl = request.headers.get("content-length")
    if cl is None:
        if request.headers.get("transfer-encoding"):
            return (411, "Cererea trebuie să precizeze mărimea (Content-Length).")
        return None
    try:
        n = int(cl)
    except ValueError:
        return (400, "Content-Length invalid.")
    if n > limit:
        return (413, f"Cererea depășește limita de {limit // _MB} MB.")
    return None


@app.middleware("http")
async def security_headers(request: Request, call_next):
    ip = auth.client_ip(request)
    path = request.url.path
    wait = ratelimit.check(ip, path)
    too_big = _body_too_big(request, path)
    if too_big:
        resp = JSONResponse({"detail": too_big[1]}, status_code=too_big[0])
    elif wait:
        resp = JSONResponse({"detail": "Prea multe cereri. Încearcă din nou peste câteva secunde."}, status_code=429,
                            headers={"Retry-After": str(wait)})
    else:
        resp = await call_next(request)
        ratelimit.note(ip, path, resp.status_code)
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    resp.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    resp.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'self'; object-src 'none'"
    )
    if CONFIG["secure_cookies"]:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/static/") or request.url.path in ("/", "/login"):
        # după o actualizare, browserul trebuie să ia imediat noul cod al interfeței (verifică cu serverul, fără să descarce
        # din nou ce nu s-a schimbat)
        resp.headers.setdefault("Cache-Control", "no-cache")
    return resp


# Singurele rute care răspund fără autentificare. Orice altă rută trebuie să ceară sesiune (require_user);
# testul tests/test_securitate.py și verificarea din aplicația Securitate pică dacă apare una nouă neprotejată.
PUBLIC_ROUTES = {("GET", "/"), ("GET", "/login"), ("GET", "/favicon.ico"), ("POST", "/api/login"),
                 ("GET", "/ui/public"), ("GET", "/ui/wallpaper"), ("POST", "/public/oferta"),
                 # API AI pentru rețeaua locală: are autentificare proprie (cheie API) și acceptă doar adrese din LAN
                 ("GET", "/ai/v1/{path:path}"), ("POST", "/ai/v1/{path:path}"), ("GET", "/ai/api/{path:path}"), ("POST", "/ai/api/{path:path}")}


def route_audit() -> dict:
    from fastapi.routing import APIRoute
    total, unprotected = 0, []
    for r in app.routes:
        if not isinstance(r, APIRoute):
            continue
        for meth in r.methods:
            total += 1
            if auth.require_user not in [d.call for d in r.dependant.dependencies] and (meth, r.path) not in PUBLIC_ROUTES:
                unprotected.append(f"{meth} {r.path}")
    return {"total": total, "public": len(PUBLIC_ROUTES), "unprotected": sorted(unprotected)}


def _err(e: Exception, status=400):
    raise HTTPException(status_code=status, detail=str(e))


# ============================ PAGINI ============================
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    if not get_session(request):
        return RedirectResponse("/login", status_code=302)
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/login", response_class=HTMLResponse)
def login_page():
    return FileResponse(STATIC_DIR / "login.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(STATIC_DIR / "favicon.ico")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


async def _body(request: Request) -> dict:
    """Corpul JSON al cererii, doar ca obiect; altfel 400 (nu 500)."""
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Cerere invalidă: corpul trebuie să fie JSON.")
    if not isinstance(d, dict):
        raise HTTPException(400, "Cerere invalidă: se aștepta un obiect JSON.")
    return d


@app.exception_handler(KeyError)
@app.exception_handler(TypeError)
@app.exception_handler(ValueError)
@app.exception_handler(AttributeError)
async def _bad_input(request: Request, exc: Exception):
    """Date lipsă sau de alt tip decât trebuie: 400 cu mesaj clar; detaliul rămâne doar în jurnalul serverului."""
    import logging
    logging.getLogger("servermanager").warning("cerere invalidă %s %s: %r", request.method, request.url.path, exc)
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": "Date invalide sau incomplete în cerere."}, status_code=400)


# ============================ AUTENTIFICARE ============================
@app.post("/api/login")
async def api_login(request: Request):
    ip = client_ip(request)
    if is_locked(ip):
        audit("-", "login", "blocat temporar", ip, ok=False)
        raise HTTPException(429, f"Prea multe încercări. Așteaptă {CONFIG['lockout_minutes']} minute.")
    d = await _body(request)
    user = str(d.get("username", ""))[:64]
    if not get_users():
        raise HTTPException(500, "Nu există niciun utilizator. Rulează configurare.py pe server.")
    if auth.account_locked(user):
        register_failure(ip)
        audit(user, "login", "cont blocat temporar", ip, ok=False)
        raise HTTPException(429, f"Contul este blocat temporar din cauza prea multor încercări greșite. Încearcă peste {CONFIG.get('account_lock_minutes', 30)} de minute.")
    if not await run_in_threadpool(check_login, user, str(d.get("password", "")), str(d.get("code", ""))):
        register_failure(ip)
        auth.register_user_failure(user)
        audit(user, "login", "date greșite", ip, ok=False)
        if auth.account_locked(user):
            audit(user, "cont blocat", f"{CONFIG.get('account_max_failures', 10)} încercări greșite în {CONFIG.get('account_window_minutes', 30)} min", ip, ok=False)
        raise HTTPException(401, "Utilizator, parolă sau cod 2FA greșit.")
    clear_failures(ip)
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


@app.post("/api/logout")
def api_logout(request: Request, s=Depends(require_user)):
    destroy_session(s["token"])
    audit(s["user"], "logout", "", s["ip_now"])
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@app.get("/api/me")
def api_me(s=Depends(require_user)):
    return {"user": s["user"], "windows": IS_WINDOWS, "ip": s["ip_now"], "step_up": step_up_on()}


@app.post("/api/account/stepup")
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


@app.get("/api/account/sessions")
def api_sessions(s=Depends(require_user)):
    return auth.list_sessions(s["token"])


@app.post("/api/account/sessions/revoke")
async def api_revoke(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if d.get("all_others"):
        n = auth.revoke_sessions(s["user"], keep_token=s["token"])
        audit(s["user"], "sesiuni închise", f"{n} alte sesiuni", s["ip_now"])
    else:
        n = auth.revoke_sessions(s["user"], sid=str(d.get("id", "")))
        audit(s["user"], "sesiune închisă", str(d.get("id")), s["ip_now"])
    return {"ok": True, "closed": n}


@app.post("/api/account/password")
async def api_password(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        await run_in_threadpool(auth.change_password, s["user"], str(d.get("current", "")), str(d.get("new", "")), str(d.get("code", "")), need_code=True)
    except ValueError as e:
        audit(s["user"], "schimbare parolă", str(e), s["ip_now"], ok=False)
        _err(e)
    n = auth.revoke_sessions(s["user"], keep_token=s["token"])
    audit(s["user"], "schimbare parolă", f"reușită; {n} alte sesiuni închise", s["ip_now"])
    return {"ok": True}


# ============================ MONITORIZARE ============================
@app.get("/api/overview")
def api_overview(s=Depends(require_user)):
    return monitor.snapshot()


@app.get("/api/history")
def api_history(s=Depends(require_user)):
    return monitor.get_history()


@app.get("/api/system-errors")
def api_system_errors(s=Depends(require_user)):
    try:
        return winops.system_errors()
    except winops.WinOpsError as e:
        _err(e)


# ============================ PROCESE ============================
@app.get("/api/processes")
def api_processes(s=Depends(require_user)):
    return monitor.get_processes()


@app.post("/api/processes/{pid}/kill")
def api_kill(pid: int, s=Depends(require_user)):
    if pid in (0, 4) or pid == psutil.Process().pid:
        _err(Exception("Acest proces nu poate fi oprit din panou."))
    try:
        name = kill_process(pid)
        audit(s["user"], "proces oprit", f"{name} (PID {pid})", s["ip_now"])
        return {"ok": True}
    except psutil.Error as e:
        audit(s["user"], "proces oprit", f"PID {pid}: {e}", s["ip_now"], ok=False)
        _err(Exception(f"Nu am putut opri procesul: {e}"))


# ============================ SERVICII ============================
@app.get("/api/services")
def api_services(force: bool = False, s=Depends(require_user)):
    try:
        return winops.list_services(force)
    except winops.WinOpsError as e:
        _err(e)


@app.post("/api/services/action")
async def api_service_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    name, action = str(d.get("name", "")), str(d.get("action", ""))
    try:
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


# ============================ FIREWALL ============================
@app.get("/api/firewall/rules")
def api_fw_rules(force: bool = False, s=Depends(require_user)):
    try:
        return {"rules": winops.list_firewall_rules(force), "profiles": winops.firewall_profiles(),
                "protected": winops.protected_rules()}
    except winops.WinOpsError as e:
        _err(e)


@app.post("/api/firewall/rule")
async def api_fw_create(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        name = winops.firewall_rule_create(d)
        audit(s["user"], "firewall: regulă nouă",
              f"{d.get('display')} | {d.get('direction')} {d.get('action')} {d.get('protocol')} port {d.get('localPort')} de la {d.get('remoteAddress')}",
              s["ip_now"])
        return {"ok": True, "name": name}
    except winops.WinOpsError as e:
        _err(e)


@app.post("/api/firewall/rule/toggle")
async def api_fw_toggle(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        winops.firewall_rule_toggle(str(d["name"]), bool(d["enable"]))
        audit(s["user"], "firewall: " + ("activare" if d["enable"] else "dezactivare"), str(d.get("display") or d["name"]), s["ip_now"])
        return {"ok": True}
    except winops.WinOpsError as e:
        _err(e)


@app.post("/api/firewall/rule/delete")
async def api_fw_delete(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        winops.firewall_rule_delete(str(d["name"]))
        audit(s["user"], "firewall: ștergere", str(d.get("display") or d["name"]), s["ip_now"])
        return {"ok": True}
    except winops.WinOpsError as e:
        _err(e)


@app.post("/api/firewall/logging")
async def api_fw_logging(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        winops.firewall_set_logging(bool(d.get("enable")))
        audit(s["user"], "firewall: jurnalizare blocări", "pornită" if d.get("enable") else "oprită", s["ip_now"])
        return {"ok": True}
    except winops.WinOpsError as e:
        _err(e)


@app.post("/api/firewall/block-ip")
async def api_block_ip(request: Request, s=Depends(require_user)):
    d = await _body(request)
    ip = str(d.get("ip", ""))
    if ip == s["ip_now"]:
        _err(Exception("Acesta este IP-ul tău actual — te-ai bloca singur."))
    hours = int(d.get("hours", 0) or 0)
    try:
        import ipaddress
        ipaddress.ip_address(ip)
        security.block(ip, "blocat manual din panou", 0, hours=hours, by=s["user"])
        audit(s["user"], "firewall: IP blocat", ip + (f" ({hours} h)" if hours else " (permanent)"), s["ip_now"])
        return {"ok": True}
    except ValueError:
        _err(Exception("IP invalid"))
    except winops.WinOpsError as e:
        _err(e)


# ============================ SETĂRI ============================
def step_up_on() -> bool:
    """Dacă e oprit (implicit), codul 2FA se cere doar la autentificare, nu și la operațiile sensibile."""
    return bool(CONFIG.get("security", {}).get("step_up_2fa", False))


def _code_ok(s, d) -> bool:
    return (not step_up_on()) or auth.verify_code(s["user"], str(d.get("code", "")))


_code_misses: dict = {}


def _need_code(s, d, critical: bool = False):
    """critical=True: acțiuni rare cu impact mare (conturi, 2FA, parolă, actualizarea panoului, acces/expunere,
    chei API, conturi Windows). Pentru ele codul 2FA se cere mereu, indiferent de setarea „doar la login”."""
    ok = auth.verify_code(s["user"], str(d.get("code", ""))) if critical else _code_ok(s, d)
    if not ok:
        audit(s["user"], "setări", "cod 2FA greșit la confirmare", s["ip_now"], ok=False)
        n = _code_misses[s["token"]] = _code_misses.get(s["token"], 0) + 1
        if n >= 5:   # o sesiune care ghicește coduri e închisă
            _code_misses.pop(s["token"], None)
            auth.destroy_session(s["token"])
            audit(s["user"], "sesiune închisă", "5 coduri 2FA greșite la confirmare", s["ip_now"], ok=False)
            raise HTTPException(401, "Prea multe coduri greșite. Sesiunea a fost închisă; autentifică-te din nou.")
        raise HTTPException(403, "Cod 2FA greșit sau deja folosit. Așteaptă codul următor.")


@app.get("/ui/public")
def ui_public():
    u = settings.ui()
    return {"title": u["display_title"], "wallpaper": u["wallpaper"]}


@app.get("/ui/wallpaper")
def ui_wallpaper():
    p = settings.wallpaper_file()
    if not p:
        raise HTTPException(404, "Not Found")
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


@app.get("/api/settings/ui")
def api_set_ui(s=Depends(require_user)):
    return settings.ui()


@app.post("/api/settings/ui")
async def api_set_ui_save(request: Request, s=Depends(require_user)):
    try:
        u = settings.save_ui(await _body(request))
        audit(s["user"], "setări: aspect", f"fundal {u['wallpaper']}, titlu „{u['title']}”", s["ip_now"])
        return u
    except settings.SettingsError as e:
        _err(e)


@app.post("/api/settings/wallpaper")
async def api_set_wallpaper(request: Request, file: UploadFile = File(...), s=Depends(require_user)):
    try:
        u = settings.save_wallpaper(await file.read())
        audit(s["user"], "setări: fundal propriu", file.filename or "", s["ip_now"])
        return u
    except settings.SettingsError as e:
        _err(e)


@app.get("/api/settings/users")
def api_users(s=Depends(require_user)):
    return settings.users_list(s["user"])


@app.post("/api/settings/users/begin")
async def api_users_begin(request: Request, s=Depends(require_user)):
    d = await _body(request)
    purpose = "move" if d.get("purpose") == "move" else "new"
    if purpose == "move":   # schimbarea factorului 2FA: parola + codul de pe telefonul actual
        u = auth.get_users().get(s["user"]) or {}
        if not auth.verify_password(str(d.get("password", "")), u.get("password", "")):
            audit(s["user"], "2FA", "parolă greșită la mutarea 2FA", s["ip_now"], ok=False)
            raise HTTPException(403, "Parola este greșită.")
    _need_code(s, d, critical=True)
    return settings.totp_begin(purpose, s["user"] if purpose == "move" else str(d.get("username", "")).strip()[:32])


@app.post("/api/settings/users/create")
async def api_users_create(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        settings.user_create(str(d.get("token", "")), str(d.get("username", "")).strip(), str(d.get("password", "")), str(d.get("new_code", "")))
        audit(s["user"], "utilizator nou", str(d.get("username")), s["ip_now"])
        return {"ok": True}
    except settings.SettingsError as e:
        _err(e)


@app.post("/api/settings/users/delete")
async def api_users_delete(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        n = settings.user_delete(s["user"], str(d.get("username", "")))
        audit(s["user"], "utilizator șters", f"{d.get('username')} ({n} sesiuni închise)", s["ip_now"])
        return {"ok": True}
    except settings.SettingsError as e:
        _err(e)


@app.post("/api/settings/users/move")
async def api_users_move(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        settings.totp_move(s["user"], str(d.get("token", "")), str(d.get("new_code", "")))
        n = auth.revoke_sessions(s["user"], keep_token=s["token"])
        audit(s["user"], "2FA mutat pe alt telefon", f"{n} alte sesiuni închise", s["ip_now"])
        return {"ok": True}
    except settings.SettingsError as e:
        _err(e)


@app.get("/api/settings/access")
def api_access(s=Depends(require_user)):
    return {**settings.access(), "my_ip": s["ip_now"], "windows": IS_WINDOWS}


@app.post("/api/settings/access")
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


@app.get("/api/settings/public")
def api_public(s=Depends(require_user)):
    return publicaccess.status()


@app.post("/api/settings/public")
async def api_public_set(request: Request, s=Depends(require_user)):
    d = await _body(request)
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


@app.get("/api/settings/roots")
def api_roots_get(s=Depends(require_user)):
    return settings.roots_info()


@app.post("/api/settings/roots")
async def api_roots_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        r = settings.save_roots(d.get("roots"))
        audit(s["user"], "setări: dosare permise", ", ".join(r), s["ip_now"])
        return {"roots": r}
    except settings.SettingsError as e:
        _err(e)


@app.get("/api/settings/system")
def api_system(s=Depends(require_user)):
    return settings.system_info()


@app.post("/api/settings/restart")
def api_restart(s=Depends(require_user)):
    audit(s["user"], "repornire panou", "", s["ip_now"])
    runtime.request_restart(1.0)
    return {"ok": True}


@app.post("/api/settings/cert")
async def api_cert(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        settings.regenerate_cert()
        audit(s["user"], "certificat HTTPS regenerat", "", s["ip_now"])
        return {"ok": True}
    except settings.SettingsError as e:
        _err(e)


# ============================ BAZE DE DATE ============================
def _db(fn, *a, **k):
    try:
        return fn(*a, **k)
    except database.DBError as e:
        _err(e)


@app.get("/api/db/overview")
def api_db_overview(s=Depends(require_user)):
    return database.overview()


@app.post("/api/db/install")
async def api_db_install(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d)
    _db(database.install, str(d.get("data_dir", "")))
    audit(s["user"], "MariaDB: instalare pornită", str(d.get("data_dir") or "dosar implicit"), s["ip_now"])
    return {"ok": True}


@app.post("/api/db/root-password")
def api_db_rootpw(s=Depends(require_user)):
    pw = database.take_root_password()
    if pw:
        audit(s["user"], "MariaDB: parola root afișată", "", s["ip_now"])
    return {"password": pw}


@app.post("/api/db/adopt")
async def api_db_adopt(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d)
    _db(database.adopt, str(d.get("user", "root")), str(d.get("password", "")), int(d.get("port", 3306) or 3306))
    audit(s["user"], "MariaDB: conectat la instalarea existentă", "", s["ip_now"])
    return {"ok": True}


@app.post("/api/db/control")
async def api_db_control(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _db(database.control, str(d.get("action", "")))
    audit(s["user"], "MariaDB: serviciu", str(d.get("action")), s["ip_now"])
    return {"ok": True}


@app.post("/api/db/databases")
async def api_db_create(request: Request, s=Depends(require_user)):
    d = await _body(request)
    name = str(d.get("name", ""))
    _db(database.create_db, name, str(d.get("charset", "utf8mb4")))
    audit(s["user"], "MariaDB: bază creată", name, s["ip_now"])
    if d.get("user"):
        _db(database.create_user, str(d["user"]), str(d.get("password", "")), name, "all")
        audit(s["user"], "MariaDB: utilizator creat", f"{d['user']} (complet pe {name})", s["ip_now"])
    return {"ok": True}


@app.post("/api/db/databases/drop")
async def api_db_drop(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d)
    _db(database.drop_db, str(d.get("name", "")))
    audit(s["user"], "MariaDB: bază ștearsă", str(d.get("name")), s["ip_now"])
    return {"ok": True}


@app.get("/api/db/users")
def api_db_users(s=Depends(require_user)):
    return {"users": _db(database.users), "databases": _db(database.user_dbs), "levels": database.PRIV_NAMES}


@app.post("/api/db/users")
async def api_db_user_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a, u, h = str(d.get("action", "")), str(d.get("user", "")), str(d.get("host", "localhost"))
    if a == "create":
        _db(database.create_user, u, str(d.get("password", "")), d.get("db") or None, str(d.get("level", "ro")))
    elif a == "password":
        _db(database.set_password, u, h, str(d.get("password", "")))
    elif a == "grant":
        _db(database.grant, u, str(d.get("db", "")), str(d.get("level", "ro")), h)
    elif a == "revoke":
        _db(database.revoke, u, str(d.get("db", "")), h)
    elif a == "drop":
        _need_code(s, d)
        _db(database.drop_user, u, h)
    else:
        _err(Exception("Acțiune necunoscută"))
    audit(s["user"], f"MariaDB: utilizator {a}", f"{u}@{h} {d.get('db') or ''} {d.get('level') or ''}".strip(), s["ip_now"])
    return {"ok": True}


@app.get("/api/db/tables")
def api_db_tables(db: str, s=Depends(require_user)):
    return _db(database.tables, db)


@app.get("/api/db/browse")
def api_db_browse(db: str, table: str, page: int = 0, s=Depends(require_user)):
    return _db(database.browse, db, table, page)


@app.post("/api/db/query")
async def api_db_query(request: Request, s=Depends(require_user)):
    d = await _body(request)
    ro = d.get("read_only", True) is not False
    r = _db(database.query, d.get("db") or None, str(d.get("sql", "")), ro)
    if not ro:
        audit(s["user"], "MariaDB: SQL cu modificări", f"[{d.get('db') or '-'}] {str(d.get('sql', ''))[:300]}", s["ip_now"])
    return r


@app.get("/api/db/backup")
def api_db_backup(s=Depends(require_user)):
    return database.backup_status()


@app.post("/api/db/backup/config")
async def api_db_backup_cfg(request: Request, s=Depends(require_user)):
    d = await _body(request)
    b = _db(database.backup_cfg_save, d)
    audit(s["user"], "MariaDB: setări backup", f"{'activ' if b['enabled'] else 'oprit'} {b['time']} → {b['dest'] or 'implicit'}, păstrează {b['keep']}", s["ip_now"])
    return b


@app.post("/api/db/backup/run")
async def api_db_backup_run(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _db(database.run_backup, "manual", d.get("databases") or None)
    audit(s["user"], "MariaDB: backup manual", ", ".join(d.get("databases") or []) or "toate", s["ip_now"])
    return {"ok": True}


@app.post("/api/db/backup/restore")
async def api_db_restore(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d)
    _db(database.restore, str(d.get("file", "")), str(d.get("db", "")), bool(d.get("create")))
    audit(s["user"], "MariaDB: restaurare", f"{d.get('file')} → {d.get('db')}", s["ip_now"])
    return {"ok": True}


@app.get("/api/db/backup/download")
def api_db_backup_dl(name: str, s=Depends(require_user)):
    p = database.backup_dest() / Path(name).name
    if not p.exists() or not p.name.endswith(".sql.gz"):
        _err(Exception("Fișier inexistent"))
    audit(s["user"], "MariaDB: backup descărcat", p.name, s["ip_now"])
    return FileResponse(p, filename=p.name)


# ============================ ARK SERVER MANAGER ============================
@app.get("/api/ark/overview")
def api_ark(s=Depends(require_user)):
    stats = {p["pid"]: p for p in monitor.get_processes()}
    return ark.overview(stats)


@app.post("/api/ark/dir")
async def api_ark_dir(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        ark.set_dir(str(d.get("dir", "")))
    except ark.ArkError as e:
        _err(e)
    audit(s["user"], "ARK: dosarul managerului", str(d.get("dir")), s["ip_now"])
    return {"ok": True}


# ============================ eSURVEY AI HUB ============================
@app.get("/api/hub/overview")
async def api_hub(s=Depends(require_user)):
    return await run_in_threadpool(hub.overview)


@app.post("/api/hub/dir")
async def api_hub_dir(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        hub.set_dir(str(d.get("dir", "")))
    except hub.HubError as e:
        _err(e)
    audit(s["user"], "AI Hub: dosarul aplicației", str(d.get("dir")), s["ip_now"])
    return {"ok": True}


# ============================ WINDOWS UPDATE ============================
def _wu(fn, *a, **k):
    try:
        return fn(*a, **k)
    except winupdate.WUError as e:
        _err(e)


# ============================ ALERTE ============================
@app.get("/api/alerts")
def api_alerts(s=Depends(require_user)):
    return {**alerts.public_cfg(), "history": alerts.history()}


@app.post("/api/alerts")
async def api_alerts_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if alerts.needs_code(d) and not _code_ok(s, d):
        _err(Exception("Cod 2FA greșit."))
    try:
        return alerts.save(d, s["user"])
    except alerts.AlertError as e:
        _err(e)


@app.post("/api/alerts/test")
async def api_alerts_test(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        return await run_in_threadpool(alerts.test, str(d.get("channel", "")))
    except alerts.AlertError as e:
        _err(e)


# ============================ iDRAC ============================
@app.get("/api/idrac")
def api_idrac(s=Depends(require_user)):
    return {"config": idrac.public_cfg(), **idrac.status()}


@app.get("/api/idrac/summary")
def api_idrac_summary(refresh: int = 0, s=Depends(require_user)):
    try:
        return idrac.summary(bool(refresh))
    except idrac.IdracError as e:
        _err(e)


@app.get("/api/idrac/storage")
def api_idrac_storage(refresh: int = 0, s=Depends(require_user)):
    try:
        return idrac.storage(bool(refresh))
    except idrac.IdracError as e:
        _err(e)


@app.get("/api/idrac/sel")
def api_idrac_sel(refresh: int = 0, s=Depends(require_user)):
    try:
        return idrac.sel(bool(refresh))
    except idrac.IdracError as e:
        _err(e)


@app.post("/api/idrac/config")
async def api_idrac_config(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if not _code_ok(s, d):
        _err(Exception("Cod 2FA greșit."))
    try:
        return await run_in_threadpool(idrac.save, d, s["user"])
    except idrac.IdracError as e:
        _err(e)


@app.post("/api/idrac/accept-cert")
async def api_idrac_cert(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if not _code_ok(s, d):
        _err(Exception("Cod 2FA greșit."))
    try:
        return await run_in_threadpool(idrac.accept_new_cert, s["user"])
    except idrac.IdracError as e:
        _err(e)



# ============================ FIREWALL: expunere și blocare pe țări ============================
@app.get("/api/firewall/exposure")
def api_fw_exposure(force: bool = False, s=Depends(require_user)):
    try:
        raw = security._raw(force)
    except (winops.WinOpsError, security.SecurityError) as e:
        _err(e)
    items = security.exposure(raw)
    for it in items:
        it["country_note"] = None
    return {"items": items, "rdp_port": raw.get("rdpPort"), "protected": winops.protected_rules(), "time": time.time()}


@app.post("/api/firewall/rule/restrict")
async def api_fw_restrict(request: Request, s=Depends(require_user)):
    d = await _body(request)
    name = str(d.get("name", ""))
    if not security._is_private(s["ip_now"]):
        _err(Exception("Ești conectat din afara rețelei locale — fă această schimbare din birou, ca să nu-ți tai singur accesul."))
    try:
        winops.firewall_rule_restrict(name)
    except winops.WinOpsError as e:
        _err(e)
    security._cache.pop("raw", None)
    audit(s["user"], "firewall: regulă restrânsă la rețeaua locală", str(d.get("display") or name), s["ip_now"])
    return {"ok": True}


@app.get("/api/firewall/geo")
def api_geo(s=Depends(require_user)):
    st = geoblock.status()
    st["you"] = {"ip": s["ip_now"], "country": geoip.country(s["ip_now"]) if geoip.available() else None}
    st["countries"] = geoip.countries() if geoip.available() else {}
    return st


@app.post("/api/firewall/geo/download")
async def api_geo_download(s=Depends(require_user)):
    try:
        await run_in_threadpool(geoip.download)
    except geoip.GeoError as e:
        _err(e)
    return geoblock.status()


@app.post("/api/firewall/geo")
async def api_geo_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if not _code_ok(s, d):
        _err(Exception("Cod 2FA greșit."))
    try:
        return await run_in_threadpool(geoblock.save, d, s["user"], s["ip_now"])
    except (geoblock.GeoBlockError, geoip.GeoError) as e:
        _err(e)


# ============================ TEST MEMORIE ============================
@app.get("/api/memtest")
def api_memtest(s=Depends(require_user)):
    return memtest.status()


@app.get("/api/memtest/ecc")
def api_memtest_ecc(days: int = 30, s=Depends(require_user)):
    try:
        return memtest.ecc_and_diag(days)
    except winops.WinOpsError as e:
        _err(e)


@app.post("/api/memtest")
async def api_memtest_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a = d.get("action")
    try:
        if a == "start":
            return memtest.start(int(d.get("gb", 0)), int(d.get("passes", 1)), s["user"])
        if a == "stop":
            memtest.stop(s["user"])
        elif a == "schedule_full":
            _need_code(s, d)
            memtest.schedule_full(s["user"])
        elif a == "cancel_full":
            memtest.cancel_full(s["user"])
        else:
            _err(Exception("Acțiune necunoscută."))
    except (memtest.MemTestError, winops.WinOpsError) as e:
        _err(e)
    return memtest.status()


# ============================ SARCINI PROGRAMATE / CONTURI WINDOWS / COPII DE UMBRĂ ============================
def _wa(fn, *a):
    try:
        return fn(*a)
    except winops.WinOpsError as e:
        _err(e)


@app.get("/api/tasks")
def api_tasks(all: bool = False, s=Depends(require_user)):
    return _wa(winadmin.tasks, all)


@app.post("/api/tasks/action")
async def api_tasks_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    await run_in_threadpool(_wa, winadmin.task_action, str(d.get("path", "")), str(d.get("name", "")), str(d.get("action", "")))
    audit(s["user"], f"sarcină programată: {d.get('action')}", f"{d.get('path', '')}{d.get('name', '')}", s["ip_now"])
    return {"ok": True}


@app.get("/api/winusers")
def api_winusers(s=Depends(require_user)):
    return _wa(winadmin.users)


@app.post("/api/winusers")
async def api_winusers_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    msg = await run_in_threadpool(_wa, winadmin.user_action, d, s["user"])
    audit(s["user"], "conturi Windows", msg, s["ip_now"])
    return {"ok": True, "message": msg}


@app.get("/api/vss")
def api_vss(s=Depends(require_user)):
    return _wa(winadmin.vss)


@app.get("/api/vss/browse")
def api_vss_browse(id: str, path: str = "", s=Depends(require_user)):
    return _wa(winadmin.vss_browse, id, path)


@app.post("/api/vss")
async def api_vss_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a = d.get("action")
    if a == "create":
        await run_in_threadpool(_wa, winadmin.vss_create, str(d.get("volume", "")))
        audit(s["user"], "copie de umbră creată", str(d.get("volume")), s["ip_now"])
    elif a == "delete":
        _need_code(s, d)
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
@app.get("/api/shares")
def api_shares(s=Depends(require_user)):
    return _wa(shares.overview)


@app.get("/api/shares/sessions")
def api_shares_sessions(s=Depends(require_user)):
    return _wa(shares.sessions)


@app.post("/api/shares")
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
@app.get("/api/disks")
def api_disks(s=Depends(require_user)):
    return _wa(disks.overview)


@app.get("/api/disks/size")
def api_disks_size(disk: int, part: int, s=Depends(require_user)):
    return _wa(disks.supported_size, disk, part)


@app.post("/api/disks")
async def api_disks_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if d.get("action") not in ("rescan", "label"):
        _need_code(s, d)
    msg = await run_in_threadpool(_wa, disks.action, d)
    audit(s["user"], "discuri", msg, s["ip_now"])
    return {"ok": True, "message": msg}


# ============================ REȚEA ============================
@app.get("/api/net/adapters")
def api_net_adapters(s=Depends(require_user)):
    return _wa(network.adapters)


@app.post("/api/net/adapters")
async def api_net_adapters_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a = d.get("action")
    if a == "dns":
        _need_code(s, d)
        msg = await run_in_threadpool(_wa, network.set_dns, str(d.get("name", "")), list(d.get("servers") or []))
    elif a in ("enable", "disable"):
        _need_code(s, d)
        msg = await run_in_threadpool(_wa, network.set_enabled, str(d.get("name", "")), a == "enable")
    elif a == "flushdns":
        msg = await run_in_threadpool(_wa, network.flush_dns)
    else:
        _err(Exception("Acțiune necunoscută."))
    audit(s["user"], "rețea", msg, s["ip_now"])
    return {"ok": True, "message": msg}


@app.post("/api/net/diag")
async def api_net_diag(request: Request, s=Depends(require_user)):
    d = await _body(request)
    t, host = d.get("tool"), str(d.get("host", ""))
    if t == "ping":
        return await run_in_threadpool(_wa, network.ping, host, int(d.get("count") or 4))
    if t == "trace":
        return await run_in_threadpool(_wa, network.traceroute, host, int(d.get("max") or 30), _cc)
    if t == "port":
        return await run_in_threadpool(_wa, network.port, host, int(d.get("port") or 0))
    if t == "dns":
        return await run_in_threadpool(_wa, network.dns, host, str(d.get("type") or "A"), str(d.get("server") or ""))
    _err(Exception("Unealtă necunoscută."))


@app.get("/api/net/speed")
def api_net_speed(s=Depends(require_user)):
    return network.speed_status()


@app.post("/api/net/speed")
def api_net_speed_start(s=Depends(require_user)):
    r = _wa(network.speed_start, s["user"])
    audit(s["user"], "rețea", "test de viteză pornit", s["ip_now"])
    return r


# ============================ ALIMENTARE (repornire / oprire) ============================
@app.get("/api/power")
def api_power(s=Depends(require_user)):
    return power.status()


@app.post("/api/power")
async def api_power_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if d.get("action") == "cancel":
        await run_in_threadpool(_wa, power.cancel, s["user"])
        audit(s["user"], "alimentare", "repornire/oprire programată anulată", s["ip_now"])
        return {"ok": True}
    _need_code(s, d)
    if d.get("action") == "shutdown" and str(d.get("confirm", "")).strip().upper() != socket.gethostname().upper():
        _err(Exception("Pentru oprire scrie numele serverului exact."))
    p = await run_in_threadpool(_wa, power.schedule, str(d.get("action")), str(d.get("when")), int(d.get("minutes") or 0),
                                str(d.get("at") or ""), str(d.get("reason") or ""), s["user"])
    audit(s["user"], "alimentare", f"{'repornire' if p['action'] == 'restart' else 'oprire'} la {p['at']} ({p['reason']})", s["ip_now"])
    return {"ok": True, "pending": p}


# ============================ PLACĂ VIDEO ============================
@app.get("/api/gpu")
def api_gpu(s=Depends(require_user)):
    return gpu.status()


# ============================ AI (Ollama) ============================
def _ai(fn, *a):
    try:
        return fn(*a)
    except (RuntimeError, winops.WinOpsError) as e:
        _err(e)


@app.get("/api/ai")
def api_ai(s=Depends(require_user)):
    return {**_ai(ai.status), "cfg": ai.public_cfg()}


@app.post("/api/ai")
async def api_ai_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a = d.get("action")
    if a == "install":
        _need_code(s, d)
        r = _ai(ai.install, s["user"])
        audit(s["user"], "AI", "instalare/actualizare Ollama", s["ip_now"])
        return r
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


@app.get("/api/ai/log/download")
def api_ai_log_download(s=Depends(require_user)):
    p = ai.AI_DIR / "ollama.log"
    if not p.exists():
        _err(Exception("Jurnalul nu există încă (Ollama nu a pornit niciodată din panou)."), 404)
    audit(s["user"], "AI", "jurnal Ollama descărcat", s["ip_now"])
    from datetime import datetime as _dt
    return FileResponse(p, filename=f"ollama-{socket.gethostname()}-{_dt.now():%Y%m%d-%H%M}.log", media_type="text/plain")


@app.get("/api/ai/log")
def api_ai_log(lines: int = 300, s=Depends(require_user)):
    return {"text": ai.log_tail(lines)}


@app.get("/api/ai/models")
def api_ai_models(s=Depends(require_user)):
    return _ai(ai.models)


@app.get("/api/ai/library")
def api_ai_library(q: str = "", cap: str = "", sort: str = "", s=Depends(require_user)):
    return _ai(ai.library, q, cap, sort)


@app.get("/api/ai/library/tags")
def api_ai_library_tags(name: str, s=Depends(require_user)):
    return _ai(ai.library_tags, name)


@app.get("/api/ai/models/show")
def api_ai_model_show(name: str, s=Depends(require_user)):
    return _ai(ai.show, name)


@app.post("/api/ai/models")
async def api_ai_models_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a, name = d.get("action"), str(d.get("name", ""))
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


@app.post("/api/ai/chat")
async def api_ai_chat(request: Request, s=Depends(require_user)):
    d = await _body(request)
    model = _ai(ai.check_name, str(d.get("model", "")))
    raw = [m for m in (d.get("messages") or [])[-100:] if m.get("role") in ("user", "assistant", "system")]
    msgs = [{"role": m["role"], "content": str(m.get("content", ""))} for m in raw]
    if not msgs:
        _err(Exception("Mesaj gol."))
    # imaginile: doar ale utilizatorului, după id; trimitem doar ultimele 6 ca să nu umplem contextul
    budget = 6
    for i in range(len(raw) - 1, -1, -1):
        hs = [h for h in (raw[i].get("images") or []) if isinstance(h, str)][:10] if raw[i]["role"] == "user" else []
        if hs and budget > 0:
            hs = hs[:budget]
            budget -= len(hs)
            msgs[i]["images"] = [_ai(ai.image_b64, s["user"], h) for h in hs]
    first = None
    if d.get("docs"):
        q = next((m["content"] for m in reversed(msgs) if m["role"] == "user"), "")
        src = await run_in_threadpool(_ai, airag.search, str(d["docs"]), q, int(d.get("k") or 6))
        msgs = [{"role": "system", "content": airag.context_prompt(src)}] + msgs
        first = {"sources": [{k: x.get(k) for k in ("name", "file", "page", "article", "score", "text")} for x in src]}
    # contextul: cel din setări, dar cel puțin 16K când răspunde din documente (fragmentele ocupă mult)
    num_ctx = int(ai.cfg().get("context") or 8192)
    if d.get("docs"):
        num_ctx = max(num_ctx, 16384)
    msgs, dropped = ai.fit_history(msgs, num_ctx, reserve=6000 if d.get("think") else 3000)
    if dropped:
        first = {**(first or {}), "trimmed": dropped}
    body = {"model": model, "messages": msgs, "stream": True, "keep_alive": ai.cfg()["keep_alive"]}
    opts = {"num_ctx": num_ctx}
    if d.get("temperature") is not None:
        opts["temperature"] = max(0.0, min(2.0, float(d["temperature"])))
    body["options"] = opts
    if d.get("think") is not None:
        body["think"] = bool(d["think"])
    return StreamingResponse(ai.chat_stream(body, first), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.post("/api/ai/chat/image")
async def api_ai_chat_image(file: UploadFile = File(...), s=Depends(require_user)):
    data = await file.read(ai.MAX_IMG + 1)
    return {"id": _ai(ai.image_save, s["user"], data)}


@app.get("/api/ai/chat/image/{h}")
def api_ai_chat_image_get(h: str, s=Depends(require_user)):
    p = _ai(ai.image_path, s["user"], h)
    return FileResponse(p, media_type="image/png" if p.suffix == ".png" else "image/jpeg",
                        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


@app.get("/api/ai/chats")
def api_ai_chats(s=Depends(require_user)):
    return ai.chats(s["user"])


@app.post("/api/ai/chats")
async def api_ai_chats_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if d.get("action") == "delete":
        ai.delete_chat(s["user"], str(d.get("id", "")))
        return {"ok": True}
    return ai.save_chat(s["user"], d.get("chat") or {})


@app.post("/api/ai/keys")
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


@app.get("/api/ai/docs")
def api_ai_docs(s=Depends(require_user)):
    return airag.collections()


@app.get("/api/ai/docs/files")
def api_ai_docs_files(id: str, folder: int = 0, path: str = "", s=Depends(require_user)):
    return _ai(airag.list_files, id, folder, path)


@app.post("/api/ai/docs/upload")
async def api_ai_docs_upload(request: Request, id: str = Form(...), folder: int = Form(0), path: str = Form(""),
                             file: UploadFile = File(...), s=Depends(require_user)):
    target = await run_in_threadpool(_ai, airag.upload, id, folder, path, file.filename or "fisier", file.file)
    audit(s["user"], "AI: încărcare document", target, s["ip_now"])
    return {"ok": True, "path": target}


@app.post("/api/ai/docs")
async def api_ai_docs_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a, cid = d.get("action"), str(d.get("id", ""))
    if a == "create":
        m = _ai(airag.create, str(d.get("name", "")), list(d.get("folders") or []))
        audit(s["user"], "AI", f"colecție de documente: {m['name']}", s["ip_now"])
        _ai(airag.index, m["id"])
        return {"ok": True, "id": m["id"]}
    if a == "update":
        _ai(airag.update, cid, d.get("name"), d.get("folders"))
    elif a == "index":
        _ai(airag.index, cid, bool(d.get("full")))
    elif a == "cancel":
        airag.cancel(cid)
    elif a == "delete":
        _ai(airag.delete, cid, bool(d.get("with_files")))
        audit(s["user"], "AI", f"colecție ștearsă: {cid}" + (" (cu fișierele)" if d.get("with_files") else ""), s["ip_now"])
    elif a == "mkdir":
        p_ = _ai(airag.make_dir, cid, int(d.get("folder") or 0), str(d.get("path", "")), str(d.get("name", "")))
        audit(s["user"], "AI", f"dosar nou: {p_}", s["ip_now"])
    elif a == "rm":
        p_ = _ai(airag.delete_path, cid, int(d.get("folder") or 0), str(d.get("path", "")))
        audit(s["user"], "AI", f"șters din colecție: {p_}", s["ip_now"])
    elif a == "skipped":
        return _ai(airag.skipped_files, cid)
    elif a == "search":
        return await run_in_threadpool(_ai, airag.search, cid, str(d.get("q", "")), 8, bool(d.get("include_old")))
    elif a == "old":
        p_ = str(d.get("path", ""))
        _ai(airag.set_old, cid, int(d.get("folder") or 0), p_, bool(d.get("old")))
        audit(s["user"], "AI", f"{'versiune veche' if d.get('old') else 'versiune curentă'}: {p_}", s["ip_now"])
    elif a == "auto":
        _ai(airag.set_auto, cid, bool(d.get("on")))
    else:
        _err(Exception("Acțiune necunoscută."))
    return {"ok": True}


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


@app.api_route("/ai/v1/{path:path}", methods=["GET", "POST"])
async def ai_lan_v1(path: str, request: Request):
    return await _ai_lan(request, "v1", path)


@app.api_route("/ai/api/{path:path}", methods=["GET", "POST"])
async def ai_lan_native(path: str, request: Request):
    return await _ai_lan(request, "native", path)


@app.get("/api/hardware")
def api_hardware(refresh: int = 0, s=Depends(require_user)):
    try:
        return hardware.info(bool(refresh))
    except winops.WinOpsError as e:
        _err(e)


@app.get("/api/winupdate/status")
def api_wu_status(s=Depends(require_user)):
    return winupdate.status()


@app.get("/api/winupdate/count")
def api_wu_count(s=Depends(require_user)):
    return {"count": winupdate.count_available()}


@app.post("/api/winupdate/check")
def api_wu_check(s=Depends(require_user)):
    _wu(winupdate.check)
    audit(s["user"], "Windows Update: verificare", "", s["ip_now"])
    return {"ok": True}


@app.post("/api/winupdate/install")
async def api_wu_install(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d)
    ids = "*" if d.get("all") else [str(x) for x in d.get("ids", [])]
    _wu(winupdate.install, ids, s["user"], bool(d.get("reboot_after")))
    audit(s["user"], "Windows Update: instalare pornită", "toate" if ids == "*" else f"{len(ids)} actualizări", s["ip_now"])
    return {"ok": True}


@app.post("/api/winupdate/hide")
async def api_wu_hide(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _wu(winupdate.hide, str(d.get("id", "")))
    audit(s["user"], "Windows Update: actualizare ascunsă", str(d.get("title", d.get("id"))), s["ip_now"])
    return {"ok": True}


@app.get("/api/winupdate/history")
def api_wu_history(s=Depends(require_user)):
    return _wu(winupdate.history)


@app.post("/api/winupdate/reboot")
async def api_wu_reboot(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if d.get("cancel"):
        _wu(winupdate.cancel_reboot)
        audit(s["user"], "repornire server anulată", "", s["ip_now"])
        return {"ok": True, "reboot_at": None}
    _need_code(s, d)
    at = _wu(winupdate.reboot_at, str(d["at"]), s["user"]) if d.get("at") else _wu(winupdate.schedule_reboot, int(d.get("minutes", 1)), s["user"])
    return {"ok": True, "reboot_at": at}


@app.post("/api/winupdate/config")
async def api_wu_cfg(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if d.get("auto_install"):
        _need_code(s, d)
    c = _wu(winupdate.save_cfg, d)
    audit(s["user"], "Windows Update: setări", f"verificare {'zilnic ' + c['check_time'] if c['auto_check'] else 'oprită'}; "
          f"instalare automată {'da' if c['auto_install'] else 'nu'}", s["ip_now"])
    return c


# ============================ ACTUALIZĂRI ============================
@app.get("/api/update/status")
def api_upd_status(s=Depends(require_user)):
    return updater.status()


@app.post("/api/update/check")
def api_upd_check(s=Depends(require_user)):
    return updater.check(force=True)


@app.post("/api/update/source")
async def api_upd_source(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        c = updater.save_cfg(d)
        audit(s["user"], "actualizări: sursă", f"{c['repo']} ({c['branch']}), token {'setat' if c['has_token'] else 'lipsă'}", s["ip_now"])
        return c
    except updater.UpdateError as e:
        _err(e)


@app.post("/api/update/github")
async def api_upd_github(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        data = updater.download_github()
        r = updater.apply(data, "GitHub", s["user"])
        audit(s["user"], "actualizare pornită", f"GitHub → {r['version']}", s["ip_now"])
        return r
    except updater.UpdateError as e:
        audit(s["user"], "actualizare", str(e), s["ip_now"], ok=False)
        _err(e)


@app.post("/api/update/upload")
async def api_upd_upload(request: Request, code: str = Form(...), file: UploadFile = File(...), s=Depends(require_user)):
    _need_code(s, {"code": code}, critical=True)
    data = await file.read()
    try:
        r = updater.apply(data, f"arhivă {file.filename}", s["user"])
        audit(s["user"], "actualizare pornită", f"arhivă {file.filename} → {r['version']}", s["ip_now"])
        return r
    except updater.UpdateError as e:
        audit(s["user"], "actualizare", str(e), s["ip_now"], ok=False)
        _err(e)


@app.post("/api/update/rollback")
async def api_upd_rollback(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        updater.rollback(str(d.get("name", "")), s["user"])
        audit(s["user"], "revenire la versiunea anterioară", str(d.get("name")), s["ip_now"])
        return {"ok": True}
    except updater.UpdateError as e:
        _err(e)


# ============================ SECURITATE ============================
@app.get("/api/security/checks")
def api_sec_checks(force: bool = False, s=Depends(require_user)):
    try:
        return security.checks(force)
    except (security.SecurityError, winops.WinOpsError) as e:
        _err(e)


@app.post("/api/security/fix")
async def api_sec_fix(request: Request, s=Depends(require_user)):
    d = await _body(request)
    fid = str(d.get("fix", ""))
    try:
        security.apply_fix(fid, s["ip_now"])
        audit(s["user"], "securitate: reparație", security.FIXES.get(fid, ("", fid))[1], s["ip_now"])
        return {"ok": True}
    except security.SecurityError as e:
        audit(s["user"], "securitate: reparație", f"{fid}: {e}", s["ip_now"], ok=False)
        _err(e)


@app.get("/api/security/autoblock")
def api_ab(s=Depends(require_user)):
    d = security.ab_overview()
    for x in d.get("blocked", []):
        x["cc"] = _cc(x["ip"])
    for x in d.get("history", []):
        x["cc"] = _cc(x.get("ip", ""))
    for x in d.get("status", {}).get("watching", []):
        x["cc"] = _cc(x["ip"])
    return d


@app.post("/api/security/autoblock")
async def api_ab_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        c = security.ab_save_cfg(d)
        audit(s["user"], "blocare automată: setări", f"{'activă' if c['enabled'] else 'oprită'}, prag {c['threshold']}/{c['window_minutes']} min, {c['block_hours']} h", s["ip_now"])
        return c
    except security.SecurityError as e:
        _err(e)


@app.post("/api/security/unblock")
async def api_unblock(request: Request, s=Depends(require_user)):
    d = await _body(request)
    ip = str(d.get("ip", ""))
    security.unblock(ip, by=s["user"], why="deblocat manual")
    audit(s["user"], "deblocare IP", ip, s["ip_now"])
    return {"ok": True}


# ============================ TRAFIC & ACCES ============================
def _cc(ip: str) -> str:
    try:
        return (geoip.country(ip) or "") if geoip.available() else ""
    except Exception:
        return ""


def _top_cc(ips) -> list:
    from collections import Counter
    c = Counter()
    for ip, n in ips:
        c[_cc(ip) or "?"] += n
    return [{"cc": k, "count": v} for k, v in c.most_common(10)]


@app.get("/api/network")
def api_network(s=Depends(require_user)):
    d = {"nics": monitor.get_nics(), **connections()}
    for r in d.get("established", []):
        r["cc"] = _cc(r.get("remote_ip", "")) if r.get("external") else ""
    d["geo"] = geoip.available()
    return d


@app.get("/api/perf/history")
def api_perf_history(days: int = 1, s=Depends(require_user)):
    return perflog.history(days)


@app.get("/api/traffic/daily")
def api_traffic_daily(days: int = 30, s=Depends(require_user)):
    return {"days": trafficlog.daily(max(1, min(days, 120)))}


@app.get("/api/access/logons")
def api_logons(hours: int = 24, s=Depends(require_user)):
    try:
        d = dict(winops.logon_events(hours))
    except winops.WinOpsError as e:
        _err(e)
    d["top_failed_ips"] = [dict(x, cc=_cc(x.get("ip", ""))) for x in d.get("top_failed_ips", [])]
    d["failed_countries"] = _top_cc((x["ip"], x["count"]) for x in d["top_failed_ips"])
    d["events"] = [dict(e, cc=_cc(e.get("ip", "") or "")) for e in d.get("events", [])]
    return d


@app.get("/api/access/blocked")
def api_blocked(s=Depends(require_user)):
    try:
        d = dict(winops.firewall_blocked())
    except winops.WinOpsError as e:
        _err(e)
    d["top_ips"] = [dict(x, cc=_cc(x["ip"])) for x in d.get("top_ips", [])]
    d["recent"] = [dict(x, cc=_cc(x.get("src", ""))) for x in d.get("recent", [])]
    from collections import Counter
    d["countries"] = [{"cc": k, "count": v} for k, v in Counter((x["cc"] or "?") for x in d["recent"] if x.get("dir") == "RECEIVE").most_common(10)]
    return d


@app.get("/api/security/attacks")
def api_attacks(days: int = 30, s=Depends(require_user)):
    return security.attack_stats(max(1, min(days, 365)))


@app.get("/api/audit")
def api_audit(s=Depends(require_user)):
    return read_audit()


# ============================ FIȘIERE ============================
@app.get("/api/files/roots")
def api_roots(s=Depends(require_user)):
    return files.roots()


@app.get("/api/files/list")
def api_list(path: str, s=Depends(require_user)):
    try:
        return files.list_dir(path)
    except files.FileError as e:
        _err(e)


@app.get("/api/files/download")
def api_download(path: str, s=Depends(require_user)):
    try:
        p = files.safe_path(path)
    except files.FileError as e:
        _err(e)
    if not p.is_file():
        _err(Exception("Nu este un fișier."))
    audit(s["user"], "descărcare", str(p), s["ip_now"])
    return FileResponse(p, filename=p.name)


@app.post("/api/files/upload")
async def api_upload(request: Request, folder: str = Form(...), file: UploadFile = File(...), s=Depends(require_user)):
    try:
        target = files.upload_target(folder, file.filename or "fisier")
        need = int(request.headers.get("content-length") or 0)
        if need and shutil.disk_usage(target.parent).free < need + 512 * 1024 * 1024:
            raise files.FileError("Nu e destul spațiu liber pe disc pentru acest fișier.")
        with open(target, "wb") as f:
            shutil.copyfileobj(file.file, f, length=1024 * 1024)
        audit(s["user"], "încărcare", str(target), s["ip_now"])
        return {"ok": True, "path": str(target)}
    except (files.FileError, OSError) as e:
        _err(e)


@app.post("/api/files/mkdir")
async def api_mkdir(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        p = files.make_dir(str(d["folder"]), str(d["name"]))
        audit(s["user"], "dosar nou", str(p), s["ip_now"])
        return {"ok": True}
    except (files.FileError, OSError) as e:
        _err(e)


@app.post("/api/files/rename")
async def api_rename(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        p = files.rename(str(d["path"]), str(d["name"]))
        audit(s["user"], "redenumire", f"{d['path']} → {p}", s["ip_now"])
        return {"ok": True}
    except (files.FileError, OSError) as e:
        _err(e)


@app.post("/api/files/delete")
async def api_delete(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        files.delete(str(d["path"]))
        audit(s["user"], "ștergere", str(d["path"]), s["ip_now"])
        return {"ok": True}
    except (files.FileError, OSError) as e:
        _err(e)


@app.get("/api/files/text")
def api_read_text(path: str, s=Depends(require_user)):
    try:
        return files.read_text(path)
    except (files.FileError, OSError) as e:
        _err(e)


@app.post("/api/files/text")
async def api_write_text(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        mtime = files.write_text(str(d["path"]), str(d["text"]), str(d.get("encoding", "utf-8")), bool(d.get("bom")),
                                 d.get("modified"))
        audit(s["user"], "fișier editat", str(d["path"]), s["ip_now"])
        return {"ok": True, "modified": mtime}
    except (files.FileError, OSError) as e:
        _err(e)


# ============================ SITE WEB ============================
@app.post("/public/oferta")
async def public_offer(request: Request):
    # accesibil doar prin serverul web local (Caddy), care trimite IP-ul real în X-Forwarded-For
    if not request.client or request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(404, "Not Found")
    ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() or "?"
    try:
        d = await _body(request)
        if not isinstance(d, dict):
            raise ValueError
    except Exception:
        raise HTTPException(400, "Cerere invalidă.")
    try:
        website.add_offer(ip, d)
    except website.SiteError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.get("/api/site/overview")
def api_site_overview(s=Depends(require_user)):
    return website.overview()


@app.get("/api/site/health")
def api_site_health(s=Depends(require_user)):
    return {"cert": website.cert_info(), "dns": website.dns_check()}


@app.get("/api/site/stats")
def api_site_stats(days: int = 30, s=Depends(require_user)):
    return website.stats(max(1, min(days, 365)))


@app.post("/api/site/control")
async def api_site_control(request: Request, s=Depends(require_user)):
    d = await _body(request)
    action = str(d.get("action", ""))
    try:
        if action == "stop" and CONFIG.get("public", {}).get("active"):
            # cu adresa publică activă, panoul ascultă doar intern, iar Caddy îl publică pe portul public:
            # oprirea lui ar tăia accesul la panou (inclusiv la butonul de pornire)
            raise website.SiteError("Serverul web publică și panoul pe adresa publică; oprirea lui ar face panoul "
                                    "inaccesibil. Dezactivează întâi adresa publică din Setări → Acces, sau "
                                    "oprește doar site-ul (Site web → Setări → „Site activ”).")
        website.control(action)
        audit(s["user"], "site web", action, s["ip_now"])
        return {"ok": True}
    except website.SiteError as e:
        audit(s["user"], "site web", f"{action}: {e}", s["ip_now"], ok=False)
        _err(e)


@app.post("/api/site/settings")
async def api_site_settings(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        website.save_settings(d)
        audit(s["user"], "site web: setări", f"{d.get('domain')} {d.get('aliases')}", s["ip_now"])
        return {"ok": True}
    except website.SiteError as e:
        _err(e)


@app.get("/api/site/caddyfile")
def api_caddyfile(s=Depends(require_user)):
    return {"text": website.caddyfile()}


@app.get("/api/site/versions")
def api_site_versions(s=Depends(require_user)):
    return website.versions()


@app.post("/api/site/deploy")
async def api_site_deploy(request: Request, file: UploadFile = File(...), s=Depends(require_user)):
    data = await file.read()
    try:
        r = website.deploy(data)
        audit(s["user"], "site web: versiune nouă publicată", f"{file.filename} ({r['files']} fișiere)", s["ip_now"])
        return r
    except website.SiteError as e:
        _err(e)


@app.post("/api/site/restore")
async def api_site_restore(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        r = website.restore(str(d.get("name", "")))
        audit(s["user"], "site web: versiune restaurată", str(d.get("name")), s["ip_now"])
        return r
    except website.SiteError as e:
        _err(e)


@app.get("/api/site/offers")
def api_offers(s=Depends(require_user)):
    return website.list_offers()


@app.post("/api/site/offers/{oid}/{action}")
def api_offer_action(oid: str, action: str, s=Depends(require_user)):
    if action not in ("read", "unread", "delete"):
        _err(Exception("Acțiune necunoscută"))
    website.update_offer(oid, action)
    if action == "delete":
        audit(s["user"], "site web: cerere ștearsă", oid, s["ip_now"])
    return {"ok": True}


# ============================ BACKUP ============================
@app.get("/api/backup/jobs")
def api_jobs(s=Depends(require_user)):
    return {"jobs": backups.jobs(), "history": backups.history()}


@app.post("/api/backup/job")
async def api_save_job(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        job = backups.save_job(d)
        audit(s["user"], "backup: job salvat", f"{job['name']}: {job['source']} → {job['dest']}", s["ip_now"])
        return job
    except (BackupError, ValueError) as e:
        _err(e)


@app.post("/api/backup/job/{job_id}/delete")
def api_del_job(job_id: str, s=Depends(require_user)):
    backups.delete_job(job_id)
    audit(s["user"], "backup: job șters", job_id, s["ip_now"])
    return {"ok": True}


@app.post("/api/backup/job/{job_id}/run")
def api_run_job(job_id: str, s=Depends(require_user)):
    try:
        backups.run_async(job_id)
        audit(s["user"], "backup: rulare manuală", job_id, s["ip_now"])
        return {"ok": True}
    except BackupError as e:
        _err(e)


# ============================ PORNIRE ============================
def run():
    """Pornește serverul web; dacă din Setări se cere repornirea, îl pornește din nou (cu noul port/certificat)."""
    import faulthandler
    import uvicorn
    from . import runtime
    # dacă procesul cade din cauza unei erori grave (în afara Python), cauza ajunge în data/crash.log
    _fh = open(resolve_path("data/crash.log"), "a", encoding="utf-8")
    faulthandler.enable(file=_fh, all_threads=True)
    while True:
        cfg = load_config()
        CONFIG.update(cfg)
        publicaccess.preflight()      # adresă publică activă, dar portul intern e ocupat → revenim înainte de pornire
        kwargs = {"host": CONFIG["host"], "port": CONFIG["port"], "log_level": "warning", "proxy_headers": False,
                  "timeout_graceful_shutdown": 3}
        if CONFIG["tls"]:
            cert, key = resolve_path(CONFIG["cert_file"]), resolve_path(CONFIG["key_file"])
            if not (cert.exists() and key.exists()):
                raise SystemExit("Lipsește certificatul TLS. Rulează: python configurare.py")
            kwargs.update(ssl_certfile=str(cert), ssl_keyfile=str(key))
        scheme = "https" if CONFIG["tls"] else "http"
        print(f"Server Manager pornit pe {scheme}://{CONFIG['host']}:{CONFIG['port']}")
        runtime.restart_requested = False
        runtime.server = uvicorn.Server(uvicorn.Config(app, **kwargs))
        try:
            runtime.server.run()
        except SystemExit:
            # serverul web nu a putut ocupa portul; dacă e din cauza adresei publice, revenim la varianta anterioară
            if CONFIG.get("public", {}).get("active"):
                publicaccess.revert_config(f"Panoul nu a putut porni pe portul intern {CONFIG['port']}.")
                time.sleep(2)
                continue
            raise
        if not runtime.restart_requested:
            break
        if runtime.full_restart:
            sys.stdout.flush()
            os._exit(3)               # supraveghetorul pornește imediat un proces nou (fără să mai aștepte fire rămase)
        time.sleep(1)


if __name__ == "__main__":
    run()
