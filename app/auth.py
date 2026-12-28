"""Autentificare: parolă (scrypt) + cod TOTP, sesiuni, limitare încercări, jurnal de audit."""
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import secrets
import threading
import time
from datetime import datetime

import pyotp
from fastapi import HTTPException, Request

from . import secretbox
from .config import AUDIT_FILE, CONFIG, DATA_DIR, USERS_FILE, read_json, write_json

SESSION_COOKIE = "sm_session"
_sessions: dict[str, dict] = {}
_failures: dict[str, list[float]] = {}
_lock = threading.Lock()
_audit_lock = threading.Lock()
_attempt_lock = threading.Lock()
log = logging.getLogger("servermanager")


# ---------- parole ----------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, h_hex = stored.split("$")
        h = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(h.hex(), h_hex)
    except Exception:
        return False


def get_users() -> dict:
    return secretbox.users_from_disk(read_json(USERS_FILE, {}))


def _save_users(users: dict):
    write_json(USERS_FILE, secretbox.users_for_disk(users))


def set_user(username: str, password: str, totp_secret: str):
    users = get_users()
    users[username] = {"password": hash_password(password), "totp": totp_secret}
    _save_users(users)


def set_totp(username: str, totp_secret: str):
    users = get_users()
    users[username]["totp"] = totp_secret
    _save_users(users)


def delete_user(username: str):
    users = get_users()
    users.pop(username, None)
    _save_users(users)


# ---------- audit ----------
AUDIT_MAX, AUDIT_KEEP = 5_000_000, 5         # jurnalul se împarte: cel curent + 5 mai vechi (cam 150.000 de rânduri)


def _rotate_audit():
    try:
        if AUDIT_FILE.stat().st_size < AUDIT_MAX:
            return
        old = [AUDIT_FILE.with_name(f"{AUDIT_FILE.name}.{i}") for i in range(1, AUDIT_KEEP + 1)]
        for a, b in list(zip(old, old[1:]))[::-1]:
            if a.exists():
                os.replace(a, b)
        os.replace(AUDIT_FILE, old[0])
    except OSError:                          # fișier deschis de altcineva: încercăm la următoarea scriere
        pass


