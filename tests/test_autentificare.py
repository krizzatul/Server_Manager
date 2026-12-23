"""Autentificarea în doi pași: codul 2FA se cere abia după ce utilizatorul și parola sunt bune."""
import pyotp
import pytest
from fastapi.testclient import TestClient

from app import auth, main
from app.config import CONFIG, STATIC_DIR
from app.routes import autentificare

SECRET, PAROLA = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP", "o-parola-de-proba"


@pytest.fixture
def cl(monkeypatch):
    monkeypatch.setitem(CONFIG, "secure_cookies", False)
    monkeypatch.setattr(auth, "get_users", lambda: {"ana": {"password": HASH, "totp": SECRET}})
    monkeypatch.setattr(autentificare, "get_users", auth.get_users)
    monkeypatch.setattr(auth, "record_login", lambda *a: None)
    monkeypatch.setattr(autentificare.alerts, "on_login", lambda *a: None)
    jurnal = []
    monkeypatch.setattr(autentificare, "audit", lambda u, a, d, ip, ok=True: jurnal.append((d, ok)))
    for x in (auth._failures, auth._user_failures, auth._code_fails, auth._used_codes):
        x.clear()
    c = TestClient(main.app, headers={"X-SM-Request": "1"})
    c.jurnal = jurnal
    c.intra = lambda parola=PAROLA, **k: c.post("/api/login", json={"username": "ana", "password": parola, **k})
    yield c
    for x in (auth._failures, auth._user_failures, auth._code_fails, auth._used_codes):
        x.clear()


HASH = auth.hash_password(PAROLA)


def test_doi_pasi(cl):
    r = cl.intra()
    assert r.json() == {"need_code": True} and "set-cookie" not in r.headers and cl.get("/api/me").status_code == 401
    r = cl.intra(code="000000")
    assert r.status_code == 401 and "Cod 2FA" in r.text and "set-cookie" not in r.headers
    assert cl.intra(code=pyotp.TOTP(SECRET).now()).json()["ok"] and cl.get("/api/me").json()["user"] == "ana"
    assert [d for d, _ in cl.jurnal[:2]] == ["parolă corectă, se așteaptă codul 2FA", "cod 2FA greșit, după o parolă corectă"]


def test_parola_gresita_nu_ajunge_la_cod(cl):
    for r in (cl.intra("gresita"), cl.intra("gresita", code=pyotp.TOTP(SECRET).now()), cl.post("/api/login", json={"username": "nimeni", "password": PAROLA})):
        assert r.status_code == 401 and r.json()["detail"] == "Utilizator sau parolă greșită."        # la fel și pentru un cont inexistent


def test_pasul_1_nu_sterge_greselile(cl):
    for _ in range(CONFIG["max_login_failures"] - 1):
        cl.intra("gresita")
    assert cl.intra().json() == {"need_code": True}
    cl.intra(code="000000")                                       # codurile greșite se adună cu parolele greșite
    assert cl.intra().status_code == 429


def test_pagina():
    h = (STATIC_DIR / "login.html").read_text(encoding="utf-8")
    assert '<div class="auth-step" id="pas2" hidden>' in h and "<p>" not in h and "<p " not in h and "autentificare.css" in h
