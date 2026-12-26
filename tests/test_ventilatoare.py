"""Ventilatoarele după temperatura plăcii video: decizia, protecțiile și discuția reală prin SSH cu un iDRAC simulat."""
import socket
import threading
import time
from types import SimpleNamespace

import paramiko
import pytest

from app import alerts, fans, gpu, idrac, idracssh


# ----------------------------------------------------------------- iDRAC simulat (server SSH adevărat, racadm inventat)
class Racadm(paramiko.ServerInterface):
    def __init__(self, sim):
        self.sim = sim

    def check_auth_password(self, user, password):
        self.sim.passwords.append(password)
        return paramiko.AUTH_SUCCESSFUL if (user, password) == ("panou", "parola-de-test") else paramiko.AUTH_FAILED

    def get_allowed_auths(self, user):
        return "password"

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED

    def check_channel_exec_request(self, ch, command):
        cmd = command.decode()
        self.sim.commands.append(cmd)
        threading.Thread(target=self.sim.answer, args=(ch, cmd), daemon=True).start()
        return True


class Sim:
    NAMES = {0: "Low", 1: "High", 2: "Medium", 3: "Max", 255: "Off"}

    def __init__(self):
        self.value, self.readonly, self.hang, self.one_command = 2, False, False, False
        self.passwords, self.commands, self.transports = [], [], []
        self.key = paramiko.ECDSAKey.generate()
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            t = paramiko.Transport(conn)
            t.add_server_key(self.key)
            self.transports.append(t)
            try:
                t.start_server(server=Racadm(self))
            except (paramiko.SSHException, EOFError, OSError):
                pass

    def answer(self, ch, cmd):
        time.sleep(0.05)        # întâi pleacă „comandă acceptată”, apoi răspunsul, ca la un server adevărat
        p = cmd.split()
        assert p[0] == "racadm" and p[2] == "system.thermalsettings.FanSpeedOffset"
        if p[1] == "set" and self.readonly:
            out = "ERROR: RAC1016 : Insufficient user privileges to perform this operation.\r\n"
        elif p[1] == "set":
            self.value = int(p[3])
            out = "[Key=system.Embedded.1#ThermalSettings.1]\r\nObject value modified successfully\r\n"
        else:
            out = f"[Key=System.Embedded.1#ThermalSettings.1]\r\nFanSpeedOffset={self.NAMES[self.value]}\r\n"
        ch.sendall(out.encode())
        if self.hang:
            return              # unele iDRAC-uri lasă canalul deschis după răspuns
        ch.send_exit_status(0)
        ch.close()


@pytest.fixture
def sim(monkeypatch):
    s = Sim()
    monkeypatch.setattr(idracssh, "PORT", s.port)
    monkeypatch.setattr(idracssh, "TIMEOUT", 8)
    monkeypatch.setitem(idrac.CONFIG, "idrac", {"enabled": True, "host": "127.0.0.1", "user": "panou", "password": "parola-de-test"})
    monkeypatch.setitem(idrac.CONFIG, "fans", {})
    monkeypatch.setattr(fans, "save_config", lambda c: None)
    monkeypatch.setattr(idrac, "save_config", lambda c: None)
    monkeypatch.setattr(fans, "_state", {"value": None, "temp": None, "error": "", "error_since": 0.0, "next_try": 0.0,
                                         "read_at": 0.0, "note": "", "failed": False})
    fans._log.clear()
    fans._control.reset()
    yield s
    s.sock.close()
    for t in s.transports:
        t.close()


class Clock:
    """Timp simulat: temperatura plăcii și o trecere a buclei la fiecare 10 secunde."""

    def __init__(self, monkeypatch, t0=1_000_000.0):
        self.now, self.t0, self.read_at = t0, t0, t0
        self.temp = None
        monkeypatch.setattr(gpu, "hottest", lambda: (self.temp, self.read_at))
        monkeypatch.setattr(fans, "time", SimpleNamespace(time=lambda: self.now))      # doar aici, nu și în SSH

    def run(self, seconds, temp=None, lost=False):
        end = self.now + seconds
        while self.now < end:
            self.now += 10
            if not lost:
                self.temp, self.read_at = temp, self.now
            fans.step(self.now, self.t0)


