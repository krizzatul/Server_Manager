"""O sesiune deschisă nu e de ajuns pentru acțiunile care pot da control asupra serverului: se cere parola panoului."""
import http.server
import ssl
import subprocess
import threading

import pytest

from app import alerts, auth, confirm, fans, files, idrac
from app.config import CONFIG

CRITICE = [("/api/settings/users/begin", {"purpose": "new", "username": "intrus"}), ("/api/settings/users/delete", {"username": "x"}),
           ("/api/settings/access", {}), ("/api/settings/public", {}), ("/api/settings/cert", {}), ("/api/settings/roots", {"roots": ["C:\\"]}),
           ("/api/update/source", {"repo": "a/b"}), ("/api/update/github", {}), ("/api/update/rollback", {"name": "x"}),
           ("/api/winusers", {"action": "create", "name": "x"}), ("/api/vss", {"action": "delete", "id": "x"}),
           ("/api/disks", {"action": "format"}), ("/api/disks", {"action": "delete"}), ("/api/ai/keys", {"action": "create"}), ("/api/ai/storage", {}),
           ("/api/ark/dir", {"dir": "x"}), ("/api/ark/setup", {}), ("/api/ark/restore", {}), ("/api/ark/public", {}),
           ("/api/hub/dir", {"dir": "x"}), ("/api/hub/install", {}), ("/api/hub/public", {}),
           ("/api/dosare/dir", {"dir": "x"}), ("/api/dosare/install", {}), ("/api/dosare/public", {}),
           ("/api/safecopy", {}), ("/api/safecopy/restore", {}), ("/api/idrac/config", {}), ("/api/idrac/accept-cert", {}),
           ("/api/idrac/ssh-key", {}), ("/api/alerts", {"discord": {"webhook": "https://discord.com/api/webhooks/1/a"}})]


@pytest.mark.parametrize("url,body", CRITICE)
def test_fara_parola_nu_se_face_nimic(login, url, body):
    r = login.post(url, json=body)
    assert r.status_code == 428, (url, r.status_code, r.text)
    assert "intrus" not in auth.get_users()


def test_arhiva_de_actualizare_cere_parola(login):
    assert login.post("/api/update/upload", data={"code": "-"}, files={"file": ("x.zip", b"PK")}).status_code == 428


def test_parola_buna_deschide_30_de_minute(login, monkeypatch):
    assert login.post("/api/confirm", json={"password": "gresita"}).status_code == 400
    assert login.post("/api/settings/users/delete", json={"username": "x"}).status_code == 428
    assert login.confirm().json() == {"ok": True, "minutes": 30}
    assert login.post("/api/settings/users/delete", json={"username": "x"}).status_code == 400
    tok, (user, ip, until) = next(iter(confirm._unlocked.items()))
    assert not confirm.ok({"token": tok, "user": user, "ip_now": "203.0.113.7"})        # de pe altă adresă, nu
    monkeypatch.setattr(confirm.time, "time", lambda: until + 1)
    assert not confirm.ok({"token": tok, "user": user, "ip_now": ip})


@pytest.mark.parametrize("url,camp", [("/api/confirm", "password"), ("/api/account/password", "current"), ("/api/settings/users/begin", "password")])
def test_parola_nu_se_poate_ghici_dintr_o_sesiune(login, url, camp):
    for i in range(5):
        r = login.post(url, json={camp: f"incercarea{i}", "new": "AltaParola-12345", "purpose": "move"})
        assert r.status_code in (400, 403)
    assert login.get("/api/me").status_code == 401


def test_nu_deranjeaza_la_lucrurile_obisnuite(login):
    for url, body in [("/api/alerts", {"disk_threshold": 91}), ("/api/fans/thresholds", {}), ("/api/disks", {"action": "rescan"})]:
        assert login.post(url, json=body).status_code != 428, url


# ------------------------------------------------------------------ parolele salvate nu pleacă la altă adresă
@pytest.fixture
def intrus(tmp_path):
    """Un „iDRAC” fals, care notează ce parolă primește."""
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(tmp_path / "k"), "-out", str(tmp_path / "c"),
                    "-days", "2", "-subj", "/CN=x"], check=True, capture_output=True)
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("Authorization"))
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"{}")

        def log_message(self, *a):
            pass
    s = http.server.HTTPServer(("127.0.0.1", 0), H)
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain(tmp_path / "c", tmp_path / "k")
    s.socket = c.wrap_socket(s.socket, server_side=True)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"127.0.0.1:{s.server_port}", seen
    s.shutdown()


def test_parola_idrac_nu_ajunge_la_alta_adresa(intrus, monkeypatch):
    host, seen = intrus
    monkeypatch.setattr(fans, "cfg", lambda: {"enabled": False})
    monkeypatch.setattr(idrac, "save_config", lambda c: None)
    monkeypatch.setitem(CONFIG, "idrac", {"enabled": True, "host": "192.0.2.9", "user": "panou", "password": "SECRET-IDRAC", "fingerprint": "aa"})
    with pytest.raises(idrac.IdracError, match="scrie din nou parola"):
        idrac.save({"enabled": True, "host": host, "user": "panou"}, "t")
    idrac.save({"enabled": False, "host": host, "user": "panou"}, "t")          # nici în doi pași: oprit, apoi pornit
    with pytest.raises(idrac.IdracError, match="parola"):
        idrac.save({"enabled": True, "host": host, "user": "panou"}, "t")
    assert not any(seen)
    idrac.save({"enabled": True, "host": host, "user": "panou", "password": "alta"}, "t")
    assert any(seen) and CONFIG["idrac"]["password"] == "alta"


@pytest.mark.parametrize("schimb", [{"host": "smtp.alt.example"}, {"port": 25}, {"security": "none"}])
def test_parola_de_email_nu_ajunge_la_alt_server(monkeypatch, schimb):
    vechi = {"enabled": True, "host": "smtp.bun.example", "port": 587, "security": "starttls", "user": "u", "password": "SECRET-SMTP",
             "from": "a@b.ro", "to": "a@b.ro"}
    monkeypatch.setattr(alerts, "save_config", lambda c: None)
    monkeypatch.setitem(CONFIG, "alerts", {"email": dict(vechi)})
    form = {k: v for k, v in vechi.items() if k != "password"} | schimb
    with pytest.raises(alerts.AlertError, match="scrie din nou parola"):
        alerts.save({"email": form}, "t")
    assert alerts.cfg()["email"]["host"] == "smtp.bun.example" and alerts.cfg()["email"]["password"] == "SECRET-SMTP"
    alerts.save({"email": {**form, "enabled": False}}, "t")
    assert alerts.cfg()["email"]["password"] == ""
    alerts.save({"email": {**form, "password": "noua"}}, "t")
    assert alerts.cfg()["email"]["password"] == "noua"


def test_programele_ark_cer_parola(login, tmp_path, monkeypatch):
    srv = tmp_path / "server1"; srv.mkdir()
    monkeypatch.setitem(CONFIG, "file_roots", [str(tmp_path)])
    monkeypatch.setattr(files, "_ark_programs", lambda: [files._real(srv)])
    up = lambda d: login.post("/api/files/upload", data={"folder": str(d)}, files={"file": ("x.dll", b"MZ")}).status_code  # noqa: E731
    assert up(tmp_path) == 200 and up(srv) == 428 and not list(srv.iterdir())
    login.confirm()
    assert up(srv) == 200
