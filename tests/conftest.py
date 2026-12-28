import os
import sys
import time

import pyotp
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
if os.name == "nt":      # dosarul temporar obișnuit e în AppData, unde Fișiere nu scrie; probele au nevoie de un loc obișnuit
    _t = os.path.join(os.environ.get("SystemDrive", "C:") + "\\", "proba-pytest")
    os.makedirs(_t, exist_ok=True)
    os.environ["PYTEST_DEBUG_TEMPROOT"] = _t

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, confirm, main, ratelimit, web  # noqa: E402
from app.config import CONFIG, USERS_FILE  # noqa: E402

SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"


@pytest.fixture
def login(monkeypatch):
    """Un utilizator de test cu sesiune; fișierul de utilizatori e restaurat după test."""
    old = USERS_FILE.read_bytes() if USERS_FILE.exists() else None
    auth.set_user("audit", "Parola-Test-12345", SECRET)
    auth._code_fails.clear(); auth._used_codes.clear(); web._code_misses.clear()
    monkeypatch.setitem(CONFIG, "security", {**CONFIG.get("security", {}), "step_up_2fa": False})
    token = auth.create_session("audit", "127.0.0.1", "pytest")
    c = TestClient(main.app, base_url="http://127.0.0.1", raise_server_exceptions=False, client=("127.0.0.1", 50000),
                   headers={"X-SM-Request": "1"}, cookies={auth.SESSION_COOKIE: token})
    c.token = token
    c.code = lambda: pyotp.TOTP(SECRET).now()
    c.confirm = lambda: c.post("/api/confirm", json={"password": "Parola-Test-12345"})
    confirm._unlocked.clear(); confirm._misses.clear(); auth._failures.clear(); auth._user_failures.clear()
    yield c
    auth._failures.clear(); auth._user_failures.clear()
    ratelimit._api.clear(); ratelimit._probes.clear(); ratelimit._banned.clear()
    auth.revoke_sessions("audit")
    if old is None:
        USERS_FILE.unlink(missing_ok=True)
    else:
        USERS_FILE.write_bytes(old)


def next_code():
    """Un cod nou, diferit de cel deja folosit (așteaptă fereastra următoare dacă e nevoie)."""
    time.sleep(0)
    return pyotp.TOTP(SECRET).at(time.time() + 30)
