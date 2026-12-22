"""Rute: Baze de date (MariaDB)."""
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse

from .. import database
from ..auth import audit, require_user
from ..web import _body, _err, _need_code

router = APIRouter()


def _db(fn, *a, **k):
    try:
        return fn(*a, **k)
    except database.DBError as e:
        _err(e)


@router.get("/api/db/overview")
def api_db_overview(s=Depends(require_user)):
    return database.overview()


@router.post("/api/db/install")
async def api_db_install(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d)
    _db(database.install, str(d.get("data_dir", "")))
    audit(s["user"], "MariaDB: instalare pornită", str(d.get("data_dir") or "dosar implicit"), s["ip_now"])
    return {"ok": True}


@router.post("/api/db/root-password")
def api_db_rootpw(s=Depends(require_user)):
    pw = database.take_root_password()
    if pw:
        audit(s["user"], "MariaDB: parola root afișată", "", s["ip_now"])
    return {"password": pw}


@router.post("/api/db/adopt")
async def api_db_adopt(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d)
    _db(database.adopt, str(d.get("user", "root")), str(d.get("password", "")), int(d.get("port", 3306) or 3306))
    audit(s["user"], "MariaDB: conectat la instalarea existentă", "", s["ip_now"])
    return {"ok": True}


@router.post("/api/db/control")
async def api_db_control(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _db(database.control, str(d.get("action", "")))
    audit(s["user"], "MariaDB: serviciu", str(d.get("action")), s["ip_now"])
    return {"ok": True}


@router.post("/api/db/databases")
async def api_db_create(request: Request, s=Depends(require_user)):
    d = await _body(request)
    name = str(d.get("name", ""))
    _db(database.create_db, name, str(d.get("charset", "utf8mb4")))
    audit(s["user"], "MariaDB: bază creată", name, s["ip_now"])
    if d.get("user"):
        _db(database.create_user, str(d["user"]), str(d.get("password", "")), name, "all")
        audit(s["user"], "MariaDB: utilizator creat", f"{d['user']} (complet pe {name})", s["ip_now"])
    return {"ok": True}


@router.post("/api/db/databases/drop")
async def api_db_drop(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d)
    _db(database.drop_db, str(d.get("name", "")))
    audit(s["user"], "MariaDB: bază ștearsă", str(d.get("name")), s["ip_now"])
    return {"ok": True}


@router.get("/api/db/users")
def api_db_users(s=Depends(require_user)):
    return {"users": _db(database.users), "databases": _db(database.user_dbs), "levels": database.PRIV_NAMES}


@router.post("/api/db/users")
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


@router.get("/api/db/tables")
def api_db_tables(db: str, s=Depends(require_user)):
    return _db(database.tables, db)


@router.get("/api/db/browse")
def api_db_browse(db: str, table: str, page: int = 0, s=Depends(require_user)):
    return _db(database.browse, db, table, page)


@router.post("/api/db/query")
async def api_db_query(request: Request, s=Depends(require_user)):
    d = await _body(request)
    ro = d.get("read_only", True) is not False
    r = _db(database.query, d.get("db") or None, str(d.get("sql", "")), ro)
    if not ro:
        audit(s["user"], "MariaDB: SQL cu modificări", f"[{d.get('db') or '-'}] {str(d.get('sql', ''))[:300]}", s["ip_now"])
    return r


@router.get("/api/db/backup")
def api_db_backup(s=Depends(require_user)):
    return database.backup_status()


@router.post("/api/db/backup/config")
async def api_db_backup_cfg(request: Request, s=Depends(require_user)):
    d = await _body(request)
    b = _db(database.backup_cfg_save, d)
    audit(s["user"], "MariaDB: setări backup", f"{'activ' if b['enabled'] else 'oprit'} {b['time']} → {b['dest'] or 'implicit'}, păstrează {b['keep']}", s["ip_now"])
    return b


@router.post("/api/db/backup/run")
async def api_db_backup_run(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _db(database.run_backup, "manual", d.get("databases") or None)
    audit(s["user"], "MariaDB: backup manual", ", ".join(d.get("databases") or []) or "toate", s["ip_now"])
    return {"ok": True}


@router.post("/api/db/backup/restore")
async def api_db_restore(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d)
    _db(database.restore, str(d.get("file", "")), str(d.get("db", "")), bool(d.get("create")))
    audit(s["user"], "MariaDB: restaurare", f"{d.get('file')} → {d.get('db')}", s["ip_now"])
    return {"ok": True}


@router.get("/api/db/backup/download")
def api_db_backup_dl(name: str, s=Depends(require_user)):
    p = database.backup_dest() / Path(name).name
    if not p.exists() or not p.name.endswith(".sql.gz"):
        _err(Exception("Fișier inexistent"))
    audit(s["user"], "MariaDB: backup descărcat", p.name, s["ip_now"])
    return FileResponse(p, filename=p.name)
