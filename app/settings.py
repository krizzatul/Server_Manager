"""Aplicația Setări: aspect, utilizatori, acces la panou, dosare permise, informații despre sistem."""
import ipaddress
import os
import platform
import re
import secrets
import socket
import sys
import time
from pathlib import Path

import psutil
import pyotp

from . import auth, runtime
from .config import BASE_DIR, CONFIG, CONFIG_FILE, DATA_DIR, IS_WINDOWS, resolve_path, save_config
from .winops import WinOpsError, ps

WALLPAPERS = ["albastru", "noapte", "zori", "padure", "grafit", "ocean"]
WALLPAPER_FILE = DATA_DIR / "wallpaper"   # + extensie
USER_RE = re.compile(r"^[A-Za-z0-9._-]{3,32}$")
_ADDR_ITEM = re.compile(r"^(Any|LocalSubnet|[0-9A-Fa-f.:]+(/\d{1,3})?|[0-9A-Fa-f.:]+-[0-9A-Fa-f.:]+)$", re.I)


class SettingsError(Exception):
    pass


def _save():
    save_config(CONFIG)


# ============================================================ aspect (public: folosit și de pagina de login)
def ui() -> dict:
    u = {"title": "", "wallpaper": "albastru", "widgets": True, "group_icons": True}
    u.update(CONFIG.get("ui", {}))
    u["custom"] = _wallpaper_path() is not None
    u["display_title"] = u["title"] or "Server Manager"
    return u


def save_ui(d: dict) -> dict:
    u = ui()
    title = str(d.get("title", u["title"])).strip()[:40]
    wp = str(d.get("wallpaper", u["wallpaper"]))
    if wp not in WALLPAPERS and not (wp == "custom" and _wallpaper_path()):
        raise SettingsError("Fundal necunoscut.")
    CONFIG["ui"] = {"title": title, "wallpaper": wp, "widgets": bool(d.get("widgets", u["widgets"])),
                    "group_icons": bool(d.get("group_icons", u["group_icons"]))}
    _save()
    return ui()


def _wallpaper_path() -> Path | None:
    for ext in (".jpg", ".png", ".webp"):
        p = WALLPAPER_FILE.with_suffix(ext)
        if p.exists():
            return p
    return None


def save_wallpaper(data: bytes) -> dict:
    if len(data) > 8 * 1024 * 1024:
        raise SettingsError("Imaginea depășește 8 MB.")
    sig = data[:12]
    ext = ".jpg" if sig[:3] == b"\xff\xd8\xff" else ".png" if sig[:8] == b"\x89PNG\r\n\x1a\n" else \
        ".webp" if sig[:4] == b"RIFF" and sig[8:12] == b"WEBP" else None
    if not ext:
        raise SettingsError("Acceptăm doar imagini JPG, PNG sau WEBP.")
    old = _wallpaper_path()
    if old:
        old.unlink()
    WALLPAPER_FILE.with_suffix(ext).write_bytes(data)
    CONFIG.setdefault("ui", {})["wallpaper"] = "custom"
    _save()
    return ui()


def wallpaper_file() -> Path | None:
    return _wallpaper_path() if ui()["wallpaper"] == "custom" else None


# ============================================================ utilizatori
_pending: dict[str, dict] = {}   # token → {secret, purpose, user, expires}


def users_list(me: str) -> list[dict]:
    from .config import read_json
    last = read_json(auth.LAST_LOGIN_FILE, {})
    active = {}
    for s in auth.list_sessions(""):
        active[s["user"]] = active.get(s["user"], 0) + 1
    return [{"name": u, "me": u == me, "last_login": last.get(u), "sessions": active.get(u, 0)} for u in sorted(auth.get_users())]


def _qr_svg(uri: str) -> str:
    import qrcode
    import qrcode.image.svg
    img = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2)
    svg = img.to_string(encoding="unicode")
    return svg[svg.index("<svg"):]


def totp_begin(purpose: str, username: str) -> dict:
    """Pasul 1 la adăugarea unui utilizator sau la mutarea 2FA pe alt telefon: un secret nou + cod QR."""
    now = time.time()
    for k in [k for k, v in _pending.items() if v["expires"] < now]:
        _pending.pop(k)
    secret = pyotp.random_base32()
    label = username or "utilizator-nou"
    uri = pyotp.TOTP(secret).provisioning_uri(name=label, issuer_name=f"ServerManager-{socket.gethostname()}")
    token = secrets.token_urlsafe(16)
    _pending[token] = {"secret": secret, "purpose": purpose, "user": username, "expires": now + 600}
    return {"token": token, "secret": secret, "qr": _qr_svg(uri)}


