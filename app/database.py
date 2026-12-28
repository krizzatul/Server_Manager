"""Baze de date: MariaDB pe server — instalare din panou, administrare, explorator SQL, backup și restaurare.

Securitate:
- serverul MariaDB ascultă doar pe 127.0.0.1 (nu e accesibil din rețea);
- panoul folosește un cont propriu („servermanager”), cu parola păstrată în data/config.json;
- numele de baze/tabele/utilizatori sunt validate strict; valorile merg ca parametri, nu lipite în SQL.
"""
import datetime as dt
import decimal
import gzip
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from .config import BASE_DIR, CONFIG, IS_WINDOWS, read_json, save_config, sysexe, write_json

SYSTEM_DBS = {"mysql", "information_schema", "performance_schema", "sys"}
PROTECTED_USERS = {"root", "servermanager", "mariadb.sys", "mysql", "PUBLIC"}
NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")
USER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")
HISTORY_FILE = BASE_DIR / "data" / "db_backup_history.json"
PRIVS = {"all": "ALL PRIVILEGES", "rw": "SELECT, INSERT, UPDATE, DELETE, CREATE TEMPORARY TABLES, LOCK TABLES, EXECUTE",
         "ro": "SELECT, SHOW VIEW"}
PRIV_NAMES = {"all": "Complet", "rw": "Citire și scriere", "ro": "Doar citire"}
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class DBError(Exception):
    pass


# ============================================================ configurare
def cfg() -> dict:
    c = {"host": "127.0.0.1", "port": 3306, "user": "servermanager", "password": "", "service": "MariaDB",
         "bin_dir": "", "data_dir": "",
         "backup": {"enabled": False, "time": "01:30", "days": [0, 1, 2, 3, 4, 5, 6], "dest": "", "keep": 14, "databases": []}}
    saved = CONFIG.get("db", {})
    c.update({k: v for k, v in saved.items() if k != "backup"})
    c["backup"].update(saved.get("backup", {}))
    return c


def _save(c: dict):
    CONFIG["db"] = c
    save_config(CONFIG)


def q(name: str) -> str:
    """Identificator SQL între backtick-uri, după validare strictă."""
    if not NAME_RE.match(name or ""):
        raise DBError(f"Nume invalid: {name!r} (doar litere, cifre și _, max 64).")
    return f"`{name}`"


# ============================================================ conexiune
def connect(db: str | None = None, user=None, password=None):
    import pymysql
    c = cfg()
    try:
        return pymysql.connect(host=c["host"], port=int(c["port"]), user=user or c["user"],
                               password=c["password"] if password is None else password,
                               database=db, charset="utf8mb4", autocommit=True, connect_timeout=5, read_timeout=60)
    except pymysql.err.OperationalError as e:
        code = e.args[0] if e.args else 0
        if code == 1045:
            raise DBError("Acces refuzat la MariaDB — utilizator sau parolă greșită.")
        if code in (2003, 2002):
            raise DBError("MariaDB nu răspunde (serviciul e oprit sau nu e instalat).")
        raise DBError(f"Eroare MariaDB: {e.args[-1] if e.args else e}")


def _rows(sql: str, args=None, db=None) -> list[dict]:
    import pymysql
    con = connect(db)
    try:
        with con.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(sql, args)
            return list(cur.fetchall())
    except pymysql.MySQLError as e:
        raise DBError(_msg(e))
    finally:
        con.close()


def _exec(sql: str, args=None, db=None):
    import pymysql
    con = connect(db)
    try:
        with con.cursor() as cur:
            cur.execute(sql, args)
    except pymysql.MySQLError as e:
        raise DBError(_msg(e))
    finally:
        con.close()


def _msg(e) -> str:
    return str(e.args[-1] if getattr(e, "args", None) else e)[:500]


