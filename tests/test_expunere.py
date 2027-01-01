"""Porturile deschise spre internet: regulile legate de un pachet Windows nu deschid porturile altor programe."""
import os

import pytest

from app import security

PKG = {"name": "MicrosoftWindows.Client.CBS_cw5n1h2txyewy-In-Allow-ServerCapability", "display": "Windows Feature Experience Pack",
       "proto": "Any", "ports": "Any", "remote": "Any", "program": "Any", "pfn": "MicrosoftWindows.Client.CBS_cw5n1h2txyewy", "pkg": ""}
SMB = {"name": "FPS-SMB-In-TCP", "display": "File and Printer Sharing (SMB-In)", "proto": "TCP", "ports": "445", "remote": "Any", "program": "System", "pfn": "", "pkg": ""}


def listen(port, proc="svchost", path=r"C:\Windows\System32\svchost.exe"):
    return {"addr": "0.0.0.0", "port": port, "proc": proc, "path": path}


def found(rules, *ls):
    return [(x["port"], x["rule_name"]) for x in security.exposure({"allowRules": rules, "listen": list(ls)})]


def test_regula_de_pachet_nu_deschide_alte_programe():
    ls = [listen(135), listen(445, "System", ""), listen(443, "caddy", r"C:\caddy\caddy.exe"), listen(49664, "lsass", "")]
    assert found([PKG], *ls) == []
    assert found([{**PKG, "pfn": "", "pkg": "S-1-15-2-1-2-3"}], *ls) == []
    assert found([PKG, SMB], *ls) == [(445, "FPS-SMB-In-TCP")]                 # regula adevărată, nu cea a pachetului


def test_regula_de_pachet_conteaza_pentru_programul_ei():
    sysapp = listen(7000, "WindowsBackupClient", r"C:\Windows\SystemApps\MicrosoftWindows.Client.CBS_cw5n1h2txyewy\WindowsBackupClient.exe")
    store = listen(7001, "app", r"C:\Program Files\WindowsApps\MicrosoftWindows.Client.CBS_1000.26100.275.0_x64__cw5n1h2txyewy\app.exe")
    other = listen(7002, "x", r"C:\Program Files\WindowsApps\Altceva_1.0_x64__8wekyb3d8bbwe\x.exe")
    assert [p for p, _ in found([PKG], sysapp, store, other)] == [7000, 7001]
    assert [p for p, _ in found([{**PKG, "pfn": "", "pkg": "S-1-15-2-1-2-3"}], other, listen(80))] == [7002]


def test_o_regula_deschisa_cu_adevarat_ramane_semnalata():
    for extra in ({"pfn": "", "pkg": ""}, {"pfn": None, "pkg": None}, {"pkg": "Any"}):
        assert found([{**PKG, "pfn": "", **extra, "name": "tot"}], listen(135), listen(3389)) == [(135, "tot"), (3389, "tot")]
    old = {k: v for k, v in SMB.items() if k not in ("pfn", "pkg")}
    assert found([old], listen(445, "System", "")) == [(445, "FPS-SMB-In-TCP")]


def test_regula_wifi_direct_nu_deschide_reteaua():
    wfd = {**SMB, "name": "WiFiDirect-KM-Driver-In-TCP", "display": "WFD Driver-only (TCP-In)", "ports": "Any", "wfd": True}
    assert found([wfd], listen(139, "System", ""), listen(445, "System", "")) == []
    assert found([wfd, SMB], listen(445, "System", "")) == [(445, "FPS-SMB-In-TCP")]
    assert found([{**wfd, "wfd": False}], listen(445, "System", "")) != []       # fără marcaj, numele nu ajunge


def test_mai_multe_reguli_pentru_acelasi_port():
    e = security.exposure({"allowRules": [SMB, {**SMB, "name": "a doua"}, {**SMB, "name": "locală", "remote": "LocalSubnet"}], "listen": [listen(445, "System", "")] * 2})
    assert [(x["rule_name"], x["more"]) for x in e] == [("FPS-SMB-In-TCP", 1)]


@pytest.mark.skipif(os.name != "nt" or not os.environ.get("GITHUB_ACTIONS"), reason="Windows curat, din GitHub Actions")
def test_pe_windows_adevarat():
    from app.winops import ps
    r = security._raw(force=True)
    pk = {x["name"] for x in r["allowRules"] if x["pfn"] or x["pkg"]}
    assert any("Client.CBS" in n for n in pk), "regula Windows nu mai e citită ca regulă de pachet"
    wfd = {x["name"] for x in r["allowRules"] if x["wfd"]}
    assert "WiFiDirect-KM-Driver-In-TCP" in wfd and not [n for n in wfd if not n.startswith(("WiFiDirect", "WirelessDisplay"))], wfd
    assert not [x for x in security.exposure(r) if x["rule_name"] in pk | wfd]
    try:
        ps("New-NetFirewallRule -Name SM-Proba -DisplayName SM-Proba -Direction Inbound -Action Allow -Protocol TCP | Out-Null")
        e = security.exposure(security._raw(force=True))
        assert any(x["port"] == 445 for x in e), e                              # o regulă larg deschisă se vede în continuare
    finally:
        ps("Remove-NetFirewallRule -Name SM-Proba -ErrorAction SilentlyContinue")
        security._cache.clear()
