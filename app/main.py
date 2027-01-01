"""Server Manager — panou web pentru administrarea unui server Windows."""
import os
import sys
import threading
import time
from contextlib import asynccontextmanager

# Conexiunile HTTPS de ieșire (descărcări, actualizări) verifică certificatele prin Windows — vezi netssl.py.
from . import netssl  # noqa: E402

netssl.install()

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import (accessguard, ai, alerts, arkpublic, auth, database, dosare, fans, geoblock, gpu, hardening, hub, idrac, perflog, publicaccess, ratelimit,
                   reinstall, routes, safecopy, secretbox, security, trafficlog, updater, webguard, website, winupdate)
from .auth import get_session
from .backup import backups
from .config import CONFIG, STATIC_DIR, load_config, resolve_path
from .monitor import monitor

_started = False


@asynccontextmanager
async def lifespan(_app):
    global _started
    if not _started:  # la repornirea din Setări serverul web pornește din nou în același proces
        _started = True
        monitor.start()
        hardening.ensure()
        try:
            secretbox.migrate()
        except Exception as e:  # noqa: BLE001
            import logging
            logging.getLogger("servermanager").warning("criptarea secretelor a eșuat: %s", e)
        backups.start_scheduler()
        safecopy.start_scheduler()
        security.start_autoblock()
        database.start_scheduler()
        winupdate.start_scheduler()
        updater.finish_pending()
        updater.start_auto_check()
        alerts.start()
        accessguard.start()
        idrac.start_poller()
        geoblock.monthly()
        trafficlog.start()
        perflog.start()
        gpu.start()
        fans.start()
        ai.start_watch()
        hub.start_watch()
        dosare.APP.start_watch()
        arkpublic.start_watch()
        webguard.start_watch()
        threading.Thread(target=lambda: website.cloudips.refresh(), daemon=True).start()
    reinstall.resume()
    publicaccess.resume()         # la fiecare pornire: termină/verifică trecerea pe adresa publică
    yield


app = FastAPI(title="Server Manager", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

# Mărimea maximă a corpului cererii, verificată din antet ÎNAINTE de a citi ceva (încărcările se scriu altfel întâi
# în fișiere temporare, deci un fișier uriaș ar putea umple discul de sistem).
_MB = 1024 * 1024
BODY_LIMITS = {"/api/files/upload": None, "/api/update/upload": 101 * _MB, "/api/settings/wallpaper": 16 * _MB, "/api/site/deploy": 510 * _MB}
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
    """Rutele care răspund fără sesiune și nu sunt în PUBLIC_ROUTES. Orice obiect de rutare pe care nu-l știm verifica
    apare ca neprotejat, ca verificarea să nu poată da un „OK” fals."""
    from fastapi.routing import APIRoute
    from starlette.routing import Mount
    total, unprotected = 0, []
    for r in app.routes:
        if isinstance(r, Mount) and r.path == "/static":
            continue
        if not isinstance(r, APIRoute):
            unprotected.append(f"? {type(r).__name__} {getattr(r, 'path', '')}")
            continue
        for meth in r.methods:
            total += 1
            if auth.require_user not in [d.call for d in r.dependant.dependencies] and (meth, r.path) not in PUBLIC_ROUTES:
                unprotected.append(f"{meth} {r.path}")
    return {"total": total, "public": len(PUBLIC_ROUTES), "unprotected": sorted(unprotected)}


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


@app.exception_handler(secretbox.SecretError)
async def _secret_error(request: Request, exc: secretbox.SecretError):
    auth.audit("-", "parolă nesalvată", str(exc), auth.client_ip(request), ok=False)
    return JSONResponse({"detail": str(exc)}, status_code=500)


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


# ============================ RUTELE API (app/routes) ============================
# Rutele se adaugă direct în lista aplicației, nu cu include_router: versiunile noi de FastAPI țin routerele incluse ca
# obiecte opace, iar route_audit() (verificarea rutelor fără autentificare) nu le-ar mai vedea.
for _r in routes.ALL:
    app.router.routes.extend(_r.routes)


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