def _take_pending(token: str, purpose: str) -> dict:
    p = _pending.get(token)
    if not p or p["purpose"] != purpose or p["expires"] < time.time():
        raise SettingsError("Codul QR a expirat. Începe din nou.")
    return p


def user_create(token: str, username: str, password: str, new_code: str):
    p = _take_pending(token, "new")
    if not USER_RE.match(username):
        raise SettingsError("Numele de utilizator: 3–32 caractere (litere, cifre, . _ -).")
    if username in auth.get_users():
        raise SettingsError("Există deja un utilizator cu acest nume.")
    if len(password) < 12:
        raise SettingsError("Parola trebuie să aibă minim 12 caractere.")
    if not pyotp.TOTP(p["secret"]).verify((new_code or "").replace(" ", ""), valid_window=1):
        raise SettingsError("Codul din aplicația de autentificare (de pe telefonul noului utilizator) e greșit.")
    auth.set_user(username, password, p["secret"])
    _pending.pop(token, None)


def user_delete(me: str, username: str) -> int:
    users = auth.get_users()
    if username == me:
        raise SettingsError("Nu îți poți șterge propriul cont.")
    if username not in users:
        raise SettingsError("Utilizator inexistent.")
    if len(users) <= 1:
        raise SettingsError("Trebuie să rămână cel puțin un utilizator.")
    auth.delete_user(username)
    return auth.revoke_sessions(username)


def totp_move(me: str, token: str, new_code: str):
    p = _take_pending(token, "move")
    if p["user"] != me:
        raise SettingsError("Cerere invalidă.")
    if not pyotp.TOTP(p["secret"]).verify((new_code or "").replace(" ", ""), valid_window=1):
        raise SettingsError("Codul de pe telefonul nou e greșit.")
    auth.set_totp(me, p["secret"])
    _pending.pop(token, None)


# ============================================================ acces la panou
def firewall_allowed() -> str:
    """„Permis de la”: adresele din regula de firewall a panoului."""
    return str(ps("$r = Get-NetFirewallRule -Name $env:SM_N -ErrorAction SilentlyContinue; "
                  "if ($r) { (($r | Get-NetFirewallAddressFilter).RemoteAddress -join ',') } else { '' }",
                  {"N": CONFIG["panel_firewall_rule"]}) or "")


def access() -> dict:
    try:
        allowed = firewall_allowed() if IS_WINDOWS else None
    except WinOpsError:
        allowed = None
    pub = CONFIG.get("public", {})
    return {
        "port": pub["port"] if pub.get("active") else CONFIG["port"], "public_active": bool(pub.get("active")), "allowed": allowed,
        "session_minutes": CONFIG["session_minutes"], "session_max_hours": CONFIG.get("session_max_hours", 12),
        "max_login_failures": CONFIG["max_login_failures"], "lockout_minutes": CONFIG["lockout_minutes"],
        "account_max_failures": CONFIG.get("account_max_failures", 10),
        "account_window_minutes": CONFIG.get("account_window_minutes", 30),
        "account_lock_minutes": CONFIG.get("account_lock_minutes", 30),
    }


