"""Panoul nu te lasă să-ți tai din greșeală accesul și repornește singur serverul web prin care se ajunge la el."""
import os

import psutil
import pytest

from app import accessguard as G
from app import publicaccess, runtime, security, website, winops
from app.config import CONFIG
from app.winops import WinOpsError

OUT, LAN = "86.120.10.5", "192.168.50.20"


@pytest.fixture
def pub(monkeypatch):
    monkeypatch.setitem(CONFIG, "port", 8444)
    monkeypatch.setitem(CONFIG, "public", {"active": True, "port": 8443, "domain": "panou.exemplu.ro"})


def rule(**k):
    return {"direction": "Inbound", "action": "Block", "protocol": "TCP", "localPort": "Any", "remoteAddress": "Any", "program": "", **k}


@pytest.mark.parametrize("k", [{}, {"localPort": "443"}, {"localPort": "80"}, {"localPort": "8443"}, {"localPort": "22,443"}, {"localPort": "8000-9000"}, {"protocol": "Any"},
                               {"remoteAddress": "0.0.0.0/0"}, {"remoteAddress": "86.120.0.0/16"}, {"remoteAddress": "1.2.3.4," + OUT}, {"remoteAddress": "86.0.0.0-87.0.0.0"},
                               {"program": r"C:\caddy\caddy.exe"}, {"program": "Any"}])
def test_regula_care_taie_accesul(pub, k):
    with pytest.raises(WinOpsError):
        G.check_block_rule(rule(**k), OUT)


@pytest.mark.parametrize("k", [{"action": "Allow"}, {"direction": "Outbound"}, {"protocol": "UDP"}, {"localPort": "3389"}, {"localPort": "5000-5100"},
                               {"remoteAddress": "1.2.3.4"}, {"remoteAddress": "LocalSubnet"}, {"program": r"C:\x\joc.exe"}])
def test_regula_permisa(pub, k):
    G.check_block_rule(rule(**k), OUT)


def test_pornirea_unei_reguli_vechi(pub, monkeypatch):
    monkeypatch.setattr(winops, "list_firewall_rules", lambda force=False: [{"name": "Veche", **rule()}, {"name": "Buna", **rule(localPort="25")}])
    with pytest.raises(WinOpsError):
        G.check_rule_enable("veche", OUT)
    G.check_rule_enable("Buna", OUT); G.check_rule_enable("lipsa", OUT)


def test_procese(pub, monkeypatch):
    me = psutil.Process()
    for pid in [me.pid, *(p.pid for p in me.parents())]:
        with pytest.raises(WinOpsError):
            G.check_process(pid)
    class Ps:                                                       # un proces caddy.exe care nu e al panoului
        Process = staticmethod(lambda pid=None: me if pid is None else type("P", (), {"name": lambda s: "caddy.exe"})())
    monkeypatch.setattr(G, "psutil", Ps)
    with pytest.raises(WinOpsError):
        G.check_process(999999)
    CONFIG["public"]["active"] = False
    G.check_process(999999)


def test_servicii_si_sarcini(pub):
    for n, a in (("BFE", "stop"), ("mpssvc", "restart"), ("Dhcp", "Disabled"), ("Schedule", "Manual")):
        with pytest.raises(WinOpsError):
            G.check_service(n, a)
    for n, a in (("BFE", "start"), ("Dhcp", "Automatic"), ("Spooler", "stop"), ("MariaDB", "restart")):
        G.check_service(n, a)
    for n in ("ServerManager", "servermanager-web"):
        with pytest.raises(WinOpsError):
            G.check_task(n, "stop")
    G.check_task("ServerManager", "run"); G.check_task("eSurveyAIHub", "stop")
    CONFIG["public"]["active"] = False
    G.check_task("ServerManager-Web", "stop")                       # fără adresă publică, panoul nu trece prin Caddy


def test_oprirea_si_adresa_publica_doar_din_birou(pub, monkeypatch):
    for fn in (G.check_shutdown, G.check_public_off):
        with pytest.raises(WinOpsError):
            fn(OUT)
        fn(LAN)
    monkeypatch.setattr(security, "IS_WINDOWS", True)
    monkeypatch.setattr(security, "ps", lambda *a, **k: pytest.fail("nu trebuia schimbat nimic"))
    for ip in (OUT, LAN):
        with pytest.raises(security.SecurityError):
            security.apply_fix("panel_local", ip)