# ----------------------------------------------------------------- SSH
def test_parola_nu_pleaca_spre_alta_cheie(sim):
    fp = fans.check()["fingerprint"]
    assert sim.passwords == []                              # verificarea nu trimite parola
    c = dict(idrac.cfg(), ssh_key="00" * 32)
    with pytest.raises(idracssh.KeyChanged):
        idracssh.read(c)
    with pytest.raises(idracssh.KeyChanged):
        idracssh.read(dict(c, ssh_key=""))
    assert sim.passwords == []
    assert idracssh.read(dict(c, ssh_key=fp)) == 2


@pytest.mark.parametrize("hang", [False, True])
def test_scrie_si_citeste_inapoi(sim, hang):
    sim.hang = hang
    c = dict(idrac.cfg(), ssh_key=idracssh.fingerprint())
    for v in (0, 1, 2, 255):
        assert idracssh.write(v, c) == v == sim.value
    assert set(sim.commands) <= {f"racadm {x}" for x in ["get " + idracssh.OBJ] + [f"set {idracssh.OBJ} {v}" for v in (0, 1, 2, 255)]}
    for bad in ("0; racreset", 7, True, None):
        with pytest.raises(idrac.IdracError):
            idracssh.write(bad, c)


def test_fara_drept_de_scriere_nu_porneste(sim, monkeypatch):
    Clock(monkeypatch).run(0)
    sim.readonly = True
    fp = fans.check()["fingerprint"]
    monkeypatch.setattr(gpu, "hottest", lambda: (30, 1.0))
    with pytest.raises(idrac.IdracError, match="nu are dreptul"):
        fans.enable({"fingerprint": fp}, "t")
    assert not fans.cfg()["enabled"] and not idrac.cfg()["ssh_key"]


def test_parola_gresita(sim):
    c = dict(idrac.cfg(), password="alta", ssh_key=idracssh.fingerprint())
    with pytest.raises(idracssh.LoginRefused):
        idracssh.read(c)


# ----------------------------------------------------------------- control
def _on(sim, monkeypatch, temp=22):
    ck = Clock(monkeypatch)
    ck.temp = temp
    fans.enable({"fingerprint": fans.check()["fingerprint"]}, "t")
    return ck


def test_urca_imediat_si_coboara_dupa_liniste(sim, monkeypatch):
    ck = _on(sim, monkeypatch)
    ck.run(200, 22)
    assert sim.value == 2                                   # încă nu au trecut 5 minute
    ck.run(150, 22)
    assert sim.value == 255
    ck.run(10, 61)
    assert sim.value == 0
    ck.run(10, 79)
    assert sim.value == 1                                   # sare direct pe High
    n = len(sim.commands)
    ck.run(600, 74)
    assert sim.value == 1                                   # 74 e la mai puțin de 5 °C sub prag: rămâne High
    ck.run(320, 66)
    assert sim.value == 2                                   # 66 + 5 ≥ 70: coboară doar până la Medium
    ck.run(320, 40)
    assert sim.value == 255
    assert len([c for c in sim.commands[n:] if " set " in c]) == 2        # scrie doar la schimbare


@pytest.mark.parametrize("pas", [10, 10.05, 10.34, 10.7, 11.45, 14])
def test_coboara_la_orice_ritm_al_citirilor(pas):
    c, now, level, waits = fans.Control(), 0.0, 2, []
    while level == 2 and now < 1000:
        level = c.decide(now, 22, 2, [60, 70, 78])
        if c.wait:
            waits.append(c.wait[1])
        now += pas
    assert level == 0 and now <= 300 + 2 * pas
    assert waits[0] == 300 and waits == sorted(waits, reverse=True)


def test_un_varf_amana_coborarea(sim, monkeypatch):
    ck = _on(sim, monkeypatch, 72)
    ck.run(280, 40)
    ck.run(10, 69)
    ck.run(200, 40)
    assert sim.value == 2


