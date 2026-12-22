"""Copia de siguranță a setărilor panoului și a datelor eSurvey AI Hub și eSurvey Dosare, criptată cu o parolă aleasă
de utilizator.

De ce e separată de backup-urile obișnuite: pe disc, secretele (parole, 2FA, tokenuri) sunt criptate cu cheia acestui
Windows (DPAPI), deci o simplă copiere a dosarelor nu ar mai putea fi folosită după o reinstalare. Aici secretele sunt
decriptate, puse într-o arhivă criptată cu parola utilizatorului (scrypt + AES-256-GCM), iar la restaurare sunt
criptate din nou cu cheia Windows-ului curent. Fără parolă, arhiva nu poate fi deschisă de nimeni.

Fișier .smsafe: MAGIC (8) + sare (16) + nonce (12) + zip criptat; MAGIC și sarea sunt autentificate odată cu datele.
"""
import io
import json
import os
import re
import secrets
import shutil
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

from . import secretbox
from .config import CONFIG, CONFIG_FILE, DATA_DIR, IS_WINDOWS, USERS_FILE, read_json, save_config, update_json, write_json

HISTORY_FILE = DATA_DIR / "safecopy_history.json"
MAGIC = b"SMSAFE1\n"
NAME_RE = re.compile(r"setari_\d{4}-\d\d-\d\d_\d{6}\.smsafe")
MIN_PASS = 12
MAX_BYTES = 2 * 1024 ** 3 - 2 ** 20       # datele sunt ținute în memorie, iar AES-GCM primește cel mult 2 GB deodată
MAX_DOCS = 1024 ** 3                      # documentele AI Hub peste 1 GB rămân în afara copiei (cu mențiune)
HUB_ENTROPY = b"eSurveyAIHub/secrets/v1"
HUB_SECRETS = [("update", "token")]
# fișierele panoului care intră în copie, pe lângă config.json și users.json (restul se refac singure)
PANEL_FILES = ["backup_jobs.json", "backup_history.json", "db_backup_history.json", "oferte.json", "autoblock.json",
               "attacks.json", "traffic_daily.json", "audit.log", "alerts_history.json", "memtest_history.json",
               "speedtest.json"]
PANEL_RE = re.compile(r"wallpaper\.[a-z0-9]{2,5}")
# ce rămâne de pe serverul actual la restaurare: altfel panoul ar putea porni la o adresă la care nu mai ajungi
KEEP_PANEL = ["host", "port", "tls", "cert_file", "key_file", "secure_cookies", "public", "acl_version"]
KEEP_HUB = ["host", "port", "tls", "cert_file", "key_file", "docs_dir"]
# eSurvey Dosare: dosarele OCPI, programările, evidența lucrărilor, RGI (data\\dosare.db, cu toate versiunile)
DOSARE_ENTROPY = b"eSurveyDosare/secrets/v1"
DOSARE_SECRETS = [("update", "token")]
KEEP_DOSARE = ["host", "port", "tls", "cert_file", "key_file"]

_lock = threading.Lock()
_state = {"running": False, "what": ""}


class SafeError(Exception):
    pass


# ============================================================ setări
def cfg() -> dict:
    c = {"enabled": False, "dest": "", "time": "03:30", "days": list(range(7)), "keep": 30, "hub": True, "dosare": True, "passphrase": ""}
    c.update(CONFIG.get("safecopy", {}))
    return c


def _dest(d: str) -> Path:
    from . import files
    if not d.strip():
        raise SafeError("Alege dosarul în care se salvează copiile.")
    try:
        p = files.safe_path(d.strip())
        files.guard_write(p)
    except files.FileError as e:
        raise SafeError(str(e))
    return p


def save_cfg(d: dict) -> None:
    c = cfg()
    at = str(d.get("time", c["time"]))
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
        raise SafeError("Ora trebuie în format HH:MM.")
    days = sorted({int(x) for x in d.get("days", c["days"]) if 0 <= int(x) <= 6})
    if not days:
        raise SafeError("Alege cel puțin o zi.")
    pw = str(d.get("passphrase") or "")
    if pw and len(pw) < MIN_PASS:
        raise SafeError(f"Parola copiilor trebuie să aibă minim {MIN_PASS} caractere.")
    pw = pw or c["passphrase"]
    if not pw:
        raise SafeError("Alege o parolă pentru copii: fără ea, copiile nu pot fi criptate.")
    c.update(enabled=bool(d.get("enabled", c["enabled"])), dest=str(_dest(str(d.get("dest", c["dest"])))), time=at, days=days,
             keep=max(1, min(int(d.get("keep", c["keep"])), 365)), hub=bool(d.get("hub", c["hub"])), dosare=bool(d.get("dosare", c["dosare"])), passphrase=pw,
             changed=datetime.now().isoformat(timespec="seconds"))
    CONFIG["safecopy"] = c
    save_config(CONFIG)


