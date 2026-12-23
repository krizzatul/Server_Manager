"""Autentificarea: utilizator, parolă și cod 2FA deodată; răspunsul nu spune care e greșit."""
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


def test_raspunsul_nu_spune_ce_e_gresit(cl):
    bun = pyotp.TOTP(SECRET).now()
    r = [cl.intra(), cl.intra(code="000000"), cl.intra("gresita"), cl.intra("gresita", code=bun), cl.post("/api/login", json={"username": "nimeni", "password": PAROLA, "code": bun})]
    assert {(x.status_code, x.text) for x in r} == {(401, '{"detail":"Utilizator, parolă sau cod 2FA greșit."}')} and not any("set-cookie" in x.headers for x in r)
    assert [d for d, _ in cl.jurnal] == ["cod 2FA greșit, după o parolă corectă"] * 2 + ["date greșite"] * 3        # diferența se vede doar în jurnal


def test_intrare(cl):
    assert cl.intra(code=pyotp.TOTP(SECRET).now()).json()["ok"] and cl.get("/api/me").json()["user"] == "ana"


def test_lipsa_codului_e_o_greseala(cl):
    for _ in range(CONFIG["max_login_failures"]):
        assert cl.intra().status_code == 401
    assert cl.intra(code=pyotp.TOTP(SECRET).now()).status_code == 429


def test_pagina():
    h = (STATIC_DIR / "login.html").read_text(encoding="utf-8")
    assert all(f'name="{n}"' in h for n in ("username", "password", "code")) and " hidden" not in h
    assert "<p>" not in h and "<p " not in h and "autentificare.css" in h
