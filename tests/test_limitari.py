"""Blocarea la parole greșite, sesiunea mutată pe altă adresă, jurnalul, criptarea secretelor, instalarea MariaDB."""
import json
import threading

import pytest
from fastapi.testclient import TestClient

from app import auth, config, database, main, secretbox
from app.config import CONFIG

PW = "Parola-Test-12345"


def client(ip, **k):
    return TestClient(main.app, base_url="http://127.0.0.1", raise_server_exceptions=False, headers={"X-SM-Request": "1"}, client=(ip, 5000), **k)


@pytest.fixture(autouse=True)
def curat(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "KNOWN_FILE", tmp_path / "known.json")
    monkeypatch.setitem(CONFIG, "secure_cookies", False)


def intra(c, login, pw=PW):
    auth._used_codes.clear()
    return c.post("/api/login", json={"username": "audit", "password": pw, "code": login.code()})


def test_altii_nu_te_pot_tine_afara(login):
    assert intra(client("198.51.100.7"), login).status_code == 200                # adresă de pe care ai mai intrat
    for i in range(12):
        client(f"203.0.113.{i}").post("/api/login", json={"username": "audit", "password": "x"})
    assert auth.account_locked("audit", "203.0.113.99")
    assert intra(client("203.0.113.99"), login).status_code == 429                # necunoscută: contul rămâne blocat
    for ip in ("198.51.100.7", "192.168.50.20"):
        assert intra(client(ip), login).status_code == 200, ip


def test_blocarea_pe_adresa_ramane_si_in_retea(login):
    c = client("192.168.50.21")
    for _ in range(CONFIG["max_login_failures"]):
        assert intra(c, login, "gresita").status_code == 401
    assert intra(c, login).status_code == 429


def test_incercarile_in_paralel_nu_trec_de_limita(login, monkeypatch):
    n, bar = [], threading.Event()

    def lent(u, p):
        n.append(p); bar.wait(1.5)
        return False
    monkeypatch.setattr("app.routes.autentificare.check_password", lent)
    c = client("203.0.113.50")
    ts = [threading.Thread(target=lambda i=i: c.post("/api/login", json={"username": "audit", "password": str(i)})) for i in range(20)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(n) <= CONFIG["max_login_failures"]


def test_lista_de_nume_gresite_nu_creste_la_nesfarsit(monkeypatch):
    monkeypatch.setattr(auth, "MAX_TRACKED", 50)
    monkeypatch.setattr(auth, "_user_failures", {})
    for i in range(400):
        auth.register_user_failure(f"u{i}")
    assert len(auth._user_failures) <= 50 and "u399" in auth._user_failures


def test_adresele_cunoscute_sunt_limitate(login):
    for i in range(40):
        auth._remember_ip("audit", f"198.51.100.{i}")
    assert len(json.loads(auth.KNOWN_FILE.read_text())["audit"]) == auth.KNOWN_MAX
    assert not auth.known_ip("audit", "127.0.0.1") and not auth.known_ip("audit", "prostii") and not auth.known_ip("altul", "198.51.100.39")


# ------------------------------------------------------------------ sesiunea pe altă adresă
def test_sesiunea_furata_nu_merge_de_pe_alta_adresa(login):
    c = client("203.0.113.5", cookies={auth.SESSION_COOKIE: login.token})
    r = c.get("/api/files/roots")
    assert r.status_code == 428 and r.json()["detail"].startswith("Adresa ta")
    assert c.post("/api/confirm", json={"password": "gresita"}).status_code == 400 and c.get("/api/me").status_code == 428
    assert c.post("/api/confirm", json={"password": PW}).status_code == 200
    assert c.get("/api/me").status_code == 200 and login.get("/api/me").status_code == 200        # și adresa veche rămâne bună
    assert "203.0.113.5" in auth.session_ips()


def test_in_reteaua_locala_adresa_se_poate_schimba(login):
    tok = auth.create_session("audit", "192.168.50.20", "x")
    assert client("192.168.50.77", cookies={auth.SESSION_COOKIE: tok}).get("/api/me").status_code == 200
    assert client("203.0.113.6", cookies={auth.SESSION_COOKIE: tok}).get("/api/me").status_code == 428
    assert client("203.0.113.6", cookies={auth.SESSION_COOKIE: tok}).post("/api/logout").status_code == 200


# ------------------------------------------------------------------ jurnal, secrete, MariaDB
def test_jurnalul_se_imparte(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "AUDIT_FILE", tmp_path / "audit.log")
    monkeypatch.setattr(auth, "AUDIT_MAX", 2000)
    for i in range(200):
        auth.audit("t", "proba", str(i))
    fis = sorted(p.name for p in tmp_path.iterdir())
    assert fis == ["audit.log"] + [f"audit.log.{i}" for i in range(1, 6)]
    assert [x["detail"] for x in auth.read_audit(12)] == [str(199 - i) for i in range(12)]      # peste două fișiere, în ordine


def test_parola_necriptabila_nu_ajunge_in_clar_pe_disc(monkeypatch, tmp_path):
    f = tmp_path / "config.json"; f.write_text('{"vechi": 1}')
    monkeypatch.setattr(config, "CONFIG_FILE", f)
    monkeypatch.setattr(secretbox, "available", lambda: True)
    monkeypatch.setattr(secretbox.time, "sleep", lambda s: None)

    def stricat(*a):
        raise OSError("DPAPI")
    monkeypatch.setattr(secretbox, "_call", stricat)
    with pytest.raises(secretbox.SecretError, match="clar"):
        config.save_config({"idrac": {"password": "SECRETA"}})
    assert f.read_text() == '{"vechi": 1}'


@pytest.mark.parametrize("sha", [None, "", "abc"])
def test_mariadb_fara_suma_de_control_nu_se_instaleaza(monkeypatch, sha):
    d = {"releases": {"11.4.9": {"files": [{"file_name": "mariadb-11.4.9-winx64.msi", "file_download_url": "https://x/y.msi", "checksum": {"sha256sum": sha}}]}}}

    class R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps(d).encode()
    monkeypatch.setattr(database.urllib.request, "urlopen", lambda *a, **k: R())
    with pytest.raises(database.DBError, match="neverificat"):
        database._find_msi()
    d["releases"]["11.4.9"]["files"][0]["checksum"]["sha256sum"] = "a" * 64
    assert database._find_msi() == ("https://x/y.msi", "a" * 64)


def test_programele_windows_au_calea_completa(monkeypatch):
    monkeypatch.setattr(config, "IS_WINDOWS", True)
    monkeypatch.setenv("SystemRoot", "/W")
    assert config.sysexe("shutdown.exe").replace("\\", "/") == "/W/System32/shutdown.exe"
    assert config.sysexe("powershell.exe").replace("\\", "/") == "/W/System32/WindowsPowerShell/v1.0/powershell.exe"
