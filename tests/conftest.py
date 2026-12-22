import os
import sys
import time

import pyotp
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, main, ratelimit, web  # noqa: E402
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
    c = TestClient(main.app, base_url="http://127.0.0.1", raise_server_exceptions=False,
                   headers={"X-SM-Request": "1"}, cookies={auth.SESSION_COOKIE: token})
    c.token = token
    c.code = lambda: pyotp.TOTP(SECRET).now()
    yield c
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