# ============================================================ serviciu Windows
def service() -> dict | None:
    if not IS_WINDOWS:
        return None
    from .winops import WinOpsError, ps
    try:
        r = ps("Get-CimInstance Win32_Service | Where-Object { $_.Name -match 'mariadb|mysql' } | Select-Object -First 1 | "
               "ForEach-Object { [pscustomobject]@{ name=$_.Name; state=$_.State; start=$_.StartMode; path=$_.PathName } } | ConvertTo-Json -Compress")
    except WinOpsError:
        return None
    return r or None


def control(action: str):
    if not IS_WINDOWS:
        raise DBError("Disponibil doar pe Windows.")
    from .winops import WinOpsError, ps
    s = service()
    if not s:
        raise DBError("Serviciul MariaDB nu este instalat.")
    cmd = {"start": "Start-Service -Name $env:SM_S", "stop": "Stop-Service -Name $env:SM_S -Force",
           "restart": "Restart-Service -Name $env:SM_S -Force"}.get(action)
    if not cmd:
        raise DBError("Acțiune necunoscută.")
    try:
        ps(cmd, {"S": s["name"]}, timeout=120)
    except WinOpsError as e:
        raise DBError(str(e))


def _bin(name: str) -> str:
    """Calea către un program MariaDB (mariadb-dump, mariadb), în dosarul serviciului sau în PATH."""
    c = cfg()
    exe = name + (".exe" if IS_WINDOWS else "")
    for d in [c.get("bin_dir")] + ([str(Path(m.group(1)).parent)] if (s := service()) and (m := re.match(r'"?([^"]+\.exe)', s.get("path") or "")) else []):
        if d and (Path(d) / exe).exists():
            return str(Path(d) / exe)
    found = shutil.which(name)
    if found:
        return found
    raise DBError(f"Nu găsesc programul {exe}.")


# ============================================================ prezentare
def overview() -> dict:
    c = cfg()
    svc = service()
    out = {"windows": IS_WINDOWS, "service": svc, "configured": bool(c["password"]), "port": c["port"],
           "connected": False, "error": None, "install": dict(_install_state)}
    if not c["password"]:
        return out
    try:
        info = _rows("SELECT VERSION() AS v, @@datadir AS d, @@bind_address AS b, @@character_set_server AS cs")[0]
        st = {r["Variable_name"]: r["Value"] for r in _rows(
            "SHOW GLOBAL STATUS WHERE Variable_name IN ('Uptime','Threads_connected','Questions','Max_used_connections')")}
        dbs = _rows("SELECT s.SCHEMA_NAME AS name, s.DEFAULT_CHARACTER_SET_NAME AS charset, "
                    "COALESCE(SUM(t.DATA_LENGTH + t.INDEX_LENGTH), 0) AS size, COUNT(t.TABLE_NAME) AS tables "
                    "FROM information_schema.SCHEMATA s LEFT JOIN information_schema.TABLES t ON t.TABLE_SCHEMA = s.SCHEMA_NAME "
                    "GROUP BY s.SCHEMA_NAME, s.DEFAULT_CHARACTER_SET_NAME ORDER BY s.SCHEMA_NAME")
        for d in dbs:
            d["size"] = int(d["size"])
            d["system"] = d["name"] in SYSTEM_DBS
        out.update(connected=True, version=info["v"], datadir=info["d"], bind=info["b"], charset=info["cs"],
                   uptime=int(st.get("Uptime", 0)), connections=int(st.get("Threads_connected", 0)),
                   queries=int(st.get("Questions", 0)), databases=dbs,
                   total_size=sum(d["size"] for d in dbs if not d["system"]))
    except DBError as e:
        out["error"] = str(e)
    return out


