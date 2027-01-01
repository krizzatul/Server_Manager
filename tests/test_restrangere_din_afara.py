"""Din afara rețelei se pot restrânge doar porturile de care panoul nu are nevoie."""
import pytest

from app import security, winops
from app.config import CONFIG
from app.security import SecurityError

OUT, LAN = "86.120.10.5", "192.168.50.20"
RULES = [("WINRM-HTTP-In-TCP", "5985"), ("RemoteDesktop-UserMode-In-TCP", "3389"), ("NETDIS-WSDEVNT-In-TCP", "5357"), ("ServerManager-Panel", "8443"),
         ("web", "80,443"), ("interval", "8000-9000"), ("tot", "Any"), ("gol", ""), ("RPC", "RPC"), ("amestec", "445,443")]


@pytest.fixture
def w(monkeypatch):
    done = []
    monkeypatch.setattr(security, "IS_WINDOWS", True)
    monkeypatch.setitem(CONFIG, "port", 8444)
    monkeypatch.setitem(CONFIG, "public", {"port": 8443, "active": True})
    monkeypatch.setattr(security, "_raw", lambda force=False: {"allowRules": [{"name": n, "display": n, "ports": p} for n, p in RULES], "rdpPort": 3389})
    monkeypatch.setattr(security, "ps", lambda s, a=None, **k: done.append(a))
    monkeypatch.setattr(security, "_cache", {"risky_ports": ["5985"]})
    return done


@pytest.mark.parametrize("name,ok", [("WINRM-HTTP-In-TCP", True), ("winrm-http-in-tcp", True), ("NETDIS-WSDEVNT-In-TCP", True), ("RemoteDesktop-UserMode-In-TCP", True), ("RPC", True),
                                     ("ServerManager-Panel", False), ("web", False), ("interval", False), ("tot", False), ("gol", False), ("amestec", False), ("lipsă", False)])
def test_regula_din_afara(w, name, ok):
    if ok:
        security.guard_remote(OUT, name)
    else:
        with pytest.raises(SecurityError):
            security.guard_remote(OUT, name)
    security.guard_remote(LAN, name)                      # din birou, ca până acum


def test_reparatiile_din_afara(w):
    for f in ("winrm_local", "risky_local", "rdp_local"):
        security.apply_fix(f, OUT)
    assert len(w) == 3
    with pytest.raises(SecurityError):
        security.apply_fix("panel_local", OUT)
    security._cache["risky_ports"] = ["445"]              # regula „amestec” are și 443
    with pytest.raises(SecurityError):
        security.apply_fix("risky_local", OUT)
    assert len(w) == 3
    security.apply_fix("risky_local", LAN)
    assert len(w) == 4


def test_reguli_necitibile_nu_se_schimba_din_afara(w, monkeypatch):
    def fail(force=False):
        raise winops.WinOpsError("x")
    monkeypatch.setattr(security, "_raw", fail)
    with pytest.raises(SecurityError):
        security.apply_fix("winrm_local", OUT)
    assert not w


def test_regulile_protejate_raman_protejate():
    for n in winops.protected_rules() + ["*", "SM-Geo-RO"]:
        with pytest.raises(winops.WinOpsError):
            winops.check_rule(n)
