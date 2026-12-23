"""Accesul din internet la eSurvey AI Hub: Hub-ul află numele public doar după ce certificatul e valid."""
import json

import pytest

from app import hub, hubpublic, publicaccess, website
from app.config import CONFIG

DOM = "ai.esurvey.ro"


@pytest.fixture
def srv(monkeypatch, tmp_path):
    d = tmp_path / "hub"
    (d / "data").mkdir(parents=True)
    (d / "VERSION").write_text("0.6.0")
    (d / "data" / "config.json").write_text(json.dumps({"port": 8600, "name": "hub.esurvey.ro"}))
    monkeypatch.setitem(CONFIG, "public", {"active": True, "domain": "panou.esurvey.ro", "port": 8443, "extra": ["alt.esurvey.ro"], "allowed": "Any"})
    st = type("S", (), {"dir": d, "real": True, "reloads": 0, "run": "0.6.0", "dns": ["82.1.1.1"], "file": d / "data" / "public.json"})()
    monkeypatch.setattr(hub, "find_dir", lambda: str(d))
    monkeypatch.setattr(hub, "_health", lambda *a: {"version": st.run} if st.run else None)
    for m in (hubpublic, publicaccess):
        monkeypatch.setattr(m, "save_config", lambda c: None)
    monkeypatch.setattr(website, "public_ip", lambda: "82.1.1.1")
    monkeypatch.setattr(website, "reload", lambda: setattr(st, "reloads", st.reloads + 1))
    monkeypatch.setattr(hubpublic, "_dns", lambda x: st.dns)
    monkeypatch.setattr(publicaccess, "cert_for", lambda *a: {"real": st.real, "ok": True, "issuer": "x", "expires": "2027-01-01"})
    monkeypatch.setattr(publicaccess, "CERT_WAIT", 0)
    monkeypatch.setattr(publicaccess, "_state", lambda: {})
    monkeypatch.setattr(publicaccess, "_caddy_log_tail", lambda: "")
    monkeypatch.setattr(publicaccess, "_audit", lambda *a: None)
    monkeypatch.setattr(publicaccess, "_port_owner", lambda p: "caddy.exe")
    monkeypatch.setattr(hubpublic.time, "sleep", lambda s: None)
    monkeypatch.setattr(hubpublic.threading, "Thread", lambda target, args=(), **k: type("T", (), {"start": lambda self: target(*args)})())
    hubpublic._st.update(running=False, step="", error=None)
    return st


def test_pornire_si_oprire(srv):
    hubpublic.enable("https://AI.esurvey.ro/", "igm")
    assert json.loads(srv.file.read_text()) == {"domain": DOM, "port": 443}
    c = website.caddyfile()
    assert "\nai.esurvey.ro {\n\treverse_proxy https://127.0.0.1:8600 {" in c and "redir @pagina https://{host}{uri} 302" in c and "panou.esurvey.ro:8443" in c
    assert hubpublic.status()["url"] == "https://ai.esurvey.ro/"
    with pytest.raises(website.SiteError, match="AI Hub"):
        website.save_settings({"domain": DOM, "email": "a@esurvey.ro"})
    with pytest.raises(publicaccess.PublicError):
        publicaccess.set_extra(DOM, "igm")                          # panoul nu poate prelua numele Hub-ului
    hubpublic.disable("igm")
    assert not srv.file.exists() and DOM not in website.caddyfile()


def test_fara_certificat_ramane_oprit(srv):
    srv.real = False
    hubpublic.enable(DOM, "igm")
    assert not srv.file.exists() and "hub" not in CONFIG["public"] and "rămas oprit" in hubpublic._st["error"]


@pytest.mark.parametrize("dom", ["panou.esurvey.ro", "alt.esurvey.ro", "hub.esurvey.ro", "www.esurvey.ro", "x", "a b.ro", "ai.ro {\n}"])
def test_nume_refuzate(srv, dom):
    with pytest.raises(hub.HubError):
        hubpublic.enable(dom, "igm")
    assert "hub" not in CONFIG["public"] and not srv.reloads


def test_hub_vechi_sau_dns_gresit(srv):
    srv.run = "0.5.2"                                               # pe disc e 0.6.0, dar rulează cea veche, fără 2FA obligatoriu
    with pytest.raises(hub.HubError, match="0.5.2"):
        hubpublic.enable(DOM, "igm")
    srv.run = "0.6.0"
    (srv.dir / "VERSION").write_text("0.5.2")
    with pytest.raises(hub.HubError, match="Actualizează"):
        hubpublic.enable(DOM, "igm")
    (srv.dir / "VERSION").write_text("0.6.0")
    srv.dns = ["192.168.50.101"]
    with pytest.raises(hub.HubError, match="ClouDNS"):
        hubpublic.enable(DOM, "igm")
    CONFIG["public"]["active"] = False
    with pytest.raises(hub.HubError, match="adresa publică"):
        hubpublic.enable(DOM, "igm")


def test_activare_intrerupta_se_anuleaza(srv):
    CONFIG["public"]["hub"] = {"domain": DOM, "port": 8600, "https": True, "pending": True}
    srv.file.write_text("{}")
    hubpublic.resume()
    assert "hub" not in CONFIG["public"] and not srv.file.exists()


def test_ruta_cere_confirmare(login, srv):
    assert login.post("/api/hub/public", json={"enable": True, "domain": DOM}, headers={"X-SM-Request": "0"}).status_code == 403
    assert login.get("/api/hub/public").json()["suggest"] == DOM
