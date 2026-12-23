"""Autentificare: parolă (scrypt) + cod TOTP, sesiuni, limitare încercări, jurnal de audit."""
import hashlib
import hmac
import json
import secrets
import threading
import time
from datetime import datetime

import pyotp
from fastapi import HTTPException, Request

from . import secretbox
from .config import AUDIT_FILE, CONFIG, USERS_FILE, read_json, write_json

SESSION_COOKIE = "sm_session"
_sessions: dict[str, dict] = {}
_failures: dict[str, list[float]] = {}
_lock = threading.Lock()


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
def audit(user: str, action: str, detail: str = "", ip: str = "", ok: bool = True):
    entry = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "user": user,
        "ip": ip,
        "action": action,
        "detail": detail,
        "ok": ok,
    }
    with _lock:
        with open(AUDIT_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_audit(limit: int = 300) -> list[dict]:
    try:
        with open(AUDIT_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()[-limit:]
    except FileNotFoundError:
        return []
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


# ---------- limitare încercări ----------
def client_ip(request: Request) -> str:
    direct = request.client.host if request.client else "?"
    # Doar dacă panoul ascultă exclusiv local (deci e sigur în spatele unui proxy) avem încredere în antete:
    # Caddy pune IP-ul real în X-Forwarded-For (ignorând ce trimite clientul), Cloudflare în CF-Connecting-IP.
    if CONFIG["host"] in ("127.0.0.1", "localhost") and direct in ("127.0.0.1", "::1"):
        if CONFIG.get("public", {}).get("active"):
            xff = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
            if xff:
                return xff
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


def register_failure(ip: str):
    with _lock:
        _failures.setdefault(ip, []).append(time.time())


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


def account_locked(username: str) -> bool:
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


def recent_ip_failures(window_s: int) -> dict[str, int]:
    """Pentru blocarea automată: câte login-uri greșite în panou a avut fiecare IP recent."""
    now = time.time()
    with _lock:
        return {ip: n for ip, ts in _failures.items() if (n := sum(1 for t in ts if now - t < window_s))}


def check_login(username: str, password: str, code: str) -> bool:
    users = get_users()
    u = users.get(username)
    # calculăm hash-ul și pentru utilizatori inexistenți, ca timpul de răspuns să nu-i trădeze
    stored = u["password"] if u else hash_password("x")
    if not verify_password(password, stored) or not u:
        return False
    return verify_code(username, code)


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
        _sessions[token] = {"user": username, "ip": ip, "ua": ua[:200], "created": now, "last": now,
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
        return {s["ip"] for s in _sessions.values() if s["expires"] > time.time()}


def record_login(username: str, ip: str) -> dict | None:
    """Salvează autentificarea curentă și o întoarce pe cea anterioară (afișată după login)."""
    data = read_json(LAST_LOGIN_FILE, {})
    prev = data.get(username)
    data[username] = {"time": datetime.now().isoformat(timespec="seconds"), "ip": ip}
    write_json(LAST_LOGIN_FILE, data)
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
    return s
