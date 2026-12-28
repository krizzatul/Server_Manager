"""Configurare și stocare date pentru Server Manager."""
import json
import os
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"
DATA_DIR.mkdir(exist_ok=True)

CONFIG_FILE = DATA_DIR / "config.json"
USERS_FILE = DATA_DIR / "users.json"
AUDIT_FILE = DATA_DIR / "audit.log"
BACKUP_JOBS_FILE = DATA_DIR / "backup_jobs.json"
BACKUP_HISTORY_FILE = DATA_DIR / "backup_history.json"

IS_WINDOWS = os.name == "nt"

DEFAULT_CONFIG = {
    "host": "0.0.0.0",
    "port": 8443,
    "tls": True,
    "cert_file": "data/cert.pem",
    "key_file": "data/key.pem",
    # Dacă panoul stă în spatele unui tunel (Cloudflare/Tailscale) care face HTTPS,
    # pune "tls": false, "host": "127.0.0.1" și lasă "secure_cookies": true.
    "secure_cookies": True,
    "session_minutes": 60,
    "max_login_failures": 5,
    "lockout_minutes": 15,
    # blocarea pe cont (din orice IP) și durata maximă a unei sesiuni
    "account_max_failures": 10,
    "account_window_minutes": 30,
    "account_lock_minutes": 30,
    "session_max_hours": 12,
    # aspect
    "ui": {"title": "", "wallpaper": "albastru", "widgets": True},
    # Dosarele care pot fi răsfoite din tab-ul Fișiere
    "file_roots": ["C:\\", "D:\\"] if IS_WINDOWS else [str(Path.home())],
    # Interval de colectare metrici (secunde) și cât istoric ținem (puncte)
    "sample_seconds": 2,
    "history_points": 900,
    # Regula de firewall care protejează accesul la panou (nu poate fi oprită din panou)
    "panel_firewall_rule": "ServerManager-Panel",
}

_lock = threading.Lock()


def _read_json(path: Path, default):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError:
        return default


def _write_json(path: Path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def sysexe(name: str) -> str:
    """Un program Windows, cu calea completă: numele singur se caută și în alte dosare, unde altcineva ar putea pune unul fals."""
    if not IS_WINDOWS:
        return name
    root = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    return str(root / "WindowsPowerShell" / "v1.0" / name if name.lower() == "powershell.exe" else root / name)


def load_config() -> dict:
    from . import secretbox
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(secretbox.config_from_disk(_read_json(CONFIG_FILE, {})))
    return cfg


def save_config(cfg: dict):
    from . import secretbox
    with _lock:
        _write_json(CONFIG_FILE, secretbox.config_for_disk(cfg))


def read_json(path: Path, default):
    with _lock:
        return _read_json(path, default)


def write_json(path: Path, data):
    with _lock:
        _write_json(path, data)


def update_json(path: Path, default, fn):
    """Citește, modifică și scrie un fișier JSON sub același lacăt (fără pierderi între două scrieri simultane)."""
    with _lock:
        data = _read_json(path, default)
        res = fn(data)
        _write_json(path, data if res is None else res)
        return data if res is None else res


CONFIG = load_config()


def resolve_path(p: str) -> Path:
    path = Path(p)
    return path if path.is_absolute() else BASE_DIR / path
