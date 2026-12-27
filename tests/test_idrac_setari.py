"""Setările de alimentare și termice din iDRAC: citire, validare, scriere confirmată, prin același iDRAC simulat."""
import pytest

from app import fans, idrac, idracset, idracssh

from test_ventilatoare import Sim

T, P = "system.thermalsettings.", "system.power."
R2 = "system.serverpwr.PSRedPolicy"


SENSORS = """Sensor Type : POWER\r
<Sensor Name>                   <Status>                 <Type>\r
PS1 Status                      Present                  AC\r
PS2 Status                      Present                  AC\r
\r
Sensor Type : VOLTAGE\r
PS1 Voltage 1                   Ok          224.00V             NA          NA\r
\r
Sensor Type : CURRENT\r
<Sensor Name>                 <Status>  <Reading>  <lc>  <uc>  <lnc>  <unc>\r
[Key = iDRAC.Embedded.1#PS1Current1]\r
PS1 Current 1                 Ok      0.6Amps  NA   NA       0Amps [N]      0Amps [N]\r
[Key = iDRAC.Embedded.1#PS2Current2]\r
PS2 Current 2                 Ok      0.0Amps  NA   NA       0Amps [N]      0Amps [N]\r
System Board Pwr Consumption  Ok      140Watts NA   638Watts 0Watts [N]      594Watts [Y]\r
\r
Sensor Type : REDUNDANCY\r
<Sensor Name>                   <Status>                 <Type>\r
System Board Fan Redundancy     Full Redundant           Fan\r
System Board PS Redundancy      Full Redundant           PSU\r
"""


class Full(Sim):
    """racadm cu toate setările, afișate ca în ghidul Dell: nume în loc de numere, câmpuri doar de citit cu #."""
    SHOW = {
        P + "RedundancyPolicy": {0: "Not Redundant", 1: "Input Power Redundant"},
        P + "Hotspare.Enable": {0: "Disabled", 1: "Enabled"}, P + "Hotspare.PrimaryPSU": {1: "PSU1", 2: "PSU2"},
        R2: {0: "Not Redundant", 1: "A/B Grid Redundant"},
        P + "PFCEnable": {0: "Disabled", 1: "Enabled"}, P + "Cap.Enable": {0: "Disabled", 1: "Enabled"},
        T + "ThermalProfile": {0: "Default Thermal Profile Settings", 1: "Maximum Performance", 2: "Minimum Power"},
        T + "AirExhaustTemp": {0: "40", 1: "45", 2: "50", 3: "55", 4: "60", 255: "70"},
        T + "FanSpeedOffset": {0: "Low", 1: "High", 2: "Medium", 255: "Off"},
    }

    def __init__(self):
        super().__init__()
        self.v = {P + "RedundancyPolicy": 0, P + "Hotspare.Enable": 1, P + "Hotspare.PrimaryPSU": 1, P + "PFCEnable": 0,
                  P + "Cap.Enable": 0, P + "Cap.Watts": 181, P + "Cap.MinThreshold": 380, P + "Cap.MaxThreshold": 571,
                  T + "ThermalProfile": 2, T + "AirExhaustTemp": 255, T + "FanSpeedOffset": 2, T + "MinimumFanSpeed": 255,
                  R2: 0, T + "MFSMinimumLimit": 9, T + "MFSMaximumLimit": 100}
        self.groups, self.ignore, self.refuse, self.no_sensors, self.single = True, set(), set(), False, "nume"

    def show(self, o):
        return self.SHOW.get(o, {}).get(self.v[o], str(self.v[o]))

    def answer(self, ch, cmd):
        import time
        time.sleep(0.05)
        p = cmd.split()
        if cmd == "racadm getsensorinfo":
            out = SENSORS
            if self.no_sensors:
                out = "ERROR: Unable to perform requested operation.\r\n"
            ch.sendall(out.encode())
            ch.send_exit_status(0)
            return ch.close()
        names = {k.lower(): k for k in self.v}
        o = names.get(p[2].lower())
        if p[1] == "get" and p[2] in idracssh.GROUPS:
            if self.groups:
                out = "[Key=System.Embedded.1#Group.1]\r\n" + "".join(
                    f"{'#' if 'Limit' in k else ''}{k[len(p[2]) + 1:]}={self.show(k)}\r\n" for k in self.v if k.startswith(p[2]))
            else:
                out = "ERROR: RAC917 : The specified object group is invalid.\r\n"
        elif o is None:
            out = "ERROR: RAC947: Invalid object value specified.\r\n"
        elif p[1] == "get" and p[2].lower().startswith("system.power") and self.single == "valoare":
            out = self.show(o) + "\r\nRAC1248: The RACADM \"System.Power\" group will be deprecated in a future release.\r\n"
        elif p[1] == "get" and self.single == "altceva":
            out = "Raspuns=neasteptat\r\n"
        elif p[1] == "get":
            out = f"[Key=System.Embedded.1#Group.1]\r\n{o.split('.')[-1]}={self.show(o)}\r\n"
        elif o in self.refuse:
            out = "ERROR: RAC947: dependency not met.\r\n"
        else:
            if o not in self.ignore:
                self.v[o] = int(p[3])
                if o == R2:
                    self.v[P + "RedundancyPolicy"] = int(p[3])          # aceeași setare, cu alt nume
            out = "Object value modified successfully\r\n"
        ch.sendall(out.encode())
        ch.send_exit_status(0)
        ch.close()


