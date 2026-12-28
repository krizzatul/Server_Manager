"""Codul 2FA la operațiile sensibile: doar cu setarea „cere codul și la operațiile sensibile” pornită.
Implicit (oprită) 2FA se cere doar la autentificare."""
import pytest
from conftest import next_code

from app import auth, web
from app.config import CONFIG


@pytest.fixture
def step_up(monkeypatch):
    monkeypatch.setitem(CONFIG, "security", {**CONFIG.get("security", {}), "step_up_2fa": True})


def test_mutarea_2fa_cere_parola_si_codul(login, step_up):
    r = login.post("/api/settings/users/begin", json={"purpose": "move"})
    assert r.status_code == 403
    r = login.post("/api/settings/users/begin", json={"purpose": "move", "password": "gresita", "code": login.code()})
    assert r.status_code == 403
    r = login.post("/api/settings/users/begin", json={"purpose": "move", "password": "Parola-Test-12345", "code": "000000"})
    assert r.status_code == 403
    r = login.post("/api/settings/users/begin", json={"purpose": "move", "password": "Parola-Test-12345", "code": login.code()})
    assert r.status_code == 200, r.text


def test_actiuni_critice_fara_cod_refuzate(login, step_up):
    for url, body in [("/api/settings/users/begin", {"purpose": "new"}), ("/api/settings/users/delete", {"username": "x"}),
                      ("/api/update/rollback", {"name": "x"}), ("/api/update/github", {}),
                      ("/api/ai/keys", {"action": "create", "name": "x"}), ("/api/winusers", {"action": "create"}),
                      ("/api/settings/cert", {}), ("/api/account/password", {"current": "Parola-Test-12345", "new": "AltaParola-12345"})]:
        web._code_misses.clear(); auth._code_fails.clear()
        r = login.post(url, json=body)
        assert r.status_code in (400, 403), (url, r.status_code)
        assert r.status_code != 200


def test_ghicirea_codului_inchide_sesiunea(login, step_up):
    codes = []
    for i in range(5):
        r = login.post("/api/settings/users/delete", json={"username": "x", "code": f"{i:06d}"})
        codes.append(r.status_code)
    assert codes[-1] == 401
    assert login.get("/api/me").status_code == 401


def test_codul_corect_dupa_5_greseli_e_blocat(login):
    from app import auth
    for i in range(5):
        assert not auth.verify_code("audit", f"{i:06d}")
    assert not auth.verify_code("audit", next_code())


def test_doar_la_login_fara_cod(login):
    """Setarea oprită: mutarea 2FA și acțiunile critice cer parola, nu codul."""
    r = login.post("/api/settings/users/begin", json={"purpose": "move", "password": "gresita"})
    assert r.status_code == 403
    r = login.post("/api/settings/users/begin", json={"purpose": "move", "password": "Parola-Test-12345"})
    assert r.status_code == 200, r.text
    r = login.post("/api/settings/users/delete", json={"username": "nu-exista"})
    assert r.status_code == 400                    # parola dată mai sus ține 30 de minute
    r = login.post("/api/account/password", json={"current": "Parola-Test-12345", "new": "AltaParola-12345"})
    assert r.status_code == 200, r.text