def _covers(entries: list[str], ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for e in entries:
        el = e.lower()
        if el == "any":
            return True
        if el == "localsubnet" and (a.is_private or a.is_loopback):
            return True
        try:
            if "-" in e:
                lo, hi = (ipaddress.ip_address(x) for x in e.split("-"))
                if lo <= a <= hi:
                    return True
            elif a in ipaddress.ip_network(e, strict=False):
                return True
        except ValueError:
            continue
    return a.is_loopback


def save_access(d: dict, client_ip: str) -> dict:
    def num(k, lo, hi):
        try:
            v = int(d.get(k, CONFIG.get(k)))
        except (TypeError, ValueError):
            raise SettingsError(f"Valoare invalidă: {k}")
        if not lo <= v <= hi:
            raise SettingsError(f"Valoarea pentru „{k}” trebuie să fie între {lo} și {hi}.")
        return v

    new = {
        "session_minutes": num("session_minutes", 5, 720),
        "session_max_hours": num("session_max_hours", 1, 168),
        "max_login_failures": num("max_login_failures", 3, 50),
        "lockout_minutes": num("lockout_minutes", 1, 1440),
        "account_max_failures": num("account_max_failures", 3, 100),
        "account_window_minutes": num("account_window_minutes", 1, 1440),
        "account_lock_minutes": num("account_lock_minutes", 1, 1440),
    }
    port = num("port", 1024, 65535)
    restart = False
    if CONFIG.get("public", {}).get("active"):
        port = CONFIG["port"]   # portul public se schimbă doar după dezactivarea adresei publice

    allowed = d.get("allowed")
    if allowed is not None and IS_WINDOWS:
        entries = [x.strip() for x in str(allowed).replace("\n", ",").split(",") if x.strip()] or ["Any"]
        bad = [x for x in entries if not _ADDR_ITEM.match(x)]
        if bad:
            raise SettingsError(f"Adresă invalidă: {bad[0]} (ex: LocalSubnet, 86.120.10.5, 192.168.1.0/24)")
        if not _covers(entries, client_ip):
            raise SettingsError(f"Lista nu include IP-ul tău actual ({client_ip}) — te-ai bloca singur. Adaugă-l sau folosește LocalSubnet.")
        try:
            ps("Set-NetFirewallRule -Name $env:SM_N -RemoteAddress ($env:SM_A -split ',')",
               {"N": CONFIG["panel_firewall_rule"], "A": ",".join(entries)})
        except WinOpsError as e:
            raise SettingsError(f"Nu am putut actualiza regula de firewall: {e}")
        from . import webguard, website
        try:
            webguard.set_allowed(",".join(entries))
        except (website.SiteError, OSError) as e:
            raise SettingsError(f"Regula din firewall e schimbată, dar serverul web nu a preluat-o pentru adresa fără port: {e}")

    if port != CONFIG["port"]:
        if _port_busy(port):
            raise SettingsError(f"Portul {port} este deja folosit de alt program.")
        if IS_WINDOWS:
            try:
                ps("Get-NetFirewallRule -Name $env:SM_N | Get-NetFirewallPortFilter | Set-NetFirewallPortFilter -LocalPort $env:SM_P",
                   {"N": CONFIG["panel_firewall_rule"], "P": port})
            except WinOpsError as e:
                raise SettingsError(f"Nu am putut muta regula de firewall pe noul port: {e}")
        new["port"] = port
        restart = True

    CONFIG.update(new)
    _save()
    if restart:
        runtime.request_restart(1.5)
    return {"restart": restart, "port": CONFIG["port"]}


def _port_busy(port: int) -> bool:
    for c in psutil.net_connections(kind="tcp"):
        if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == port:
            return True
    return False


# ============================================================ dosare permise
def drives() -> list[dict]:
    out = []
    for p in psutil.disk_partitions(all=False):
        if "cdrom" in p.opts or not p.fstype:
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        if not IS_WINDOWS and (p.mountpoint.startswith(("/snap", "/boot", "/sys", "/proc", "/dev", "/run")) or u.total < 1e9):
            continue
        out.append({"path": p.mountpoint, "fs": p.fstype, "total": u.total, "free": u.free})
    return out


def roots_info() -> dict:
    from .website import root_dir
    return {"roots": CONFIG["file_roots"], "drives": drives(), "site": str(root_dir())}


def save_roots(roots: list) -> list:
    clean = []
    for r in roots or []:
        r = str(r).strip()
        if not r:
            continue
        p = Path(r)
        if not p.is_absolute():
            raise SettingsError(f"Calea trebuie să fie completă (ex: D:\\Lucrari): {r}")
        if not p.exists() or not p.is_dir():
            raise SettingsError(f"Dosarul nu există: {r}")
        if r not in clean:
            clean.append(r)
    CONFIG["file_roots"] = clean
    _save()
    return clean


# ============================================================ sistem
def system_info() -> dict:
    cert = resolve_path(CONFIG["cert_file"])
    cert_info = None
    if cert.exists():
        try:
            from cryptography import x509
            c = x509.load_pem_x509_certificate(cert.read_bytes())
            exp = c.not_valid_after_utc if hasattr(c, "not_valid_after_utc") else c.not_valid_after
            cert_info = {"subject": c.subject.rfc4514_string(), "expires": exp.strftime("%Y-%m-%d")}
        except Exception:
            cert_info = None
    return {
        "version": __import__("app.updater", fromlist=["x"]).current_version(), "hostname": socket.gethostname(), "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "python": sys.version.split()[0], "folder": str(BASE_DIR), "config": str(CONFIG_FILE),
        "pid": os.getpid(), "started": psutil.Process().create_time(), "tls": CONFIG["tls"], "cert": cert_info,
        "port": CONFIG["port"], "users": len(auth.get_users()),
    }


def regenerate_cert():
    if not CONFIG["tls"]:
        raise SettingsError("Panoul nu folosește HTTPS direct (tls: false).")
    import importlib.util
    spec = importlib.util.spec_from_file_location("configurare", BASE_DIR / "configurare.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.make_cert()
    runtime.request_restart(1.5)