@pytest.fixture
def full(monkeypatch):
    s = Full()
    monkeypatch.setattr(idracssh, "PORT", s.port)
    monkeypatch.setattr(idracssh, "TIMEOUT", 8)
    monkeypatch.setitem(idrac.CONFIG, "idrac", {"enabled": True, "host": "127.0.0.1", "user": "panou", "password": "parola-de-test"})
    monkeypatch.setitem(idrac.CONFIG, "fans", {})
    monkeypatch.setattr("app.config.save_config", lambda c: None)
    s.psus = [{"name": "PSU1", "health": "OK"}, {"name": "PSU2", "health": "OK"}]
    monkeypatch.setattr(idrac, "summary", lambda force=False: {"psus": s.psus})
    monkeypatch.setattr(idracset, "TRIES", 2)
    monkeypatch.setattr(idracset, "PAUSE", 0.01)
    idracset._cache.clear()
    yield s
    idracset._cache.clear()
    s.sock.close()
    for t in s.transports:
        t.close()


def _trust():
    return idracset.trust({"fingerprint": idracssh.fingerprint()}, "t")


def _sets(s):
    return [c for c in s.commands if " set " in c]


def test_cere_intai_cheia_ssh(full):
    assert idracset.get() == {"need_key": True} and full.passwords == []
    with pytest.raises(idrac.IdracError):
        idracset.trust({"fingerprint": "00" * 32}, "t")
    assert full.passwords == [] and not idrac.cfg()["ssh_key"]
    assert _trust()["need_key"] is False


@pytest.mark.parametrize("groups", [True, False])
def test_citeste_setarile(full, groups):
    full.groups = groups
    d = _trust()
    assert {k: v["value"] for k, v in d["items"].items()} == {
        "redundancy": 0, "hotspare": 1, "primary": 1, "pfc": 0, "cap": 0, "profile": 2, "exhaust": 255, "offset": 2, "minfan": 255}
    assert (d["limits"]["watts"], d["limits"]["watts_min"], d["limits"]["watts_max"]) == (181, 380, 571)
    n = len(full.commands)
    idracset.get()
    assert len(full.commands) == n                          # a doua oară vine din memorie
    assert not _sets(full)


def test_curentul_surselor(full):
    d = _trust()
    assert d["load"] == {"amps": {"1": 0.6, "2": 0.0}, "redundancy": "Full Redundant"}
    full.no_sensors = True                                  # fără senzori, setările rămân disponibile
    d = idracset.get(True)
    assert d["load"] == {"amps": {}, "redundancy": None} and d["items"]["redundancy"]["value"] == 0


def test_schimba_si_confirma(full):
    _trust()
    for key, value, obj in (("redundancy", 1, P + "RedundancyPolicy"), ("primary", 2, P + "Hotspare.PrimaryPSU"),
                            ("exhaust", 4, T + "AirExhaustTemp"), ("minfan", 20, T + "MinimumFanSpeed"), ("offset", 255, T + "FanSpeedOffset")):
        d = idracset.change({"key": key, "value": value}, "t")
        assert full.v[obj] == value == d["items"][key]["value"]
    n = len(_sets(full))
    idracset.change({"key": "minfan", "value": 20}, "t")
    assert len(_sets(full)) == n                            # aceeași valoare: nu mai scrie


def test_valori_nepermise_nu_pleaca(full):
    _trust()
    for key, value in (("redundancy", 2), ("minfan", 5), ("minfan", 101), ("cap", 181), ("cap", 900), ("exhaust", 7), ("profile", 3),
                       ("hotspare", "1; racadm racreset"), ("primary", True), ("altceva", 1), (None, None)):
        with pytest.raises(idrac.IdracError):
            idracset.change({"key": key, "value": value}, "t")
    assert not _sets(full)
    with idracssh.Session() as s:
        for name in ("idrac.users.2.password", "system.power.Cap.Watts 5"):
            with pytest.raises(idrac.IdracError):
                s.set(name, 1)
            with pytest.raises(idrac.IdracError):
                s.get(name)


