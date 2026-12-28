"""Restricțiile panoului („Permis de la”, „Acces doar din anumite țări”) pe portul 443, unde firewall-ul lasă pe oricine pentru site."""
import ipaddress
import sys

import pytest

from app import geoblock, geoip, publicaccess, settings, webguard, website
from app.config import CONFIG

NUME = ("panou.x.ro", "ocpi.x.ro", "ai.x.ro")


@pytest.fixture
def pub(monkeypatch, tmp_path):
    monkeypatch.setitem(CONFIG, "public", {"active": True, "domain": "panou.x.ro", "port": 8443, "extra": ["www.x.ro"], "allowed": "Any", "lan_ips": ["192.168.50.101"],
                                           "hub": {"domain": "ai.x.ro", "port": 8600}, "dosare": {"domain": "ocpi.x.ro", "port": 8700},
                                           "ark": {"domain": "ark.x.ro", "port": 3737, "ca": "abc"}})
    monkeypatch.setitem(CONFIG, "site", {"enabled": True, "domain": "www.x.ro", "aliases": [], "direct": []})
    monkeypatch.setitem(CONFIG, "geo", {})
    monkeypatch.setattr(website, "caddy_dir", lambda: tmp_path)
    monkeypatch.setattr(website, "public_ip", lambda: "82.76.0.1")
    monkeypatch.setattr(webguard, "GEO_FILE", tmp_path / "geo.txt")
    monkeypatch.setattr(webguard, "save_config", lambda c: None)
    monkeypatch.setattr(geoip, "ranges", lambda codes, v: [(int(ipaddress.ip_address("5.2.128.0")), int(ipaddress.ip_address("5.2.255.255")))] if v == 4 else [])
    (tmp_path / "ark-ca-abc.crt").write_text("x")
    return CONFIG["public"]


def bloc(nume):
    """Blocul de pe 443 al unui nume, sau None."""
    c = "\n" + website.caddyfile()
    return c.split(f"\n{nume} {{\n", 1)[1].split("\n}\n", 1)[0] if f"\n{nume} {{\n" in c else None


def test_fara_restrictii(pub):
    c = website.caddyfile()
    assert all("reverse_proxy" in bloc(n) and "sm_" not in bloc(n) for n in (*NUME, "ark.x.ro")) and "remote_ip" not in c
    assert "/public/*" in bloc("panou.x.ro") and "\npanou.x.ro:8443 {\n\t@pagina" in c
    assert "\nwww.x.ro:8443 {\n\t@intern" in c and "file_server" in bloc("www.x.ro")        # numele site-ului: panoul doar pe portul lui
    assert "192.168.50.101:8443 {\n\ttls internal\n\t@intern" in c                        # după IP nu se redirecționează nicăieri
    assert webguard.url("panou.x.ro") == "https://panou.x.ro/" and webguard.url("www.x.ro") == "https://www.x.ro:8443/"
    assert c.count("{") == c.count("}")


def test_permis_de_la(pub):
    pub["allowed"] = "LocalSubnet,86.120.10.0/255.255.255.0,1.2.3.4-1.2.3.5"
    c = website.caddyfile()
    assert all("import sm_adrese" in bloc(n) for n in NUME) and "sm_adrese" not in bloc("ark.x.ro") + bloc("www.x.ro")
    assert c.count("(sm_adrese) {") == 1 and "not remote_ip 127.0.0.0/8 ::1/128 private_ranges 86.120.10.0/24 1.2.3.4/31\n\tabort @sm_adrese" in c


@pytest.mark.parametrize("allowed", [None, "Internet", "LocalSubnet,DNS"])
def test_restrictii_necunoscute_raman_pe_portul_vechi(pub, allowed):
    pub["allowed"] = allowed
    c = website.caddyfile()
    assert all(bloc(n) is None and f"{n}:8443" in c for n in NUME) and "@pagina" not in c and webguard.url("ocpi.x.ro") == "https://ocpi.x.ro:8443/"


def test_tari(pub):
    CONFIG["geo"] = {"restrict": {"enabled": True, "countries": ["RO"], "ports": "8443,3389", "trusted": "9.9.9.9"}}
    assert bloc("panou.x.ro") is None                                   # lista nu e pregătită: nimic pe 443 fără ea
    webguard.write_geo()
    nets = webguard.GEO_FILE.read_text().split()
    assert {"5.2.128.0/17", "9.9.9.9/32", "82.76.0.1/32", "192.168.0.0/16", "127.0.0.0/8", "fc00::/7"} <= set(nets)
    assert not any(ipaddress.ip_address("8.8.8.8") in ipaddress.ip_network(n) for n in nets)
    assert all("import sm_tari" in bloc(n) for n in NUME) and "sm_tari" not in bloc("ark.x.ro") + bloc("www.x.ro")
    CONFIG["geo"]["restrict"]["ports"] = "8443,3700-3800"
    assert "import sm_tari" in bloc("ark.x.ro") and "import sm_tari" in bloc("ai.x.ro")
    CONFIG["geo"]["restrict"]["ports"] = "3389"                         # doar Remote Desktop: aplicațiile rămân deschise, ca pe portul lor
    assert "sm_tari" not in website.caddyfile()


