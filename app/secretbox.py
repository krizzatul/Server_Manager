"""Secretele salvate pe disc (S05): pe Windows sunt criptate cu DPAPI, cheia mașinii.

Ce protejează: un fișier config.json/users.json copiat de pe server (într-un backup, pe un stick, trimis din greșeală)
nu mai conține secretele în clar; se pot decripta doar pe BLADE. Pe server, accesul la fișiere e restrâns separat
prin drepturile Windows (hardening.py) doar la SYSTEM și Administratori.
Valorile criptate încep cu „dpapi:”; cele vechi, în clar, sunt citite normal și criptate la următoarea salvare.
"""
import base64
import ctypes
import logging
import sys
import time

PREFIX = "dpapi:"
_ENTROPY = b"ServerManager/secrets/v1"
_LOCAL_MACHINE, _UI_FORBIDDEN = 0x4, 0x1
log = logging.getLogger("servermanager")

# căile secretelor în config.json
CONFIG_SECRETS = [("update", "token"), ("hub", "token"), ("idrac", "password"), ("db", "password"),
                  ("alerts", "discord", "webhook"), ("alerts", "email", "password"), ("safecopy", "passphrase")]


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(b: bytes):
    buf = ctypes.create_string_buffer(b, len(b))
    return _Blob(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


NO_ENTROPY = b"\0fara"           # pentru secretele altor aplicații care nu folosesc entropie suplimentară


def _call(protect_: bool, data: bytes, entropy: bytes | None = None) -> bytes:
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    src, _k1 = _blob(data)
    ent, _k2 = _blob(entropy or _ENTROPY)
    ent_ref = None if entropy is NO_ENTROPY else ctypes.byref(ent)
    out = _Blob()
    if protect_:
        ok = crypt32.CryptProtectData(ctypes.byref(src), None, ent_ref, None, None,
                                      _LOCAL_MACHINE | _UI_FORBIDDEN, ctypes.byref(out))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(src), None, ent_ref, None, None, _UI_FORBIDDEN,
                                        ctypes.byref(out))
    if not ok:
        raise OSError(ctypes.GetLastError(), "DPAPI a refuzat operația")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


def available() -> bool:
    return sys.platform == "win32"


def opens_here(value: str) -> bool:
    """Un „dpapi:…” scris de altă aplicație, fără entropie, se poate deschide pe acest Windows? Conținutul nu se păstrează."""
    try:
        _call(False, base64.b64decode(str(value).removeprefix(PREFIX)), NO_ENTROPY)
        return True
    except (OSError, ValueError):
        return False


def works() -> bool:
    """Merge acum DPAPI pe acest Windows? O defecțiune trecătoare nu trebuie luată drept cheie străină."""
    try:
        return _call(False, _call(True, b"proba", NO_ENTROPY), NO_ENTROPY) == b"proba"
    except (OSError, ValueError):
        return False


class SecretError(OSError):
    pass


def protect(value, entropy: bytes | None = None):
    if not isinstance(value, str) or not value or value.startswith(PREFIX) or not available():
        return value
    for i in range(3):                        # o defecțiune trecătoare a Windows nu trebuie să oprească salvarea
        try:
            return PREFIX + base64.b64encode(_call(True, value.encode(), entropy)).decode()
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(0.2 * (i < 2))
    log.error("nu am putut cripta un secret: %s", err)
    raise SecretError("Windows nu a putut cripta o parolă (DPAPI), deci nu am salvat nimic: parolele nu se scriu în clar pe disc. "
                      "Încearcă din nou; dacă se repetă, repornește serverul.")


def reveal(value, entropy: bytes | None = None):
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return value
    if not available():
        log.warning("secret criptat DPAPI găsit pe alt sistem decât Windows; nu poate fi citit")
        return ""
    try:
        return _call(False, base64.b64decode(value[len(PREFIX):]), entropy).decode()
    except Exception as e:  # noqa: BLE001
        log.error("nu am putut decripta un secret (fișier mutat de pe alt server?): %s", e)
        return ""


# secretele care nu s-au putut decripta la citire (Windows reinstalat sau DPAPI indisponibil o clipă): la salvare se scrie
# la loc valoarea criptată, nu golul din memorie, altfel s-ar pierde definitiv
_unread: dict = {}


def _open(key: tuple, value):
    out = reveal(value)
    if value and not out:
        _unread[key] = value
    else:
        _unread.pop(key, None)
    return out


def _close(key: tuple, value):
    return _unread[key] if value == "" and key in _unread else protect(value)


def _walk(d: dict, path: tuple, fn):
    cur = d
    for k in path[:-1]:
        cur = cur.get(k) if isinstance(cur, dict) else None
        if not isinstance(cur, dict):
            return
    if path[-1] in cur:
        cur[path[-1]] = fn(cur[path[-1]])


def config_for_disk(cfg: dict) -> dict:
    import copy
    out = copy.deepcopy(cfg)
    for p in CONFIG_SECRETS:
        _walk(out, p, lambda v, p=p: _close(p, v))
    return out


def config_from_disk(cfg: dict) -> dict:
    for p in CONFIG_SECRETS:
        _walk(cfg, p, lambda v, p=p: _open(p, v))
    return cfg


def users_for_disk(users: dict) -> dict:
    return {u: {**v, "totp": _close(("user", u), v.get("totp"))} if isinstance(v, dict) else v for u, v in users.items()}


def users_from_disk(users: dict) -> dict:
    return {u: {**v, "totp": _open(("user", u), v.get("totp"))} if isinstance(v, dict) else v for u, v in users.items()}


def migrate():
    """La pornire: secretele rămase în clar pe disc (din versiunile vechi) sunt criptate."""
    if not available():
        return
    from .config import CONFIG, CONFIG_FILE, USERS_FILE, _read_json, save_config, write_json
    raw = _read_json(CONFIG_FILE, {})
    plain = []
    for p in CONFIG_SECRETS:
        cur = raw
        for k in p:
            cur = cur.get(k) if isinstance(cur, dict) else None
        if isinstance(cur, str) and cur and not cur.startswith(PREFIX):
            plain.append(".".join(p))
    if plain:
        try:
            save_config(CONFIG)
        except SecretError:
            return                             # rămân cum sunt, până la următoarea pornire
        log.info("secrete criptate în config.json: %s", ", ".join(plain))
    users = _read_json(USERS_FILE, {})
    if any(isinstance(v, dict) and v.get("totp") and not str(v["totp"]).startswith(PREFIX) for v in users.values()):
        try:
            write_json(USERS_FILE, users_for_disk(users))
        except SecretError:
            return
        log.info("secretele 2FA din users.json au fost criptate")