def test_sursa_defecta_opreste_schimbarea(full):
    _trust()
    full.psus[1]["health"] = "Critical"
    for key in ("redundancy", "hotspare", "primary"):
        with pytest.raises(idrac.IdracError, match="PSU2"):
            idracset.change({"key": key, "value": 1}, "t")
    full.psus.pop()
    with pytest.raises(idrac.IdracError, match="două surse"):
        idracset.change({"key": "redundancy", "value": 1}, "t")
    assert not _sets(full)


def test_limita_de_consum_nu_porneste_cu_valoarea_veche(full):
    _trust()
    full.refuse = {P + "Cap.Watts"}
    with pytest.raises(idrac.IdracError):
        idracset.change({"key": "cap", "value": 500}, "t")
    assert full.v[P + "Cap.Enable"] == 0
    full.refuse = set()
    idracset.change({"key": "cap", "value": 500}, "t")
    assert (full.v[P + "Cap.Enable"], full.v[P + "Cap.Watts"]) == (1, 500)
    watts = next(i for i, c in enumerate(full.commands) if "set" in c and "Cap.Watts 500" in c)
    assert watts < next(i for i, c in enumerate(full.commands) if "Cap.Enable 1" in c)
    idracset.change({"key": "cap", "value": 0}, "t")
    assert full.v[P + "Cap.Enable"] == 0


def test_idrac_ignora_schimbarea(full):
    _trust()
    full.ignore = {P + "Hotspare.Enable"}
    with pytest.raises(idrac.IdracError, match="arată în continuare"):
        idracset.change({"key": "hotspare", "value": 0}, "t")


@pytest.mark.parametrize("groups,single", [(True, "valoare"), (False, "valoare"), (True, "altceva"), (False, "nume")])
def test_schimba_oricum_ar_raspunde_idrac(full, groups, single):
    full.groups, full.single = groups, single
    _trust()
    for key, value, obj in (("redundancy", 1, "RedundancyPolicy"), ("hotspare", 0, "Hotspare.Enable"), ("primary", 2, "Hotspare.PrimaryPSU"),
                            ("pfc", 1, "PFCEnable"), ("cap", 500, "Cap.Watts")):
        d = idracset.change({"key": key, "value": value}, "t")
        assert full.v[P + obj] == value and d["items"][key]["value"] == (1 if key == "cap" else value)


def test_raspunsul_necunoscut_apare_in_mesaj(full):
    _trust()
    full.groups, full.single = False, "altceva"
    with pytest.raises(idrac.IdracError, match="Raspuns=neasteptat"):
        idracset.change({"key": "redundancy", "value": 1}, "t")
    assert not _sets(full)


@pytest.mark.parametrize("cum", ["ignora", "refuza"])
def test_redundanta_prin_al_doilea_nume(full, cum):
    _trust()
    (full.ignore if cum == "ignora" else full.refuse).add(P + "RedundancyPolicy")
    d = idracset.change({"key": "redundancy", "value": 1}, "t")
    assert d["items"]["redundancy"]["value"] == 1 and full.v[R2] == 1


def test_refuzul_spune_ce_a_raspuns_idrac(full):
    _trust()
    full.refuse = {P + "RedundancyPolicy", R2}
    with pytest.raises(idrac.IdracError) as e:
        idracset.change({"key": "redundancy", "value": 1}, "t")
    assert "dependency not met" in str(e.value) and "PSRedPolicy" in str(e.value)
    assert idracset.get()["items"]["redundancy"]["value"] == 0


def test_idrac_revine_singur(full, monkeypatch):
    _trust()
    real = idracset._put

    def put(s, objs, key, value, name):
        real(s, objs, key, value, name)
        full.v[P + "RedundancyPolicy"] = 0
    monkeypatch.setattr(idracset, "_put", put)
    with pytest.raises(idrac.IdracError, match="a revenit singur"):
        idracset.change({"key": "redundancy", "value": 1}, "t")


def test_turatia_suplimentara_cat_e_automata(full, monkeypatch):
    _trust()
    monkeypatch.setitem(idrac.CONFIG, "fans", {"enabled": True, "original": 2})
    with pytest.raises(idrac.IdracError, match="Răcire"):
        idracset.change({"key": "offset", "value": 0}, "t")
    assert idracset.get()["fans_auto"] is True and fans.cfg()["enabled"]


@pytest.mark.parametrize("key,raw,want", [
    ("redundancy", "Not Redundant", 0), ("redundancy", "1", 1), ("redundancy", "N/A", None), ("primary", "PSU1 and PSU3", None),
    ("exhaust", "Default, 70 °C", 255), ("exhaust", "2", 2), ("exhaust", "40", 0), ("profile", "Minimum Power", 2),
    ("cap", "Enabled", 1), ("watts", "181 W | 618 BTU/hr", 181), ("minfan", "255", 255), ("hotspare", "", None)])
def test_texte_racadm(key, raw, want):
    assert idracset.parse(key, raw) == want