def history() -> list:
    return read_json(HISTORY_FILE, [])


def archives() -> list[dict]:
    d = cfg()["dest"]
    try:
        found = [p for p in Path(d).iterdir() if NAME_RE.fullmatch(p.name) and p.is_file()] if d else []
    except OSError:
        return []
    return [{"name": p.name, "size": p.stat().st_size,
             "created": datetime.strptime(p.name[7:24], "%Y-%m-%d_%H%M%S").isoformat(timespec="minutes")}
            for p in sorted(found, key=lambda p: p.name, reverse=True)][:400]


def status() -> dict:
    c = cfg()
    pw = c.pop("passphrase")              # nu ajunge niciodată în browser
    same = bool(c["dest"]) and os.path.splitdrive(c["dest"])[0].lower() == os.path.splitdrive(str(DATA_DIR))[0].lower()
    return {"config": c, "has_passphrase": bool(pw), "same_disk": same, "archives": archives(), "history": history()[:30],
            "state": dict(_state), "min_pass": MIN_PASS}


# ============================================================ criptare
def _key(passphrase: str, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return Scrypt(salt=salt, length=32, n=2 ** 17, r=8, p=1).derive(passphrase.encode())


def seal(data: bytes, passphrase: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    return MAGIC + salt + nonce + AESGCM(_key(passphrase, salt)).encrypt(nonce, data, MAGIC + salt)


def unseal(blob: bytes, passphrase: str) -> bytes:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if not blob.startswith(MAGIC) or len(blob) < 52:
        raise SafeError("Fișierul nu este o copie a setărilor Server Manager sau este incomplet.")
    salt, nonce = blob[8:24], blob[24:36]
    try:
        return AESGCM(_key(passphrase, salt)).decrypt(nonce, blob[36:], MAGIC + salt)
    except InvalidTag:
        raise SafeError("Parolă greșită sau fișier deteriorat.")


# ============================================================ adunarea datelor
def _load(path: Path):
    """JSON citit strict: un fișier stricat oprește copia, nu intră în ea ca fiind gol."""
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise SafeError(f"Nu pot citi {path.name}: {e}")


def _reveal(value, what: str, entropy: bytes | None = None):
    out = secretbox.reveal(value, entropy)
    if value and not out:
        raise SafeError(f"Nu pot decripta {what}; copia ar fi incompletă. Salvează din nou acel secret în setări.")
    return out


def _open_secrets(conf: dict, users: dict, paths: list, who: str, entropy: bytes | None = None):
    for p in paths:
        secretbox._walk(conf, p, lambda v, p=p: _reveal(v, f"{who}: {'.'.join(p)}", entropy))
    for name, u in users.items():
        if isinstance(u, dict) and u.get("totp"):
            u["totp"] = _reveal(u["totp"], f"{who}: codul 2FA al lui {name}", entropy)


def _dump(d) -> bytes:
    return json.dumps(d, ensure_ascii=False, indent=2).encode()


# fișierele de lucru ale bazei SQLite: într-o copie ar strica baza la restaurare
_DB_SIDE = ("-journal", "-wal", "-shm")


def _hub_skip(rel: Path) -> bool:
    return (rel.suffix in (".log", ".tmp") and rel.name != "audit.log") or rel.parts[0] == "inainte_de_restaurare" \
        or rel.name.endswith(_DB_SIDE) or rel.parts[:2] == ("documente", "_primire")


def _is_docs(rel: Path) -> bool:
    return rel.parts[0] == "documente" or rel.parts[0].startswith("documente.db")


def _read_db(p: Path) -> bytes:
    """Copie coerentă a unei baze SQLite folosite chiar acum de Hub (o citire simplă ar putea prinde o scriere la jumătate)."""
    import sqlite3
    tmp = DATA_DIR / f"copie_{secrets.token_hex(4)}.tmp"
    try:
        src, dst = sqlite3.connect(p, timeout=60), sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        return tmp.read_bytes()
    except sqlite3.Error as e:
        raise SafeError(f"Nu pot copia baza {p.name} a Hub-ului: {e}")
    finally:
        tmp.unlink(missing_ok=True)


def _dosare_skip(rel: Path) -> bool:
    # copiile zilnice din data\\copii sunt deja în baza de date (toate versiunile); public.json îl rescrie panoul
    return _hub_skip(rel) or rel.parts[0] == "copii" or rel.name in ("public.json", "crash.log")


def _collect_dosare(out: dict, man: dict) -> int:
    from .dosare import APP
    d = APP.find_dir()
    if not d:
        return 0
    data, total = Path(d) / "data", 0
    conf, users = _load(data / "config.json"), _load(data / "users.json")
    _open_secrets(conf, users, DOSARE_SECRETS, "eSurvey Dosare", DOSARE_ENTROPY)
    for p in sorted(data.rglob("*")):
        rel = p.relative_to(data)
        if not p.is_file() or p.is_symlink() or _dosare_skip(rel) or rel.name in ("config.json", "users.json"):
            continue
        try:
            out[f"dosare/{rel.as_posix()}"] = b = _read_db(p) if rel.suffix == ".db" else p.read_bytes()
        except FileNotFoundError:
            continue
        total += len(b)
    out["dosare/config.json"], out["dosare/users.json"] = _dump(conf), _dump(users)
    man.update(dosare_version=APP.version_on_disk(d), dosare_accounts=sorted(users))
    return total


def collect(with_hub: bool, with_dosare: bool = False) -> tuple[dict, dict]:
    """(manifest, {cale în arhivă: conținut}) — secretele sunt în clar, deci rezultatul rămâne doar în memorie."""
    from . import hub, updater
    out, total = {}, 0
    conf, users = _load(CONFIG_FILE), _load(USERS_FILE)
    if not users:
        raise SafeError("Nu am găsit conturile panoului (users.json).")
    _open_secrets(conf, users, secretbox.CONFIG_SECRETS, "panou")
    out["panou/config.json"], out["panou/users.json"] = _dump(conf), _dump(users)
    for p in sorted(DATA_DIR.iterdir()):
        if p.is_file() and (p.name in PANEL_FILES or PANEL_RE.fullmatch(p.name)):
            out[f"panou/{p.name}"] = p.read_bytes()
    man = {"format": 1, "created": datetime.now().isoformat(timespec="seconds"), "panel_version": updater.current_version(),
           "accounts": sorted(users), "hub_version": "", "hub_accounts": [], "hub_chats": 0, "hub_docs": 0, "note": "",
           "dosare_version": "", "dosare_accounts": []}
    d = hub.find_dir() if with_hub else None
    if d:
        data = Path(d) / "data"
        hconf, husers = _load(data / "config.json"), _load(data / "users.json")
        _open_secrets(hconf, husers, HUB_SECRETS, "AI Hub", HUB_ENTROPY)
        found = [(p, p.relative_to(data)) for p in sorted(data.rglob("*")) if p.is_file() and not p.is_symlink()]
        docs = hub.docs_root(d)
        if docs != data:                  # documentele stau în alt dosar: în copie au aceleași nume ca în data\\
            found = [x for x in found if not _is_docs(x[1])]
            if not docs.is_dir():
                raise SafeError(f"Dosarul documentelor din AI Hub nu e disponibil: {docs}")
            found += [(p, p.relative_to(docs)) for p in [docs / "documente.db", *sorted((docs / "documente").rglob("*"))] if p.is_file() and not p.is_symlink()]
        found = [(p, rel) for p, rel in found if not _hub_skip(rel)]
        size = 0
        for p, rel in found:
            try:
                size += p.stat().st_size if _is_docs(rel) else 0
            except FileNotFoundError:
                pass
        # documentele prea mari nu opresc copia conturilor și a conversațiilor; lipsa lor apare lângă copie
        with_docs = size <= MAX_DOCS
        man["hub_docs"] = size if with_docs else 0
        if not with_docs:
            man["note"] = f"fără documentele din AI Hub ({size / 1024 ** 3:.1f} GB, peste limita de {MAX_DOCS // 1024 ** 3} GB)"
        # baza înaintea fișierelor: un document încărcat între timp e cel mult un fișier în plus, nu unul lipsă
        for p, rel in sorted(found, key=lambda x: x[1].suffix != ".db"):
            if _is_docs(rel) and not with_docs:
                continue
            try:
                out[f"hub/{rel.as_posix()}"] = b = _read_db(p) if rel.suffix == ".db" else p.read_bytes()
            except FileNotFoundError:
                continue                  # șters chiar acum
            total += len(b)
            if total > MAX_BYTES:
                raise SafeError("Datele eSurvey AI Hub depășesc 2 GB; copia setărilor nu e potrivită pentru atât.")
        out["hub/config.json"], out["hub/users.json"] = _dump(hconf), _dump(husers)
        man.update(hub_version=(Path(d) / "VERSION").read_text(encoding="utf-8").strip(), hub_accounts=sorted(husers),
                   hub_chats=sum(1 for k in out if k.startswith("hub/chats/") and k.endswith(".json")))
    if with_dosare:
        total += _collect_dosare(out, man)
        if total > MAX_BYTES:
            raise SafeError("Datele depășesc 2 GB; copia setărilor nu e potrivită pentru atât.")
    return man, out


def _pack(man: dict, items: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("manifest.json", _dump(man))
        for name, data in items.items():
            z.writestr(name, data)
    return buf.getvalue()


def _unpack(blob: bytes, passphrase: str) -> tuple[dict, dict]:
    with zipfile.ZipFile(io.BytesIO(unseal(blob, passphrase))) as z:
        if sum(i.file_size for i in z.infolist()) > 2 * MAX_BYTES:
            raise SafeError("Copia este neobișnuit de mare; nu o deschid.")
        items = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}      # read verifică și CRC-ul
    man = json.loads(items.pop("manifest.json", b"{}"))
    if man.get("format") != 1:
        raise SafeError("Copia a fost făcută de o versiune mai nouă a panoului. Actualizează întâi panoul.")
    return man, items


# ============================================================ creare
def _begin(what: str):
    with _lock:
        if _state["running"]:
            raise SafeError("O copie sau o restaurare rulează deja; încearcă după ce se termină.")
        _state.update(running=True, what=what)


def _end():
    with _lock:
        _state.update(running=False, what="")


def _create(trigger: str) -> dict:
    c, start = cfg(), time.time()
    entry = {"time": datetime.now().isoformat(timespec="seconds"), "trigger": trigger, "status": "error", "error": "",
             "file": "", "size": 0, "files": 0}
    tmp = None
    try:
        if not c["passphrase"]:
            raise SafeError("Nu este setată parola copiilor (sau nu mai poate fi decriptată). Scrie-o din nou.")
        dest = _dest(c["dest"])
        dest.mkdir(parents=True, exist_ok=True)
        man, items = collect(c["hub"], c["dosare"])
        target = dest / f"setari_{datetime.now():%Y-%m-%d_%H%M%S}.smsafe"
        tmp = target.with_suffix(".partial")
        with open(tmp, "wb") as f:
            f.write(seal(_pack(man, items), c["passphrase"]))
            f.flush()
            os.fsync(f.fileno())
        # recitim fișierul de pe disc și îl deschidem cu parola: abia atunci copia e considerată bună
        man2, items2 = _unpack(tmp.read_bytes(), c["passphrase"])
        if (man2, items2) != (man, items):
            raise SafeError("Verificarea copiei a eșuat: conținutul recitit de pe disc diferă.")
        os.replace(tmp, target)
        for old in archives()[c["keep"]:]:
            (dest / old["name"]).unlink(missing_ok=True)
        entry.update(status="ok", file=target.name, size=target.stat().st_size, files=len(items), hub=bool(man["hub_version"]),
                     dosare=bool(man["dosare_version"]), note=man["note"])
    except Exception as e:  # noqa: BLE001 — orice motiv trebuie să ajungă în istoric și în alertă
        entry["error"] = str(e) or type(e).__name__
        if tmp:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
    entry["duration"] = round(time.time() - start, 1)
    update_json(HISTORY_FILE, [], lambda h: ([entry] + h)[:200])
    return entry


def run(trigger: str = "manual") -> dict:
    _begin("copie")
    try:
        return _create(trigger)
    finally:
        _end()


# ============================================================ restaurare
def _read_archive(name: str, passphrase: str) -> tuple[dict, dict]:
    if not NAME_RE.fullmatch(name or ""):
        raise SafeError("Nume de fișier invalid.")
    c = cfg()
    pw = passphrase or c["passphrase"]
    if not pw:
        raise SafeError("Scrie parola copiei.")
    try:
        p = _dest(c["dest"]) / name
        if p.stat().st_size > MAX_BYTES * 2:
            raise SafeError("Copia este neobișnuit de mare; nu o deschid.")
        return _unpack(p.read_bytes(), pw)
    except OSError as e:
        raise SafeError(f"Nu pot citi copia: {e}")


def inspect(name: str, passphrase: str = "") -> dict:
    from . import hub
    from .dosare import APP
    man, items = _read_archive(name, passphrase)
    return {**man, "files": len(items), "hub_installed": bool(hub.find_dir()), "has_hub": bool(man.get("hub_version")),
            "dosare_installed": bool(APP.find_dir()), "has_dosare": bool(man.get("dosare_version"))}


def _safe_rel(name: str) -> bool:
    p = PurePosixPath(name)
    return not p.is_absolute() and ".." not in p.parts and "\\" not in name and ":" not in name and bool(p.parts)


def _write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _set_aside(files: list[Path], base: Path):
    """Fișierele care vor fi înlocuite sunt păstrate în «inainte_de_restaurare» (doar ultima restaurare)."""
    old = base / "inainte_de_restaurare"
    shutil.rmtree(old, ignore_errors=True)
    for f in files:
        if f.is_file():
            to = old / f.relative_to(base)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, to)


def _merge(new: dict, current: dict, keep: list) -> dict:
    out = {k: v for k, v in new.items() if k not in keep}
    out.update({k: current[k] for k in keep if k in current})
    return out


def _restore_panel(items: dict):
    conf, users = json.loads(items["panou/config.json"]), json.loads(items["panou/users.json"])
    if not isinstance(conf, dict) or not isinstance(users, dict) or not users:
        raise SafeError("Copia nu conține niciun cont al panoului.")
    extra = {n[6:]: b for n, b in items.items()
             if n.startswith("panou/") and (n[6:] in PANEL_FILES or PANEL_RE.fullmatch(n[6:]))}
    _set_aside([CONFIG_FILE, USERS_FILE] + [DATA_DIR / n for n in extra], DATA_DIR)
    # jurnalul actual nu se pierde: cel din copie se pune lângă el
    if "audit.log" in extra:
        extra["audit_din_copie.log"] = extra.pop("audit.log")
    for n, b in extra.items():
        _write(DATA_DIR / n, b)
    write_json(USERS_FILE, secretbox.users_for_disk(users))
    new = _merge(conf, dict(CONFIG), KEEP_PANEL)
    for k in [k for k in CONFIG if k not in new]:
        CONFIG.pop(k, None)
    CONFIG.update(new)
    save_config(CONFIG)


def _hub_task(verb: str):
    if IS_WINDOWS:
        from .winops import ps
        ps(f"{verb}-ScheduledTask -TaskName 'eSurveyAIHub' -ErrorAction Stop", timeout=60)


def _hub_wait_stopped(sec: int = 30):
    from . import hub
    end = time.time() + sec
    while hub.overview().get("running"):
        if time.time() > end:
            raise SafeError("eSurvey AI Hub nu s-a oprit; datele lui nu au fost schimbate.")
        time.sleep(1)


def _restore_hub(items: dict, d: str):
    from . import hub
    data = Path(d) / "data"
    new = {n[4:]: b for n, b in items.items() if n.startswith("hub/")}
    if not all(_safe_rel(n) for n in new) or "config.json" not in new or "users.json" not in new:
        raise SafeError("Datele Hub-ului din copie nu sunt valide.")
    hub._watch["paused"] = True           # supraveghetorul nu trebuie să-l repornească între timp
    try:
        _hub_task("Stop")
        try:
            _hub_wait_stopped()
            docs = hub.docs_root(d)

            def at(n: str) -> Path:
                return (docs if _is_docs(Path(n)) else data) / n
            _set_aside([data / n for n in new if at(n) == data / n], data)
            if docs != data:
                _set_aside([at(n) for n in new if _is_docs(Path(n))], docs)
            conf = _merge(json.loads(new.pop("config.json")), _load(data / "config.json"), KEEP_HUB)
            users = json.loads(new.pop("users.json"))
            for p in HUB_SECRETS:
                secretbox._walk(conf, p, lambda v: secretbox.protect(v, HUB_ENTROPY))
            for u in users.values():
                if isinstance(u, dict) and u.get("totp"):
                    u["totp"] = secretbox.protect(u["totp"], HUB_ENTROPY)
            if "audit.log" in new:
                new["audit_din_copie.log"] = new.pop("audit.log")
            for n, b in new.items():
                if n.endswith(".db"):          # un jurnal rămas de la baza veche ar strica-o pe cea restaurată
                    for s in _DB_SIDE:
                        at(n + s).unlink(missing_ok=True)
                _write(at(n), b)
            _write(data / "users.json", _dump(users))
            _write(data / "config.json", _dump(conf))
        finally:
            _hub_task("Start")
    finally:
        hub._watch["paused"] = False


def _restore_dosare(items: dict, d: str):
    from .dosare import APP
    data = Path(d) / "data"
    new = {n[7:]: b for n, b in items.items() if n.startswith("dosare/")}
    if not all(_safe_rel(n) for n in new) or "config.json" not in new or "users.json" not in new or "dosare.db" not in new:
        raise SafeError("Datele eSurvey Dosare din copie nu sunt valide.")
    APP._watch["paused"] = True           # supraveghetorul nu trebuie să o repornească între timp
    try:
        if IS_WINDOWS:
            APP.run_task("Stop")
        try:
            try:
                APP.wait_stopped()
            except Exception as e:  # noqa: BLE001
                raise SafeError(str(e))
            _set_aside([data / n for n in new], data)
            conf = _merge(json.loads(new.pop("config.json")), _load(data / "config.json"), KEEP_DOSARE)
            users = json.loads(new.pop("users.json"))
            for p in DOSARE_SECRETS:
                secretbox._walk(conf, p, lambda v: secretbox.protect(v, DOSARE_ENTROPY))
            for u in users.values():
                if isinstance(u, dict) and u.get("totp"):
                    u["totp"] = secretbox.protect(u["totp"], DOSARE_ENTROPY)
            if "audit.log" in new:
                new["audit_din_copie.log"] = new.pop("audit.log")
            for n, b in new.items():
                if n.endswith(".db"):
                    for s in _DB_SIDE:
                        (data / (n + s)).unlink(missing_ok=True)
                _write(data / n, b)
            _write(data / "users.json", _dump(users))
            _write(data / "config.json", _dump(conf))
        finally:
            if IS_WINDOWS:
                APP.run_task("Start")
            APP.sync()                    # accesul din internet rămâne cel de acum, nu cel din copie
    finally:
        APP._watch["paused"] = False


def restore(name: str, passphrase: str, panel: bool, with_hub: bool, with_dosare: bool = False) -> dict:
    """Restaurează ce s-a cerut. Întoarce {panel, hub, dosare}; după panou, ruta repornește procesul."""
    from . import hub
    from .dosare import APP
    if not panel and not with_hub and not with_dosare:
        raise SafeError("Alege ce restaurezi: setările panoului, datele Hub-ului, ale eSurvey Dosare sau mai multe.")
    _begin("restaurare")
    try:
        man, items = _read_archive(name, passphrase)
        d = None
        if with_hub:                      # verificările se fac înainte de orice scriere
            if not man.get("hub_version"):
                raise SafeError("Copia nu conține datele eSurvey AI Hub.")
            d = hub.find_dir()
            if not d:
                raise SafeError("eSurvey AI Hub nu e instalat. Instalează-l din AI → eSurvey AI Hub, apoi restaurează-i datele.")
            if hub.busy():
                raise SafeError("eSurvey AI Hub se instalează sau se actualizează acum; încearcă după ce termină.")
        dd = None
        if with_dosare:
            if not man.get("dosare_version"):
                raise SafeError("Copia nu conține datele eSurvey Dosare.")
            dd = APP.find_dir()
            if not dd:
                raise SafeError("eSurvey Dosare nu e instalat. Instalează-l din Aplicații → eSurvey Dosare, apoi restaurează-i datele.")
            if APP.busy():
                raise SafeError("eSurvey Dosare se instalează sau se actualizează acum; încearcă după ce termină.")
        if with_hub:
            _restore_hub(items, d)
        if with_dosare:
            _restore_dosare(items, dd)
        if panel:
            _restore_panel(items)
        return {"panel": panel, "hub": with_hub, "dosare": with_dosare}
    finally:
        _end()


# ============================================================ planificator
def start_scheduler():
    def loop():
        fired = ""
        while True:
            try:
                c, now = cfg(), datetime.now()
                key = f"{now:%Y-%m-%d %H:%M}"
                if c["enabled"] and now.weekday() in c["days"] and f"{now:%H:%M}" == c["time"] and fired != key:
                    fired = key
                    run("programat")
            except Exception as e:  # noqa: BLE001 — planificatorul nu are voie să moară; rularea ratată dă alertă
                import logging
                logging.getLogger("servermanager").warning("copia setărilor nu a pornit: %r", e)
            time.sleep(20)
    threading.Thread(target=loop, daemon=True, name="safecopy").start()