def test_placa_necitita_trece_pe_medium(sim, monkeypatch):
    ck = _on(sim, monkeypatch)
    ck.run(320, 22)
    assert sim.value == 255
    ck.run(40, lost=True)
    assert sim.value == 255
    ck.run(20, lost=True)
    assert sim.value == 2 and "Medium" in fans.status()["note"]
    ck.run(10, 79)
    ck.run(100, lost=True)
    assert sim.value == 1                                   # nu coboară de pe High cât nu vede placa


def test_dupa_repornirea_panoului(sim, monkeypatch):
    ck = _on(sim, monkeypatch)
    ck.run(320, 22)
    assert sim.value == 255
    fans._state.update(value=None, read_at=0.0)             # proces nou, placa nu răspunde
    fans._control.reset()
    ck.t0 = ck.now
    ck.run(40, lost=True)
    assert sim.value == 255
    ck.run(20, lost=True)
    assert sim.value == 2


def test_max_pus_de_mana_nu_scade_cat_e_cald(sim, monkeypatch):
    sim.value = 3
    ck = _on(sim, monkeypatch, 80)
    ck.run(600, 80)
    assert sim.value == 3


def test_oprirea_pune_la_loc_treapta_de_dinainte(sim, monkeypatch):
    ck = _on(sim, monkeypatch)
    ck.run(320, 22)
    assert sim.value == 255
    assert fans.disable("t")["enabled"] is False
    assert sim.value == 2 and not fans.cfg()["restore"]
    n = len(sim.commands)
    ck.run(100, 90)
    assert len(sim.commands) == n                           # oprit înseamnă că nu mai trimite nimic


def test_oprire_nereusita_se_reincearca(sim, monkeypatch):
    ck = _on(sim, monkeypatch)
    ck.run(320, 22)
    sim.readonly = True
    d = fans.disable("t")
    assert d["error"] and d["restoring"] and sim.value == 255
    sim.readonly = False
    ck.run(620, 22)
    assert sim.value == 2 and not fans.status()["restoring"]


def test_scriere_refuzata_ajunge_in_alerte(sim, monkeypatch):
    ck = _on(sim, monkeypatch)
    ck.run(320, 22)
    sent = []
    monkeypatch.setattr(alerts, "notify", lambda ev, title, *a, **k: sent.append((ev, title)))
    st = {"active": {}}
    monkeypatch.setattr(alerts, "time", SimpleNamespace(time=lambda: ck.now))
    sim.readonly = True
    ck.run(10, 80)
    alerts._check_fans(st)
    assert not sent                                         # o eroare trecătoare nu alertează
    ck.run(1300, 80)
    assert fans.status()["error_since"] < ck.now - 1200     # citirea reușită între timp nu ascunde problema
    alerts._check_fans(st)
    assert [e for e, _ in sent] == ["fan_control"]
    sim.readonly = False
    ck.run(620, 80)
    assert sim.value == 1 and not fans.status()["error"]
    alerts._check_fans(st)
    assert sent[-1][1].startswith("Rezolvat")


def test_praguri_si_date_invalide(monkeypatch):
    for bad in (None, [60, 70], [70, 60, 78], [60, 61, 78], [20, 70, 78], [60, 70, 90], ["x", 1, 2]):
        with pytest.raises(idrac.IdracError):
            fans.valid_thresholds(bad)
    for junk in (None, [], "da", {"enabled": "da", "original": True, "thresholds": 5}):
        monkeypatch.setitem(fans.CONFIG, "fans", junk)
        c = fans.cfg()
        assert c == {"enabled": False, "thresholds": [60, 70, 78], "restore": False, "original": None}


def test_conexiunea_nu_se_schimba_cat_e_pornit(sim, monkeypatch):
    _on(sim, monkeypatch)
    for d in ({"host": "192.168.50.7"}, {"host": "127.0.0.1", "enabled": False}):
        with pytest.raises(idrac.IdracError, match="Răcire"):
            idrac.save(d, "t")


def test_starea_nu_scoate_date_de_conectare(sim, monkeypatch):
    _on(sim, monkeypatch)
    out = str(fans.status()) + str(idrac.public_cfg())
    assert "parola-de-test" not in out and idrac.cfg()["ssh_key"] not in out
