"""Copia de siguranță a panoului, criptată cu o parolă aleasă de utilizator: setări, conturi, site-ul firmei, un inventar
al Windows-ului și ARK Manager (programul și setările; lumile au backup-ul lor). Lângă ea se scrie kitul de reinstalare.

eSurvey AI Hub (de la 0.11.0) și eSurvey Dosare (de la 1.3.0) își fac singure copiile; starea lor: appbackup.py. ARK Manager și-o face și el
(de la 932df42), dar rămâne și în copia panoului până e probată pe server. Datele Hub-ului și Dosarelor din
copiile vechi ale panoului se pot restaura în continuare de aici.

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
HUB_ENTROPY = b"eSurveyAIHub/secrets/v1"
HUB_SECRETS = [("update", "token")]
# fișierele panoului care intră în copie, pe lângă config.json și users.json (restul se refac singure)
PANEL_FILES = ["backup_jobs.json", "backup_history.json", "db_backup_history.json", "oferte.json", "autoblock.json",
               "attacks.json", "traffic_daily.json", "audit.log", "alerts_history.json", "memtest_history.json",
               "speedtest.json"]
# ARK Manager nu are copie proprie pentru conturi și setări; din dosarul lui se iau doar acestea (nu serverele de joc)
ARK_DIRS, ARK_FILES = ("src", "public", "data"), ("package.json", "package-lock.json", "README.md", "version.txt", "service.bat", "start.bat", "start-as-admin.bat")
ARK_SKIP = ("logs", "updates", "root", "inainte_de_restaurare", "restore-previous")   # din data\\: jurnale, versiuni descărcate, jocul, date puse deoparte
MAX_PART = 200 * 1024 ** 2                                                # site-ul, respectiv ARK Manager
PANEL_RE = re.compile(r"wallpaper\.[a-z0-9]{2,5}")
# ce rămâne de pe serverul actual la restaurare: altfel panoul ar putea porni la o adresă la care nu mai ajungi
KEEP_PANEL = ["host", "port", "tls", "cert_file", "key_file", "secure_cookies", "public", "acl_version"]
KEEP_HUB = ["host", "port", "tls", "cert_file", "key_file", "docs_dir", "backup"]      # backup: altfel o copie veche ar opri copia pe care și-o face aplicația
# eSurvey Dosare: dosarele OCPI, programările, evidența lucrărilor, RGI (data\\dosare.db, cu toate versiunile)
DOSARE_ENTROPY = b"eSurveyDosare/secrets/v1"
DOSARE_SECRETS = [("update", "token")]
KEEP_DOSARE = ["host", "port", "tls", "cert_file", "key_file", "backup"]

_lock = threading.Lock()
_state = {"running": False, "what": ""}


class SafeError(Exception):
    pass


# ============================================================ setări
def cfg() -> dict:
    c = {"enabled": False, "dest": "", "time": "03:30", "days": list(range(7)), "keep": 30, "passphrase": ""}
    c.update(CONFIG.get("safecopy", {}))
    for k in ("hub", "dosare"):           # opțiuni vechi: aplicațiile își fac singure copiile
        c.pop(k, None)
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
             keep=max(1, min(int(d.get("keep", c["keep"])), 365)), passphrase=pw,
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
    from . import appbackup
    c = cfg()
    pw = c.pop("passphrase")              # nu ajunge niciodată în browser
    same = bool(c["dest"]) and os.path.splitdrive(c["dest"])[0].lower() == os.path.splitdrive(str(DATA_DIR))[0].lower()
    return {"config": c, "has_passphrase": bool(pw), "same_disk": same, "archives": archives(), "history": history()[:30], "apps": [x.read() for x in appbackup.ALL.values()],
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


def _reveal(value, what: str):
    out = secretbox.reveal(value)
    if value and not out:
        raise SafeError(f"Nu pot decripta {what}; copia ar fi incompletă. Salvează din nou acel secret în setări.")
    return out


def _open_secrets(conf: dict, users: dict):
    for p in secretbox.CONFIG_SECRETS:
        secretbox._walk(conf, p, lambda v, p=p: _reveal(v, f"panou: {'.'.join(p)}"))
    for name, u in users.items():
        if isinstance(u, dict) and u.get("totp"):
            u["totp"] = _reveal(u["totp"], f"panou: codul 2FA al lui {name}")


def _dump(d) -> bytes:
    return json.dumps(d, ensure_ascii=False, indent=2).encode()


# fișierele de lucru ale bazei SQLite: într-o copie ar strica baza la restaurare
_DB_SIDE = ("-journal", "-wal", "-shm")


def _is_docs(rel: Path) -> bool:
    return rel.parts[0] == "documente" or rel.parts[0].startswith("documente.db")


def _collect_dir(out: dict, key: str, files: list, base: Path) -> str:
    """Adaugă fișierele sub key/. Întoarce o observație dacă sunt prea mari; un fișier șters între timp se sare."""
    got, total = {}, 0
    for p in files:
        try:
            total += p.stat().st_size
            if total > MAX_PART:
                return f"{base} depășește {MAX_PART // 1024 ** 2} MB și nu a fost inclus"
            got[f"{key}/{p.relative_to(base).as_posix()}"] = p.read_bytes()
        except FileNotFoundError:
            continue
    out.update(got)
    return ""


def _ark_files(d: Path) -> list:
    out = [d / f for f in ARK_FILES if (d / f).is_file()]
    for top in ARK_DIRS:
        for p in sorted((d / top).rglob("*")):
            rel = p.relative_to(d / top)
            if p.is_file() and not p.is_symlink() and p.suffix != ".tmp" and not (top == "data" and rel.parts[0] in ARK_SKIP):
                out.append(p)
    return out


def _collect_rest(out: dict, man: dict):
    """Site-ul, ARK Manager și inventarul Windows. O problemă aici se vede ca observație, nu oprește copia panoului."""
    from . import ark, reinstall, website
    notes = []
    root = website.root_dir()
    if (root / "index.html").is_file():
        notes.append(_collect_dir(out, "site", [p for p in sorted(root.rglob("*")) if p.is_file() and not p.is_symlink()], root))
        man["site"] = "site/index.html" in out
    try:
        d = ark.find_dir()
        if d and (Path(d) / "data" / "config.json").is_file():
            conf = _load(Path(d) / "data" / "config.json")          # stricat? atunci nu se salvează peste cele bune, în tăcere
            notes.append(_collect_dir(out, "ark", _ark_files(Path(d)), Path(d)))
            man.update(ark="ark/data/config.json" in out, ark_dir=d, ark_servers=len(conf.get("servers") or []))
    except (SafeError, OSError) as e:
        notes.append(f"ARK Manager nu a fost inclus: {e}")
    try:
        inv = reinstall.inventory()
    except Exception as e:  # noqa: BLE001
        inv = {}
        notes.append(f"fără inventarul Windows: {str(e)[:150]}")
    if inv:
        out["windows.json"] = _dump(inv)
    man["note"] = "; ".join(n for n in notes if n)


def collect() -> tuple[dict, dict]:
    """(manifest, {cale în arhivă: conținut}) — secretele sunt în clar, deci rezultatul rămâne doar în memorie."""
    from . import updater
    out = {}
    conf, users = _load(CONFIG_FILE), _load(USERS_FILE)
    if not users:
        raise SafeError("Nu am găsit conturile panoului (users.json).")
    _open_secrets(conf, users)
    out["panou/config.json"], out["panou/users.json"] = _dump(conf), _dump(users)
    for p in sorted(DATA_DIR.iterdir()):
        if p.is_file() and (p.name in PANEL_FILES or PANEL_RE.fullmatch(p.name)):
            out[f"panou/{p.name}"] = p.read_bytes()
    man = {"format": 1, "created": datetime.now().isoformat(timespec="seconds"), "panel_version": updater.current_version(),
           "accounts": sorted(users), "note": "", "site": False, "ark": False, "ark_dir": "", "ark_servers": 0}
    _collect_rest(out, man)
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
        man, items = collect()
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
        entry.update(status="ok", file=target.name, size=target.stat().st_size, files=len(items), note=man["note"], site=man["site"], ark=man["ark"])
        try:
            from . import reinstall
            reinstall.write_kit(dest, json.loads(items.get("windows.json", b"{}")))
        except Exception as e:  # noqa: BLE001 — copia e bună și fără kit
            entry["note"] = "; ".join(x for x in (entry["note"], f"kitul de reinstalare nu a fost scris: {str(e)[:200]}") if x)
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
            "dosare_installed": bool(APP.find_dir()), "has_dosare": bool(man.get("dosare_version")), "has_site": bool(man.get("site")), "has_ark": bool(man.get("ark")),
            "windows": json.loads(items.get("windows.json", b"{}"))}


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


def _restore_panel(items: dict, created: str = "", fresh: bool = False):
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
    CONFIG.pop("reinstall", None)         # lista de pași a unei reinstalări mai vechi, prinsă în copie
    save_config(CONFIG)
    from . import reinstall
    reinstall.restored(json.loads(items.get("windows.json", b"{}")), conf, created, fresh)
    _restore_site(items)


def _restore_site(items: dict):
    from . import website
    new = {n[5:]: b for n, b in items.items() if n.startswith("site/")}
    if "index.html" not in new or not all(_safe_rel(n) for n in new):
        return
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, b in new.items():
            z.writestr(n, b)
    root = website.root_dir()
    root.parent.mkdir(parents=True, exist_ok=True)
    website._snapshot("inainte-de-restaurare")
    website._extract_to_root(buf.getvalue())


def ark_running() -> bool:
    from . import ark, arksetup
    d = ark.find_dir()
    try:
        port = json.loads((Path(d) / "data" / "config.json").read_text(encoding="utf-8-sig"))["panel"]["port"] if d else 0
    except (OSError, ValueError, KeyError, TypeError):
        port = 0
    return bool(port) and arksetup.listening(arksetup._port(port, 8080))


def _restore_ark(items: dict, d: Path):
    """Pune la loc managerul ARK în dosarul în care era. Programul se scrie doar dacă lipsește; datele, întotdeauna."""
    from . import ark
    new = {n[4:]: b for n, b in items.items() if n.startswith("ark/")}
    if "data/config.json" not in new or not all(_safe_rel(n) for n in new):
        raise SafeError("Datele ARK Manager din copie nu sunt valide.")
    data = d / "data"
    data.mkdir(parents=True, exist_ok=True)
    if IS_WINDOWS:                        # înainte de a scrie: configurația are parole și chei necriptate
        from .hardening import ADMINS, SYSTEM, _icacls
        _icacls(str(data), "/inheritance:r", "/grant:r", f"{SYSTEM}:(OI)(CI)F", f"{ADMINS}:(OI)(CI)F", "/Q")
    mine = {n[5:]: b for n, b in new.items() if n.startswith("data/")}
    _set_aside([data / n for n in mine], data)
    if not ark._valid(d):
        for n, b in new.items():
            if not n.startswith("data/"):
                _write(d / n, b)
    for n, b in mine.items():
        _write(data / n, b)
    CONFIG["ark"] = {**CONFIG.get("ark", {}), "dir": str(d)}
    save_config(CONFIG)
    ark.forget()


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


def restore(name: str, passphrase: str, panel: bool, with_hub: bool, with_dosare: bool = False, with_ark: bool = False) -> dict:
    """Restaurează ce s-a cerut. Întoarce {panel, hub, dosare, ark}; după panou, ruta repornește procesul."""
    from . import appbackup, hub
    from .dosare import APP
    if not (panel or with_hub or with_dosare or with_ark):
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
            if appbackup.HUB.copying():
                raise SafeError("eSurvey AI Hub își face acum copia de siguranță; încearcă după ce termină.")
        dd = None
        if with_dosare:
            if not man.get("dosare_version"):
                raise SafeError("Copia nu conține datele eSurvey Dosare.")
            dd = APP.find_dir()
            if not dd:
                raise SafeError("eSurvey Dosare nu e instalat. Instalează-l din Aplicații → eSurvey Dosare, apoi restaurează-i datele.")
            if APP.busy():
                raise SafeError("eSurvey Dosare se instalează sau se actualizează acum; încearcă după ce termină.")
            if appbackup.DOSARE.copying():
                raise SafeError("eSurvey Dosare își face acum copia de siguranță; încearcă după ce termină.")
        if with_ark:
            if not man.get("ark") or not re.match(r"([A-Za-z]:\\|/)", str(man.get("ark_dir") or "")):
                raise SafeError("Copia nu conține ARK Manager.")
            if ark_running():
                raise SafeError("ARK Manager rulează. Oprește-l din panoul lui (Stop manager), apoi restaurează.")
            if not Path(Path(man["ark_dir"]).anchor).exists():
                raise SafeError(f"Discul lui {man['ark_dir']} nu există pe acest server. Dă discului litera de dinainte.")
        if with_hub:
            _restore_hub(items, d)
        if with_dosare:
            _restore_dosare(items, dd)
        if panel:
            _restore_panel(items, str(man.get("created") or ""))
        if with_ark:                      # după panou: setările lui le-ar înlocui pe cele scrise aici
            _restore_ark(items, Path(man["ark_dir"]))
        return {"panel": panel, "hub": with_hub, "dosare": with_dosare, "ark": with_ark}
    finally:
        _end()


def restore_file(path: Path, passphrase: str) -> dict:
    """Din instalare.ps1, pe un Windows nou: panoul nu rulează încă și nu are setări. Întoarce manifestul copiei."""
    try:
        man, items = _unpack(path.read_bytes(), passphrase)
    except OSError as e:
        raise SafeError(f"Nu pot citi copia: {e}") from None
    _restore_panel(items, str(man.get("created") or ""), fresh=True)
    return man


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
