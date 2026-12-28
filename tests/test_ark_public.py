"""ARK Manager din internet prin Caddy: fără port, cu certificatul managerului verificat, doar dacă managerul știe de proxy."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app import ark, arkpublic, publicaccess, reinstall, website
from app.companion import Companion
from app.config import CONFIG

DOM = "ark.exemplu.ro"
AWARE = "app.set('trust proxy', (addr) => {"


def ca(name="CA"):
    key, now = ec.generate_private_key(ec.SECP256R1()), datetime.now(timezone.utc)
    n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    c = x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(key.public_key()).serial_number(1).not_valid_before(now).not_valid_after(now + timedelta(days=9))
    return c.sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM)


@pytest.fixture
def srv(monkeypatch, tmp_path):
    d = tmp_path / "ESRV ARK" / "Manager"
    (d / "data" / "tls").mkdir(parents=True)
    (d / "src").mkdir()
    (d / "src" / "index.js").write_text(AWARE, encoding="utf-8")
    (d / "data" / "tls" / "ca.crt").write_bytes(ca())
    conf = {"panel": {"port": 3737, "https": True}, "servers": [], "users": [{"name": "ana", "totp": "enc:v1:x:y"}, {"name": "dan", "totp": {"secret": "S"}}, {"name": "vlad"}]}
    (d / "data" / "config.json").write_text(json.dumps(conf))
    st = type("S", (), {"dir": d, "conf": conf, "real": True, "reloads": 0, "dns": ["82.1.1.1"], "answers": {3737: True, 443: True}, "caddy": tmp_path / "caddy", "owner": "caddy.exe"})()
    monkeypatch.setitem(CONFIG, "public", {"active": True, "domain": "panou.exemplu.ro", "port": 8443, "extra": ["alt.exemplu.ro"], "hub": {"domain": "ai.exemplu.ro", "port": 8600}})
    monkeypatch.setattr(ark, "find_dir", lambda: str(d))
    monkeypatch.setattr(website, "caddy_dir", lambda: st.caddy)
    monkeypatch.setattr(website, "public_ip", lambda: "82.1.1.1")
    monkeypatch.setattr(website, "reload", lambda: setattr(st, "reloads", st.reloads + 1))
    monkeypatch.setattr(arkpublic, "save_config", lambda c: None)
    monkeypatch.setattr(arkpublic, "_ask", lambda port, *a: st.answers[port])
    monkeypatch.setattr(Companion, "_dns", staticmethod(lambda x: st.dns))
    monkeypatch.setattr(publicaccess, "cert_for", lambda *a: {"real": st.real, "ok": True, "issuer": "x", "expires": "2027-01-01"})
    monkeypatch.setattr(publicaccess, "CERT_WAIT", 0)
    monkeypatch.setattr(publicaccess, "_state", lambda: {})
    monkeypatch.setattr(publicaccess, "_caddy_log_tail", lambda: "")
    monkeypatch.setattr(publicaccess, "_audit", lambda *a: None)
    monkeypatch.setattr(publicaccess, "_port_owner", lambda p: st.owner)
    monkeypatch.setattr(arkpublic.time, "sleep", lambda s: None)
    monkeypatch.setattr(arkpublic.threading, "Thread", lambda target, args=(), **k: type("T", (), {"start": lambda self: target(*args)})())
    arkpublic._st.update(running=False, step="", error=None)
    return st


def test_pornire_si_oprire(srv):
    arkpublic.enable("https://ARK.exemplu.ro/", "igm")
    fp = CONFIG["public"]["ark"]["ca"]
    c = website.caddyfile()
    assert f"\n{DOM} {{\n\treverse_proxy https://127.0.0.1:3737 {{" in c and "tls_server_name localhost" in c
    assert f'tls_trusted_ca_certs "{(srv.caddy / f"ark-ca-{fp}.crt").as_posix()}"' in c and c.count("header_up X-") == 1      # cheia merge doar spre panou
    s = arkpublic.status()
    assert s["url"] == f"https://{DOM}/" and s["proxy_ip"] == "127.0.0.1" and s["manager"]["no2fa"] == ["vlad"]
    with pytest.raises(publicaccess.PublicError, match="ARK Manager"):
        publicaccess.set_extra(DOM, "igm")
    with pytest.raises(website.SiteError, match="ARK Manager"):
        website.save_settings({"domain": DOM, "email": "a@exemplu.ro"})
    arkpublic.disable("igm")
    assert DOM not in website.caddyfile() and not list(srv.caddy.glob("ark-ca-*"))


def test_manager_vechi_fara_https_sau_oprit(srv):
    (srv.dir / "src" / "index.js").write_text("app.set('trust proxy', false);")
    with pytest.raises(ark.ArkError, match="Actualizează"):
        arkpublic.enable(DOM, "igm")
    (srv.dir / "src" / "auth.js").write_text("const h = req.headers['x-forwarded-for'];")
    srv.answers[3737] = False
    with pytest.raises(ark.ArkError, match="nu răspunde"):
        arkpublic.enable(DOM, "igm")
    srv.conf["panel"]["https"] = False
    (srv.dir / "data" / "config.json").write_text(json.dumps(srv.conf))
    with pytest.raises(ark.ArkError, match="HTTPS"):
        arkpublic.enable(DOM, "igm")
    assert "ark" not in CONFIG["public"] and not srv.reloads


@pytest.mark.parametrize("dom", ["panou.exemplu.ro", "alt.exemplu.ro", "ai.exemplu.ro", "x", "ark.ro {\n}"])
def test_nume_refuzate(srv, dom):
    with pytest.raises(ark.ArkError):
        arkpublic.enable(dom, "igm")
    assert "ark" not in CONFIG["public"] and not srv.reloads


def test_dns_port_certificat(srv):
    srv.dns = []
    with pytest.raises(ark.ArkError, match="ClouDNS"):
        arkpublic.enable(DOM, "igm")
    srv.dns, srv.owner = ["82.1.1.1"], "nginx.exe"
    with pytest.raises(ark.ArkError, match="443"):
        arkpublic.enable(DOM, "igm")
    srv.owner = "caddy.exe"
    for real, reach, text in ((False, True, "certificat"), (True, False, "nu ajunge")):
        srv.real, srv.answers[443] = real, reach
        arkpublic.enable(DOM, "igm")
        assert "ark" not in CONFIG["public"] and text in arkpublic._st["error"] and not arkpublic.url()


def test_caddy_porneste_si_fara_certificatul_managerului(srv):
    arkpublic.enable(DOM, "igm")
    (srv.caddy / f"ark-ca-{CONFIG['public']['ark']['ca']}.crt").unlink()
    assert DOM not in website.caddyfile() and "panou.exemplu.ro:8443" in website.caddyfile()
    assert arkpublic.refresh() and DOM in website.caddyfile()             # se reface singur


def test_port_sau_certificat_schimbat(srv):
    arkpublic.enable(DOM, "igm")
    n, old = srv.reloads, CONFIG["public"]["ark"]["ca"]
    assert not arkpublic.refresh() and srv.reloads == n
    (srv.dir / "data" / "tls" / "ca.crt").write_text("stricat")
    assert not arkpublic.refresh() and DOM in website.caddyfile()
    (srv.dir / "data" / "tls" / "ca.crt").write_bytes(ca("CA nou"))
    srv.conf["panel"]["port"] = 3800
    (srv.dir / "data" / "config.json").write_text(json.dumps(srv.conf))
    assert arkpublic.refresh() and srv.reloads == n + 1
    assert "127.0.0.1:3800" in website.caddyfile() and [p.name for p in srv.caddy.glob("ark-ca-*")] != [f"ark-ca-{old}.crt"]


def test_ruta_si_reinstalarea(login, srv, monkeypatch):
    assert login.post("/api/ark/public", json={"enable": True, "domain": DOM}, headers={"X-SM-Request": "0"}).status_code == 403
    assert login.get("/api/ark/public").json()["suggest"] == DOM
    arkpublic.enable(DOM, "igm")
    monkeypatch.setattr(reinstall, "save_config", lambda c: None)
    monkeypatch.setattr(reinstall, "machine_id", lambda: "nou")
    pub = json.loads(json.dumps(CONFIG["public"]))
    monkeypatch.setitem(CONFIG, "public", {})
    monkeypatch.setitem(CONFIG, "reinstall", None)
    monkeypatch.setattr(reinstall, "write_json", lambda *a: None)
    reinstall.restored({"machine": "vechi"}, {"public": pub}, "azi")
    assert CONFIG["reinstall"]["public"]["ark"] == DOM