def audit(user: str, action: str, detail: str = "", ip: str = "", ok: bool = True):
    entry = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "user": user,
        "ip": ip,
        "action": action,
        "detail": detail,
        "ok": ok,
    }
    with _audit_lock:
        _rotate_audit()
        with open(AUDIT_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_audit(limit: int = 300) -> list[dict]:
    lines = []
    for p in (AUDIT_FILE, AUDIT_FILE.with_name(AUDIT_FILE.name + ".1")):
        if len(lines) < limit:
            try:
                with open(p, "r", encoding="utf-8") as f:
                    lines = f.readlines()[len(lines) - limit:] + lines
            except OSError:
                continue
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


# ---------- serverul web din fața panoului ----------
# Caddy pune la fiecare cerere o cheie pe care o citește din data\\ (doar SYSTEM și administratorii). Fără ea, orice program de
# pe server s-ar putea da drept altă adresă, scriind singur X-Forwarded-For.
PROXY_KEY_FILE = DATA_DIR / "proxy.key"
_proxy = {"key": "", "seen": False}


def proxy_key() -> str:
    if not _proxy["key"]:
        try:
            _proxy["key"] = PROXY_KEY_FILE.read_text(encoding="ascii").strip()
        except OSError:
            pass
        if len(_proxy["key"]) < 32:
            _proxy["key"] = secrets.token_hex(32)
            PROXY_KEY_FILE.write_text(_proxy["key"], encoding="ascii")
    return _proxy["key"]


def forget_proxy():
    """Serverul web a revenit la o versiune care nu trimite cheia."""
    _proxy["seen"] = False


def from_proxy(request: Request) -> bool:
    """Cererea chiar vine de la Caddy? Cheia devine obligatorie după prima cerere care o are: un Caddy mai vechi nu o trimite."""
    given = request.headers.get("x-sm-proxy")
    if given and hmac.compare_digest(given.encode(), proxy_key().encode()):
        _proxy["seen"] = True
        return True
    if _proxy["seen"]:
        log.warning("cerere locală care se dă drept serverul web")
    return not _proxy["seen"]


# ---------- limitare încercări ----------
def client_ip(request: Request) -> str:
    direct = request.client.host if request.client else "?"
    # Doar dacă panoul ascultă exclusiv local (deci e sigur în spatele unui proxy) avem încredere în antete:
    # Caddy pune IP-ul real în X-Forwarded-For (ignorând ce trimite clientul), Cloudflare în CF-Connecting-IP.
    if CONFIG["host"] in ("127.0.0.1", "localhost") and direct in ("127.0.0.1", "::1"):
        if CONFIG.get("public", {}).get("active"):
            xff = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
            if xff:
                return xff if from_proxy(request) else direct
        cf = request.headers.get("cf-connecting-ip")
        if cf:
            return cf
    return direct


def is_locked(ip: str) -> bool:
    window = CONFIG["lockout_minutes"] * 60
    now = time.time()
    with _lock:
        attempts = [t for t in _failures.get(ip, []) if now - t < window]
        _failures[ip] = attempts
        return len(attempts) >= CONFIG["max_login_failures"]


MAX_TRACKED = 5000                  # adrese și nume ținute minte; peste atât, cele mai vechi se uită


def _trim(d: dict, keep_s: float):
    if len(d) <= MAX_TRACKED:
        return
    now = time.time()
    for k in [k for k, ts in d.items() if not ts or now - ts[-1] > keep_s]:
        del d[k]
    for k in sorted(d, key=lambda k: d[k][-1])[:max(0, len(d) - MAX_TRACKED)]:
        del d[k]


def register_failure(ip: str):
    with _lock:
        _failures.setdefault(ip, []).append(time.time())
        _trim(_failures, CONFIG["lockout_minutes"] * 60)


def clear_failures(ip: str):
    with _lock:
        _failures.pop(ip, None)


# ---------- login / sesiuni ----------
_used_codes: dict[str, float] = {}
_user_failures: dict[str, list[float]] = {}
# Pragurile se citesc din configurare (modificabile din aplicația Setări)
def _acc():
    return (CONFIG.get("account_max_failures", 10), CONFIG.get("account_window_minutes", 30) * 60,
            CONFIG.get("account_lock_minutes", 30) * 60)
LAST_LOGIN_FILE = USERS_FILE.with_name("last_login.json")


KNOWN_FILE = USERS_FILE.with_name("known_ips.json")
KNOWN_DAYS, KNOWN_MAX = 60, 20


_LAN = [ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7", "fe80::/10")]


def lan(ip: str) -> bool:
    """Adresă din rețeaua locală (nu și cea a serverului însuși)."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    a = getattr(a, "ipv4_mapped", None) or a
    return any(a in n for n in _LAN if n.version == a.version)


def known_ip(username: str, ip: str) -> bool:
    """Adresă din rețeaua locală sau de pe care utilizatorul s-a mai autentificat. Blocarea contului nu se aplică aici, altfel
    oricine îi știe numele l-ar putea ține afară; blocarea pe adresă (câteva greșeli) rămâne."""
    if lan(ip):
        return True
    t = (read_json(KNOWN_FILE, {}).get(username) or {}).get(ip, 0)
    return time.time() - t < KNOWN_DAYS * 86400


def _remember_ip(username: str, ip: str):
    now = time.time()
    d = read_json(KNOWN_FILE, {})
    mine = {k: t for k, t in {**(d.get(username) or {}), ip: now}.items() if now - t < KNOWN_DAYS * 86400}
    d = {u: v for u, v in d.items() if u in get_users()}
    d[username] = dict(sorted(mine.items(), key=lambda x: -x[1])[:KNOWN_MAX])
    write_json(KNOWN_FILE, d)


def account_locked(username: str, ip: str = "") -> bool:
    if ip and known_ip(username, ip):
        return False
    now = time.time()
    max_f, window, lock = _acc()
    with _lock:
        hits = [t for t in _user_failures.get(username, []) if now - t < max(window, lock)]
        _user_failures[username] = hits
        recent = [t for t in hits if now - t < window]
        return len(recent) >= max_f and now - hits[-1] < lock


def register_user_failure(username: str):
    with _lock:
        _user_failures.setdefault(username, []).append(time.time())
        _trim(_user_failures, _acc()[2])


def attempt(username: str, ip: str) -> bool:
    """Numără încercarea ca greșită înainte de verificare: cele trimise în paralel nu mai trec toate pe sub limită.
    False = limita e deja atinsă, parola nu se mai verifică."""
    with _attempt_lock:
        if is_locked(ip) or account_locked(username, ip):
            return False
        register_failure(ip)
        register_user_failure(username)
        return True


def attempt_ok(username: str, ip: str):
    """A fost bună: încercarea de acum nu rămâne la greșeli. Greșelile altora asupra contului rămân numărate."""
    clear_failures(ip)
    with _lock:
        if _user_failures.get(username):
            _user_failures[username].pop()


def recent_ip_failures(window_s: int) -> dict[str, int]:
    """Pentru blocarea automată: câte login-uri greșite în panou a avut fiecare IP recent."""
    now = time.time()
    with _lock:
        return {ip: n for ip, ts in _failures.items() if (n := sum(1 for t in ts if now - t < window_s))}


def check_password(username: str, password: str) -> bool:
    users = get_users()
    u = users.get(username)
    # calculăm hash-ul și pentru utilizatori inexistenți, ca timpul de răspuns să nu-i trădeze
    stored = u["password"] if u else hash_password("x")
    return bool(verify_password(password, stored) and u)


_code_fails: dict = {}


def verify_code(username: str, code: str) -> bool:
    u = get_users().get(username)
    if not u:
        return False
    if not u.get("totp"):                 # secret necitibil (ex. Windows reinstalat): se reface cu configurare.py pe server
        return False
    totp = pyotp.TOTP(u["totp"])
    code = (code or "").strip().replace(" ", "")
    now = time.time()
    with _lock:   # împotriva ghicirii codului: după 5 coduri greșite în 15 minute, nimic nu mai trece 15 minute
        fails = [t for t in _code_fails.get(username, []) if now - t < 900]
        _code_fails[username] = fails
        if len(fails) >= 5:
            return False
    if not totp.verify(code, valid_window=1):
        with _lock:
            _code_fails.setdefault(username, []).append(now)
        return False
    key = f"{username}:{code}"
    now = time.time()
    with _lock:
        for k, t in list(_used_codes.items()):
            if now - t > 120:
                _used_codes.pop(k)
        if key in _used_codes:  # același cod nu poate fi folosit de două ori
            return False
        _used_codes[key] = now
    return True


def change_password(username: str, current: str, new: str, code: str, need_code: bool = True):
    u = get_users().get(username)
    if not u or not verify_password(current, u["password"]):
        raise ValueError("Parola actuală este greșită.")
    if len(new) < 12:
        raise ValueError("Parola nouă trebuie să aibă minim 12 caractere.")
    if new == current:
        raise ValueError("Parola nouă trebuie să fie diferită de cea actuală.")
    if need_code and not verify_code(username, code):
        raise ValueError("Cod 2FA greșit.")
    set_user(username, new, u["totp"])


def _sid(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()[:16]


def create_session(username: str, ip: str, ua: str = "") -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    with _lock:
        _sessions[token] = {"user": username, "ip": ip, "ips": {ip}, "ua": ua[:200], "created": now, "last": now,
                            "expires": now + CONFIG["session_minutes"] * 60}
    return token


def destroy_session(token: str):
    with _lock:
        _sessions.pop(token, None)


def list_sessions(current_token: str) -> list[dict]:
    now = time.time()
    with _lock:
        out = []
        for tok, s in list(_sessions.items()):
            if s["expires"] < now:
                _sessions.pop(tok, None)
                continue
            out.append({"id": _sid(tok), "user": s["user"], "ip": s["ip"], "ua": s.get("ua", ""),
                        "created": s.get("created", 0), "last": s.get("last", 0), "current": tok == current_token})
    return sorted(out, key=lambda x: -x["last"])


def revoke_sessions(user: str, sid: str | None = None, keep_token: str | None = None) -> int:
    """Închide o sesiune (după id) sau toate sesiunile utilizatorului în afară de cea păstrată."""
    n = 0
    with _lock:
        for tok, s in list(_sessions.items()):
            if sid is not None and _sid(tok) != sid:
                continue
            if sid is None and (s["user"] != user or tok == keep_token):
                continue
            _sessions.pop(tok, None)
            n += 1
    return n


def session_ips() -> set[str]:
    with _lock:
        return {ip for s in _sessions.values() if s["expires"] > time.time() for ip in s["ips"]}


def allow_ip(token: str, ip: str):
    """Parola a fost dată din nou de pe o adresă nouă: sesiunea merge și de acolo."""
    with _lock:
        if token in _sessions:
            _sessions[token]["ips"].add(ip)


def _same_place(s: dict, ip: str) -> bool:
    return ip in s["ips"] or (lan(ip) and any(lan(x) for x in s["ips"]))     # în rețeaua locală adresa se poate schimba (cablu, Wi-Fi)


# de pe o adresă nouă se poate doar confirma parola sau ieși
NEW_PLACE_OK = ("/api/confirm", "/api/logout")


def record_login(username: str, ip: str) -> dict | None:
    """Salvează autentificarea curentă și o întoarce pe cea anterioară (afișată după login)."""
    data = read_json(LAST_LOGIN_FILE, {})
    prev = data.get(username)
    data[username] = {"time": datetime.now().isoformat(timespec="seconds"), "ip": ip}
    write_json(LAST_LOGIN_FILE, data)
    _remember_ip(username, ip)
    return prev


def get_session(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    now = time.time()
    with _lock:
        s = _sessions.get(token)
        if not s:
            return None
        if s["expires"] < now or now - s.get("created", now) > CONFIG.get("session_max_hours", 12) * 3600:
            _sessions.pop(token, None)
            return None
        # prelungire doar la activitate reală — nu la reîmprospătările automate ale ferestrelor
        if request.headers.get("x-sm-bg") != "1":
            s["expires"] = now + CONFIG["session_minutes"] * 60
            s["last"] = now
        return dict(s, token=token)


def require_user(request: Request) -> dict:
    s = get_session(request)
    if not s:
        raise HTTPException(status_code=401, detail="Neautentificat")
    # protecție CSRF: cererile care modifică ceva trebuie să vină din aplicația noastră
    if request.method not in ("GET", "HEAD") and request.headers.get("x-sm-request") != "1":
        raise HTTPException(status_code=403, detail="Cerere respinsă (CSRF)")
    s["ip_now"] = client_ip(request)
    if not _same_place(s, s["ip_now"]) and request.url.path not in NEW_PLACE_OK:
        raise HTTPException(status_code=428, detail="Adresa ta de internet s-a schimbat. Confirmă parola ca să continui din noul loc.")
    return s