def test_tarile_ajung_si_in_serverul_web(pub, monkeypatch):
    n = []
    monkeypatch.setattr(webguard, "apply", lambda: n.append(1))
    monkeypatch.setattr(geoblock, "save_config", lambda c: None)
    monkeypatch.setattr(geoblock, "RULE_DIR", webguard.GEO_FILE.parent / "rules")
    CONFIG["geo"] = {"restrict": {"enabled": True, "countries": ["RO"], "ports": "8443", "trusted": ""}}
    geoblock._apply("igm")
    assert webguard.GEO_FILE.exists() and n == [1] and not geoblock._state["error"]
    CONFIG["geo"]["restrict"]["enabled"] = False
    geoblock._apply("igm")
    assert not webguard.GEO_FILE.exists() and n == [1, 1]


def test_sincronizare(pub, monkeypatch):
    pub.pop("allowed")
    monkeypatch.setattr(webguard, "IS_WINDOWS", True)
    monkeypatch.setattr(settings, "firewall_allowed", lambda: "LocalSubnet")
    assert webguard.sync() and pub["allowed"] == "LocalSubnet" and not webguard.sync()

    def cade():
        raise OSError("x")
    monkeypatch.setattr(settings, "firewall_allowed", cade)
    assert not webguard.sync() and pub["allowed"] == "LocalSubnet"      # o eroare nu șterge ce știam


@pytest.mark.parametrize("ip,afara", [("192.168.50.20", False), ("127.0.0.1", False), ("82.76.0.1", False), ("::ffff:192.168.50.20", False), ("fd00::5", False),
                                      ("?", False), ("5.14.201.1", True), ("2a02:2f00::1", True)])
def test_deschide_in_tab_nou(pub, login, monkeypatch, ip, afara):
    from app import auth, dosare, hub
    monkeypatch.setattr(auth, "client_ip", lambda r: ip)
    monkeypatch.setattr(hub, "overview", lambda: {"found": True, "url": "https://hub.x.ro:8600/"})
    monkeypatch.setattr(dosare.APP, "overview", lambda: {"found": True, "url": "https://dosare.x.ro:8700/"})
    auth.allow_ip(login.token, ip)
    assert webguard.from_outside(ip) is afara
    for local, nume, public in (("https://hub.x.ro:8600/", "hub", "https://ai.x.ro/"), ("https://dosare.x.ro:8700/", "dosare", "https://ocpi.x.ro/")):
        assert webguard.open_url(local, pub[nume], ip) == (public if afara else local)
        assert webguard.open_url(local, {**pub[nume], "pending": True}, ip) == webguard.open_url(local, {}, ip) == local
    assert login.get("/api/hub/overview").json()["open_url"] and login.get("/api/dosare/overview").json()["open_url"]


def test_starea_arata_adresa_fara_port(pub, monkeypatch):
    monkeypatch.setattr(publicaccess, "cert_for", lambda *a: {"ok": True})
    s = publicaccess.status()
    assert s["url"] == "https://panou.x.ro/" and s["extra"][0]["url"] == "https://www.x.ro:8443/"


@pytest.mark.skipif(sys.platform != "win32", reason="firewall-ul Windows")
def test_regula_reala_din_firewall(pub, monkeypatch):
    from app.winops import ps
    monkeypatch.setitem(CONFIG, "panel_firewall_rule", "SM-Proba-Paza")
    ps("New-NetFirewallRule -Name SM-Proba-Paza -DisplayName Proba -Direction Inbound -Action Allow -Protocol TCP -LocalPort 65001 | Out-Null")
    try:
        assert webguard._nets(settings.firewall_allowed()) == []
        ps("Set-NetFirewallRule -Name SM-Proba-Paza -RemoteAddress LocalSubnet,86.120.10.0/24,1.2.3.4-1.2.3.5,9.9.9.9")
        nets = webguard._nets(settings.firewall_allowed())
        assert {"private_ranges", "86.120.10.0/24", "1.2.3.4/31", "9.9.9.9/32"} <= set(nets)
    finally:
        ps("Remove-NetFirewallRule -Name SM-Proba-Paza")