# ============================================================ conectare la o instalare existentă
def adopt(admin_user: str, admin_password: str, port: int = 3306):
    """MariaDB era deja instalată: cu contul de administrator creăm contul panoului."""
    import pymysql
    c = cfg()
    c["port"] = int(port)
    _save(c)
    pw = secrets.token_urlsafe(24)
    con = connect(user=admin_user, password=admin_password)
    try:
        with con.cursor() as cur:
            for host in ("localhost", "127.0.0.1"):
                cur.execute("CREATE USER IF NOT EXISTS 'servermanager'@%s IDENTIFIED BY %s", (host, pw))
                cur.execute("ALTER USER 'servermanager'@%s IDENTIFIED BY %s", (host, pw))
                cur.execute("GRANT ALL PRIVILEGES ON *.* TO 'servermanager'@%s WITH GRANT OPTION", (host,))
    except pymysql.MySQLError as e:
        raise DBError("Contul dat nu are drepturi de administrator: " + _msg(e))
    finally:
        con.close()
    c.update(user="servermanager", password=pw)
    _save(c)


# ============================================================ instalare (Windows)
_install_state = {"running": False, "step": "", "error": None, "done": False, "root_password": None}
MARIADB_SERIES = "11.4"           # versiune LTS


def _find_msi() -> tuple[str, str]:
    """Cea mai nouă versiune 11.4 de pe mariadb.org, cu suma SHA-256 publicată. Fără sumă nu se instalează nimic."""
    try:
        req = urllib.request.Request(f"https://downloads.mariadb.org/rest-api/mariadb/{MARIADB_SERIES}/latest/",
                                     headers={"User-Agent": "ServerManager"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read())
        for rel in data.get("releases", {}).values():
            for f in rel.get("files", []):
                sha = str((f.get("checksum") or {}).get("sha256sum") or "")
                if f.get("file_name", "").endswith("winx64.msi") and re.fullmatch(r"[0-9a-fA-F]{64}", sha):
                    return f["file_download_url"], sha
    except Exception as e:  # noqa: BLE001
        raise DBError(f"Nu pot citi de pe mariadb.org versiunea și suma ei de control: {e}. Încearcă mai târziu.") from None
    raise DBError("mariadb.org nu a publicat suma SHA-256 a pachetului; nu instalez un fișier neverificat.")


def install(data_dir: str):
    if not IS_WINDOWS:
        raise DBError("Instalarea automată e disponibilă doar pe Windows.")
    if service():
        raise DBError("Există deja un serviciu MariaDB/MySQL pe server. Folosește „Conectează la instalarea existentă”.")
    if _install_state["running"]:
        raise DBError("Instalarea rulează deja.")
    data_dir = (data_dir or "").strip()
    if data_dir:
        p = Path(data_dir)
        if not p.is_absolute() or not Path(p.anchor).exists():
            raise DBError("Dosar de date invalid (ex: D:\\MariaDB\\data).")
        if p.exists() and any(p.iterdir()):
            raise DBError("Dosarul de date trebuie să fie gol sau să nu existe.")
    _install_state.update(running=True, step="Caut ultima versiune…", error=None, done=False, root_password=None)
    threading.Thread(target=_install_run, args=(data_dir,), daemon=True).start()


def _install_run(data_dir: str):
    import importlib
    importlib.import_module("pymysql")      # verifică devreme că biblioteca e instalată
    st = _install_state
    try:
        url, sha = _find_msi()
        st["step"] = "Descarc MariaDB…"
        tmp = BASE_DIR / "updates"
        tmp.mkdir(exist_ok=True)
        msi = tmp / Path(url).name
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ServerManager"}), timeout=600) as r, open(msi, "wb") as f:
            shutil.copyfileobj(r, f, 1024 * 1024)
        with open(msi, "rb") as f:
            h = hashlib.file_digest(f, "sha256").hexdigest()
        if h.lower() != sha.lower():
            msi.unlink(missing_ok=True)
            raise DBError("Fișierul descărcat nu corespunde semnăturii publicate — instalarea a fost oprită.")
        st["step"] = "Instalez MariaDB (1–3 minute)…"
        args = [sysexe("msiexec.exe"), "/i", str(msi), "/qn", "/norestart", "SERVICENAME=MariaDB", "PORT=3306", "UTF8=1",
                "/l*v", str(tmp / "mariadb-install.log")]
        if data_dir:
            Path(data_dir).mkdir(parents=True, exist_ok=True)
            args.insert(4, f"DATADIR={data_dir}")
        r = subprocess.run(args, capture_output=True, timeout=1200, creationflags=FLAGS)
        if r.returncode not in (0, 3010):
            raise DBError(f"Instalatorul MariaDB a eșuat (cod {r.returncode}). Detalii în updates\\mariadb-install.log.")
        svc = None
        for _ in range(30):
            svc = service()
            if svc:
                break
            time.sleep(2)
        if not svc:
            raise DBError("Serviciul MariaDB nu a apărut după instalare.")
        bin_dir = str(Path(re.match(r'"?([^"]+\.exe)', svc["path"]).group(1)).parent)

        st["step"] = "Securizez serverul de baze de date…"
        # 1) doar local: bind-address în my.ini
        con = None
        for _ in range(30):
            try:
                con = connect(user="root", password="")
                break
            except DBError:
                time.sleep(2)
        if not con:
            raise DBError("Nu mă pot conecta la MariaDB după instalare.")
        root_pw = secrets.token_urlsafe(18)
        panel_pw = secrets.token_urlsafe(24)
        try:
            with con.cursor() as cur:
                cur.execute("SELECT @@datadir")
                ddir = cur.fetchone()[0]
                cur.execute("SELECT Host FROM mysql.user WHERE User = 'root'")
                for (host,) in cur.fetchall():
                    cur.execute("ALTER USER 'root'@%s IDENTIFIED BY %s", (host, root_pw))
                cur.execute("DROP USER IF EXISTS ''@'localhost'")
                cur.execute("DROP DATABASE IF EXISTS test")
                for host in ("localhost", "127.0.0.1"):   # conexiunea TCP poate apărea ca oricare dintre ele
                    cur.execute("CREATE USER IF NOT EXISTS 'servermanager'@%s IDENTIFIED BY %s", (host, panel_pw))
                    cur.execute("GRANT ALL PRIVILEGES ON *.* TO 'servermanager'@%s WITH GRANT OPTION", (host,))
        finally:
            con.close()
        ini = Path(ddir) / "my.ini"
        text = ini.read_text(encoding="utf-8", errors="replace") if ini.exists() else "[mysqld]\n"
        if "bind-address" not in text:
            text = text.replace("[mysqld]", "[mysqld]\nbind-address=127.0.0.1", 1)
            ini.write_text(text, encoding="utf-8")
        c = cfg()
        c.update(port=3306, user="servermanager", password=panel_pw, service=svc["name"], bin_dir=bin_dir, data_dir=ddir)
        _save(c)
        st["step"] = "Repornesc serviciul…"
        control("restart")
        # 2) firewall: nicio regulă de intrare pentru 3306
        try:
            from .winops import ps
            ps("Get-NetFirewallPortFilter -Protocol TCP | Where-Object { $_.LocalPort -contains '3306' } | Get-NetFirewallRule | "
               "Where-Object { $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' } | Disable-NetFirewallRule")
        except Exception:
            pass
        st.update(root_password=root_pw, done=True, step="Gata.")
    except Exception as e:
        st.update(error=str(e)[:500], step="")
    finally:
        st["running"] = False


def take_root_password() -> str | None:
    """Parola root se arată o singură dată, după instalare."""
    pw = _install_state.get("root_password")
    _install_state["root_password"] = None
    return pw


# ============================================================ baze de date
def create_db(name: str, charset: str = "utf8mb4"):
    if name.lower() in SYSTEM_DBS:
        raise DBError("Nume rezervat.")
    coll = {"utf8mb4": "utf8mb4_unicode_ci", "latin2": "latin2_general_ci"}.get(charset)
    if not coll:
        raise DBError("Set de caractere necunoscut.")
    _exec(f"CREATE DATABASE {q(name)} CHARACTER SET {charset} COLLATE {coll}")


def drop_db(name: str):
    if name.lower() in SYSTEM_DBS:
        raise DBError("Bazele de date de sistem nu pot fi șterse.")
    _exec(f"DROP DATABASE {q(name)}")


def user_dbs() -> list[str]:
    return [r["n"] for r in _rows("SELECT SCHEMA_NAME AS n FROM information_schema.SCHEMATA ORDER BY 1") if r["n"] not in SYSTEM_DBS]


# ============================================================ utilizatori
def users() -> list[dict]:
    out = []
    for r in _rows("SELECT User AS user, Host AS host FROM mysql.user ORDER BY User, Host"):
        if not r["user"]:
            continue
        grants = []
        try:
            for g in _rows("SHOW GRANTS FOR %s@%s", (r["user"], r["host"])):
                line = list(g.values())[0]
                if "IDENTIFIED BY" in line:
                    line = re.sub(r"IDENTIFIED BY PASSWORD '[^']*'", "IDENTIFIED BY PASSWORD '***'", line)
                grants.append(line)
        except DBError:
            pass
        r["grants"] = grants
        r["protected"] = r["user"] in PROTECTED_USERS
        r["access"] = _summarize(grants)
        out.append(r)
    return out


def _summarize(grants: list[str]) -> list[dict]:
    out = []
    for g in grants:
        m = re.match(r"GRANT (.+?) ON (.+?) TO", g)
        if not m or m.group(1) in ("USAGE", "PROXY"):
            continue
        privs, target = m.group(1), m.group(2).replace("`", "")
        level = "all" if "ALL PRIVILEGES" in privs else "rw" if "INSERT" in privs else "ro" if "SELECT" in privs else None
        out.append({"on": target, "level": level, "name": PRIV_NAMES.get(level, privs)})
    return out


def create_user(user: str, password: str, db: str | None, level: str):
    if not USER_RE.match(user or "") or user in PROTECTED_USERS:
        raise DBError("Nume de utilizator invalid sau rezervat (litere, cifre, . _ -).")
    if len(password or "") < 12:
        raise DBError("Parola trebuie să aibă minim 12 caractere.")
    _exec("CREATE USER %s@'localhost' IDENTIFIED BY %s", (user, password))
    if db:
        grant(user, db, level)


def set_password(user: str, host: str, password: str):
    if user in PROTECTED_USERS:
        raise DBError("Parola acestui cont nu se schimbă de aici.")
    if len(password or "") < 12:
        raise DBError("Parola trebuie să aibă minim 12 caractere.")
    _exec("ALTER USER %s@%s IDENTIFIED BY %s", (user, host, password))


def grant(user: str, db: str, level: str, host: str = "localhost"):
    if user in PROTECTED_USERS:
        raise DBError("Drepturile acestui cont nu se schimbă de aici.")
    if level not in PRIVS:
        raise DBError("Nivel de acces necunoscut.")
    if db.lower() in SYSTEM_DBS:     # pe Windows numele bazelor nu țin cont de majuscule
        raise DBError("Nu se dau drepturi pe bazele de sistem.")
    target = "*.*" if db == "*" else f"{q(db)}.*"
    try:
        _exec(f"REVOKE ALL PRIVILEGES ON {target} FROM %s@%s", (user, host))
    except DBError:
        pass
    _exec(f"GRANT {PRIVS[level]} ON {target} TO %s@%s", (user, host))


def revoke(user: str, db: str, host: str = "localhost"):
    if user in PROTECTED_USERS:
        raise DBError("Drepturile acestui cont nu se schimbă de aici.")
    target = "*.*" if db == "*" else f"{q(db)}.*"
    _exec(f"REVOKE ALL PRIVILEGES ON {target} FROM %s@%s", (user, host))


def drop_user(user: str, host: str):
    if user in PROTECTED_USERS:
        raise DBError("Acest cont nu poate fi șters.")
    _exec("DROP USER %s@%s", (user, host))


# ============================================================ explorator
def tables(db: str) -> list[dict]:
    q(db)
    rows = _rows("SELECT TABLE_NAME AS name, TABLE_TYPE AS type, ENGINE AS engine, TABLE_ROWS AS `rows`, "
                 "DATA_LENGTH + INDEX_LENGTH AS size, TABLE_COMMENT AS comment FROM information_schema.TABLES "
                 "WHERE TABLE_SCHEMA = %s ORDER BY TABLE_NAME", (db,))
    for r in rows:
        r["size"] = int(r["size"] or 0)
        r["rows"] = int(r["rows"] or 0)
    return rows


def columns(db: str, table: str) -> list[dict]:
    return _rows("SELECT COLUMN_NAME AS name, COLUMN_TYPE AS type, IS_NULLABLE AS nullable, COLUMN_KEY AS `key`, "
                 "COLUMN_DEFAULT AS `default`, EXTRA AS extra, COLUMN_COMMENT AS comment FROM information_schema.COLUMNS "
                 "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s ORDER BY ORDINAL_POSITION", (db, table))


def _cell(v):
    if v is None:
        return None
    if isinstance(v, (bytes, bytearray)):
        try:
            s = v.decode("utf-8")
            if s.isprintable():
                return s
        except UnicodeDecodeError:
            pass
        return f"‹binar, {len(v)} octeți›"
    if isinstance(v, (dt.datetime, dt.date, dt.time, dt.timedelta)):
        return str(v)
    if isinstance(v, decimal.Decimal):
        return str(v)
    if isinstance(v, (int, float, str)):
        return v
    return str(v)


def browse(db: str, table: str, page: int = 0, per_page: int = 100) -> dict:
    if table not in {t["name"] for t in tables(db)}:
        raise DBError("Tabel inexistent.")
    cols = columns(db, table)
    # coloanele spațiale le arătăm ca text (WKT), ex: POINT(301245.12 755812.40)
    sel = ", ".join(f"ST_AsText({q(c['name'])}) AS {q(c['name'])}" if c["type"].split("(")[0] in
                    ("geometry", "point", "linestring", "polygon", "multipoint", "multilinestring", "multipolygon", "geometrycollection")
                    else q(c["name"]) for c in cols) if all(NAME_RE.match(c["name"]) for c in cols) else "*"
    per_page = max(10, min(int(per_page), 500))
    page = max(0, int(page))
    r = query(db, f"SELECT {sel} FROM {q(table)} LIMIT {per_page} OFFSET {page * per_page}", read_only=True, max_rows=per_page)
    total = _rows(f"SELECT COUNT(*) AS n FROM {q(table)}", db=db)[0]["n"] if r["rows"] or page else 0
    return {**r, "columns_info": cols, "page": page, "per_page": per_page, "total": int(total)}


def query(db: str | None, sql: str, read_only: bool = True, max_rows: int = 1000) -> dict:
    import pymysql
    sql = (sql or "").strip().rstrip(";").strip()
    if not sql:
        raise DBError("Interogare goală.")
    if ";" in re.sub(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|`[^`]*`", "", sql):
        raise DBError("Rulează o singură instrucțiune odată.")
    if db:
        q(db)
    con = connect(db)
    t0 = time.time()
    try:
        with con.cursor() as cur:
            cur.execute("SET SESSION max_statement_time = 60")
            if read_only:
                cur.execute("SET SESSION TRANSACTION READ ONLY")
                cur.execute("START TRANSACTION READ ONLY")
            try:
                cur.execute(sql)
                if cur.description:
                    cols = [d[0] for d in cur.description]
                    data = cur.fetchmany(max_rows + 1)
                    truncated = len(data) > max_rows
                    rows = [[_cell(v) for v in row] for row in data[:max_rows]]
                    return {"columns": cols, "rows": rows, "truncated": truncated, "affected": None,
                            "ms": round((time.time() - t0) * 1000)}
                return {"columns": [], "rows": [], "truncated": False, "affected": cur.rowcount,
                        "ms": round((time.time() - t0) * 1000)}
            finally:
                if read_only:
                    cur.execute("ROLLBACK")
    except pymysql.MySQLError as e:
        m = _msg(e)
        if read_only and ("READ ONLY" in m.upper() or "read-only" in m.lower()):
            m = "Modul „doar citire” e activ — interogarea încearcă să modifice date. Bifează „permite modificări” dacă vrei asta."
        raise DBError(m)
    finally:
        con.close()


# ============================================================ backup
_backup_state = {"running": False, "current": "", "error": None}


def _defaults_file() -> str:
    c = cfg()
    fd, path = tempfile.mkstemp(suffix=".cnf")
    with os.fdopen(fd, "w") as f:
        f.write(f"[client]\nuser={c['user']}\npassword=\"{c['password']}\"\nhost={c['host']}\nport={c['port']}\n")
    return path


def backup_dest() -> Path:
    d = cfg()["backup"]["dest"]
    return Path(d) if d else BASE_DIR / "data" / "db_backups"


def backup_cfg_save(d: dict) -> dict:
    c = cfg()
    b = c["backup"]
    at = str(d.get("time", b["time"]))
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", at):
        raise DBError("Ora trebuie în format HH:MM.")
    dest = str(d.get("dest", b["dest"])).strip()
    if dest and not Path(dest).is_absolute():
        raise DBError("Destinația trebuie să fie o cale completă (ex: E:\\Backup\\BazeDate).")
    if dest:
        import os
        from . import files
        try:
            files.guard_write(Path(os.path.realpath(dest)))
        except files.FileError as e:
            raise DBError(str(e))
    dbs = [x for x in d.get("databases", b["databases"]) if NAME_RE.match(x)]
    days = [int(x) for x in d.get("days", b["days"]) if 0 <= int(x) <= 6]
    b.update(enabled=bool(d.get("enabled", b["enabled"])), time=at, dest=dest, days=days or list(range(7)),
             keep=max(1, min(int(d.get("keep", b["keep"])), 365)), databases=dbs,
             changed=dt.datetime.now().isoformat(timespec="seconds"))
    _save(c)
    return b


def run_backup(trigger="manual", only: list[str] | None = None):
    if _backup_state["running"]:
        raise DBError("Un backup rulează deja.")
    _backup_state.update(running=True, current="", error=None)
    threading.Thread(target=_backup_run, args=(trigger, only), daemon=True).start()


def _backup_run(trigger, only):
    st = _backup_state
    started = dt.datetime.now()
    results = []
    cnf = None
    try:
        dump = _bin("mariadb-dump") if _has("mariadb-dump") else _bin("mysqldump")
        dbs = only or cfg()["backup"]["databases"] or user_dbs()
        dest = backup_dest()
        dest.mkdir(parents=True, exist_ok=True)
        cnf = _defaults_file()
        for db in dbs:
            q(db)
            st["current"] = db
            target = dest / f"{db}_{dt.datetime.now().strftime('%Y-%m-%d_%H%M%S')}.sql.gz"
            tmp = target.with_suffix(".gz.partial")
            p = subprocess.Popen([dump, f"--defaults-extra-file={cnf}", "--single-transaction", "--routines", "--triggers",
                                  "--events", "--default-character-set=utf8mb4", db],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=FLAGS)
            with gzip.open(tmp, "wb", compresslevel=6) as gz:
                shutil.copyfileobj(p.stdout, gz, 1024 * 1024)
            err = p.stderr.read().decode("utf-8", "replace")
            if p.wait() != 0:
                tmp.unlink(missing_ok=True)
                results.append({"db": db, "status": "error", "error": err[-300:]})
                continue
            os.replace(tmp, target)
            results.append({"db": db, "status": "ok", "file": str(target), "size": target.stat().st_size})
            keep = cfg()["backup"]["keep"]
            olds = sorted(dest.glob(f"{db}_????-??-??_??????.sql.gz"), key=lambda x: x.stat().st_mtime, reverse=True)
            for old in olds[keep:]:
                old.unlink(missing_ok=True)
    except Exception as e:
        st["error"] = str(e)[:300]
        results.append({"db": "*", "status": "error", "error": str(e)[:300]})
    finally:
        if cnf:
            os.unlink(cnf)
        hist = read_json(HISTORY_FILE, [])
        hist.insert(0, {"time": started.isoformat(timespec="seconds"), "trigger": trigger,
                        "duration": round((dt.datetime.now() - started).total_seconds(), 1), "results": results,
                        "status": "ok" if results and all(r["status"] == "ok" for r in results) else "error"})
        write_json(HISTORY_FILE, hist[:200])
        st.update(running=False, current="")


def _has(name: str) -> bool:
    try:
        _bin(name)
        return True
    except DBError:
        return False


def backup_files() -> list[dict]:
    d = backup_dest()
    if not d.exists():
        return []
    out = []
    for p in sorted(d.glob("*.sql.gz"), key=lambda x: x.stat().st_mtime, reverse=True):
        m = re.match(r"^(.+)_(\d{4}-\d\d-\d\d)_(\d{6})\.sql\.gz$", p.name)
        out.append({"name": p.name, "db": m.group(1) if m else "?", "size": p.stat().st_size,
                    "created": dt.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="minutes")})
    return out[:300]


def backup_status() -> dict:
    return {"config": cfg()["backup"], "dest": str(backup_dest()), "files": backup_files(),
            "history": read_json(HISTORY_FILE, [])[:50], "state": dict(_backup_state)}


def restore(file_name: str, target_db: str, create: bool):
    p = backup_dest() / Path(file_name).name
    if not p.exists() or not p.name.endswith(".sql.gz"):
        raise DBError("Fișier de backup inexistent.")
    q(target_db)
    if target_db.lower() in SYSTEM_DBS:
        raise DBError("Nu se restaurează peste bazele de sistem.")
    if _backup_state["running"]:
        raise DBError("Un backup rulează acum; încearcă după ce se termină.")
    if target_db not in user_dbs():
        if not create:
            raise DBError("Baza de date țintă nu există.")
        create_db(target_db)
    client = _bin("mariadb") if _has("mariadb") else _bin("mysql")
    cnf = _defaults_file()
    try:
        proc = subprocess.Popen([client, f"--defaults-extra-file={cnf}", "--default-character-set=utf8mb4", target_db],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=FLAGS)
        with gzip.open(p, "rb") as gz:
            try:
                shutil.copyfileobj(gz, proc.stdin, 1024 * 1024)
            except BrokenPipeError:
                pass
        proc.stdin.close()
        err = proc.stderr.read().decode("utf-8", "replace")
        if proc.wait() != 0:
            raise DBError("Restaurarea a eșuat: " + err[-400:])
    finally:
        os.unlink(cnf)


def start_scheduler():
    def loop():
        fired = ""
        while True:
            try:
                b = cfg()["backup"]
                now = dt.datetime.now()
                key = now.strftime("%Y-%m-%d %H:%M")
                if b["enabled"] and cfg()["password"] and now.weekday() in b["days"] and now.strftime("%H:%M") == b["time"] and fired != key:
                    fired = key
                    try:
                        run_backup("programat")
                    except DBError:
                        pass
            except Exception:
                pass
            time.sleep(20)
    threading.Thread(target=loop, daemon=True, name="db-backup").start()
