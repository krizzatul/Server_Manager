"""Serverul web (Caddy) din fața panoului: cheia dintre ei, canalul de administrare și actualizarea cu revenire."""
import io
import zipfile

import pytest
from starlette.requests import Request

from app import auth, companion, website
from app.config import CONFIG


@pytest.fixture
def pub(monkeypatch, tmp_path):
    monkeypatch.setitem(CONFIG, "public", {"active": True, "domain": "panou.x.ro", "port": 8443, "allowed": "Any", "lan_ips": [],
                                           "hub": {"domain": "ai.x.ro", "port": 8600}, "dosare": {"domain": "ocpi.x.ro", "port": 8700}})
    monkeypatch.setitem(CONFIG, "host", "127.0.0.1")
    monkeypatch.setitem(CONFIG, "tls", False)
    monkeypatch.setitem(CONFIG, "site", {"enabled": True, "domain": "www.x.ro", "aliases": [], "direct": []})
    monkeypatch.setattr(website, "caddy_dir", lambda: tmp_path)
    monkeypatch.setattr(auth, "PROXY_KEY_FILE", tmp_path / "proxy.key")
    monkeypatch.setattr(auth, "_proxy", {"key": "", "seen": False})
    return tmp_path


def req(h: dict, host="127.0.0.1"):
    return Request({"type": "http", "client": (host, 1), "method": "GET", "path": "/", "query_string": b"",
                    "headers": [(k.lower().encode(), v.encode()) for k, v in h.items()]})


def test_adresa_nu_se_poate_falsifica_din_server(pub):
    xff = {"X-Forwarded-For": "203.0.113.9"}
    assert auth.client_ip(req(xff)) == "203.0.113.9"                              # un Caddy vechi nu trimite cheia
    assert auth.client_ip(req({**xff, "X-SM-Proxy": auth.proxy_key()})) == "203.0.113.9"
    for h in (xff, {**xff, "X-SM-Proxy": "gresita"}, {**xff, "X-SM-Proxy": "ăîș".encode().decode("latin-1")}):
        assert auth.client_ip(req(h)) == "127.0.0.1"
    auth.forget_proxy()
    assert auth.client_ip(req(xff)) == "203.0.113.9"
    assert len(auth.PROXY_KEY_FILE.read_text()) == 64


@pytest.mark.parametrize("ver,admin,cheie", [("2.8.4", "localhost:2019", False), ("2.11.9", "caddy.sock", True), ("", "caddy.sock", True)])
def test_configuratia_dupa_versiune(pub, monkeypatch, ver, admin, cheie):
    monkeypatch.setattr(website, "caddy_version", lambda: ver)
    c = website.caddyfile()
    assert admin in next(x for x in c.splitlines() if x.startswith("\tadmin "))
    assert ("X-SM-Proxy {file." in c) is cheie
    if cheie:
        assert auth.proxy_key() not in c                                          # doar locul cheii, nu cheia


def test_numele_cerut_ajunge_la_aplicatii(pub):
    """După nume știu Hub-ul și Dosare că cererea vine din internet și cer codul 2FA."""
    for b in (companion.public_block("ai.x.ro", 8600, True), website.caddyfile()):
        assert b.count("reverse_proxy") == b.count("header_up Host {hostport}") > 0


# ------------------------------------------------------------------ actualizarea
@pytest.fixture
def srv(pub, monkeypatch):
    st = {"up": True, "starts": [], "bad": False, "valid": True}
    (pub / "caddy.exe").write_text("vechi 2.8.4")
    monkeypatch.setattr(website, "IS_WINDOWS", True)
    ver = lambda p: website.Path(p).read_text().split()[-1]  # noqa: E731

    def run(args, timeout=60):
        if args[1] == "version":
            return f"v{ver(args[0])} h1:x"
        if args[1] == "validate" and not st["valid"]:
            raise website.SiteError("configurație greșită")
        return ""

    def control(a):
        if a == "stop":
            st["up"] = False
        else:
            v = ver(pub / "caddy.exe"); st["starts"].append(v)
            st["up"] = not (st["bad"] and v == website.CADDY_VERSION)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("caddy.exe", f"nou {website.CADDY_VERSION}")
    monkeypatch.setattr(website, "_run", run)
    monkeypatch.setattr(website, "control", control)
    monkeypatch.setattr(website, "is_running", lambda: st["up"])
    monkeypatch.setattr(website, "_listens", lambda p: st["up"])
    monkeypatch.setattr(website, "_wait", lambda c, s: c())
    monkeypatch.setattr(website, "_download_caddy", lambda d: buf.getvalue())
    monkeypatch.setattr(website, "_ver", {"key": None, "v": ""})
    monkeypatch.setattr(website, "_caddy_install", {"running": False, "step": "", "error": None})
    st["dir"] = pub
    return st


def test_actualizare_reusita(srv):
    assert website.caddy_update()["update"] is True
    website.upgrade_caddy("t", wait=True)
    assert srv["starts"] == [website.CADDY_VERSION] and srv["up"]
    assert website.caddy_update()["version"] == website.CADDY_VERSION and not website.caddy_update()["update"]
    assert "caddy.sock" in (srv["dir"] / "Caddyfile").read_text() and (srv["dir"] / "caddy.vechi.exe").exists()
    with pytest.raises(website.SiteError, match="la zi"):
        website.upgrade_caddy("t")


def test_versiunea_noua_nu_porneste_revine_la_cea_veche(srv):
    srv["bad"] = True
    with pytest.raises(website.SiteError, match="Am revenit la 2.8.4"):
        website.upgrade_caddy("t", wait=True)
    assert srv["starts"] == [website.CADDY_VERSION, "2.8.4"] and srv["up"]
    assert website.caddy_version() == "2.8.4" and "localhost:2019" in (srv["dir"] / "Caddyfile").read_text()
    assert not (srv["dir"] / "caddy.nou.exe").exists()


def test_configuratia_neacceptata_nu_opreste_nimic(srv):
    srv["valid"] = False
    with pytest.raises(website.SiteError, match="configurație"):
        website.upgrade_caddy("t", wait=True)
    assert srv["starts"] == [] and srv["up"] and website.caddy_version() == "2.8.4"


def test_panoul_oprit_la_mijlocul_schimbarii(srv):
    (srv["dir"] / "caddy.exe").rename(srv["dir"] / "caddy.vechi.exe")
    srv["up"] = False
    website.ensure_running()
    assert srv["starts"] == ["2.8.4"]