@pytest.fixture
def web(pub, monkeypatch):
    class W:
        up, ports, heals, busy, log, done = True, {443, 8443}, True, False, [], []
    w = W()
    w.log, w.done = [], []

    def start():
        w.done.append("start")
        if w.heals:
            w.up, w.ports = True, {443, 8443}

    def control(a):
        w.done.append(a)
        if w.heals:
            w.up, w.ports = True, {443, 8443}
    monkeypatch.setattr(website, "is_running", lambda: w.up)
    monkeypatch.setattr(website, "ensure_running", start)
    monkeypatch.setattr(website, "control", control)
    monkeypatch.setattr(G, "_answers", lambda p: p in w.ports)
    monkeypatch.setattr(G, "_busy", lambda: w.busy)
    monkeypatch.setattr(publicaccess, "_audit", lambda u, a, d: w.log.append(d))
    monkeypatch.setattr(publicaccess, "revert_config", lambda r: w.done.append("revenire"))
    monkeypatch.setattr(runtime, "request_restart", lambda *a, **k: w.done.append("restart panou"))
    monkeypatch.setattr(G.alerts, "notify", lambda ev, t, x, sev="warn", fields=None: w.done.append((ev, sev)))
    monkeypatch.setattr(G, "_st", {"miss": 0, "tries": 0, "next": 0.0, "front": True})
    w.t = 1000.0

    def run(n):
        for _ in range(n):
            w.t += G.EVERY
            G.step(w.t)
    w.run = run
    return w


def test_caddy_oprit_e_repornit_dupa_un_minut(web):
    web.run(5)
    assert web.done == []
    web.up, web.ports = False, set()
    web.run(2)
    assert web.done == []                                           # o repornire obișnuită durează câteva secunde
    web.run(3)
    assert web.done == ["start"] and "răspunde din nou" in web.log[-1] and G._st["tries"] == 0


def test_caddy_blocat_e_repornit(web):
    web.ports = {443}
    web.run(3)
    assert web.done == ["restart"]


def test_nu_se_amesteca_in_schimbarile_panoului(web):
    web.up, web.busy = False, True
    web.run(20)
    web.busy = False
    CONFIG["public"]["pending"] = True
    web.run(20)
    CONFIG["public"].update(pending=False, active=False)
    web.run(20)
    assert web.done == []


def test_daca_nu_mai_porneste_panoul_revine_pe_portul_lui(web):
    web.up, web.ports, web.heals = False, set(), False
    web.run(100)
    i = web.done.index("revenire")
    assert web.done[:i] == ["start"] * G.GIVE_UP + [("site_down", "crit")] and web.done[i + 1] == "restart panou"
    assert web.done.count("revenire") <= 2


def test_doar_443_cade_nu_strica_adresa_publica(web):
    web.ports, web.heals = {8443}, False                            # la panou se ajunge: nu se renunță la adresa publică
    web.run(400)
    assert web.done == ["restart"]                                  # o încercare, apoi e lăsat în pace


def test_443_inchis_din_setari_nu_e_o_problema(web):
    G._st["front"] = False
    web.ports = {8443}
    web.run(100)
    assert web.done == []
    web.ports = {443, 8443}; web.run(1)
    web.ports = {8443}; web.run(5)                                  # a mers și s-a oprit: se încearcă
    assert web.done == ["restart"]


def test_o_eroare_la_pornire_nu_opreste_paza(web, monkeypatch):
    web.up, web.ports = False, set()

    def fail():
        web.done.append("x")
        raise website.SiteError("port ocupat")
    monkeypatch.setattr(website, "ensure_running", fail)
    web.run(10)
    assert web.done.count("x") >= 2 and "port ocupat" in web.log[0]


def test_paza_reala_de_port():
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen()
    p = s.getsockname()[1]
    assert G._answers(p)
    s.close()
    assert not G._answers(p)
    assert G._busy() in (True, False)


def test_rutele_folosesc_paza(login, pub, monkeypatch):
    """Refuzul ajunge la cine apasă butonul, înainte să se cheme vreo comandă Windows."""
    from app import power, winadmin
    ran = []
    for m in (winops, winadmin, security):
        monkeypatch.setattr(m, "ps", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(power, "schedule", lambda *a: ran.append(a))
    monkeypatch.setattr(publicaccess, "disable", lambda u: ran.append(u))
    monkeypatch.setattr(G, "outside", lambda ip: True)
    for url, body in (("/api/firewall/rule", {**rule(), "display": "x", "profile": "Any"}), ("/api/power", {"action": "shutdown", "when": "now"}),
                      ("/api/settings/public", {"enable": False}), ("/api/services/action", {"name": "BFE", "action": "stop"}),
                      ("/api/services/action", {"name": "Dhcp", "action": "startup", "mode": "Disabled"}),
                      ("/api/tasks/action", {"path": "\\", "name": "ServerManager", "action": "stop"}), (f"/api/processes/{os.getppid()}/kill", {})):
        r = login.post(url, json=body)
        assert r.status_code == 400 and any(w in r.text for w in ("panou", "rețele")), (url, r.status_code, r.text)
    assert ran == []
