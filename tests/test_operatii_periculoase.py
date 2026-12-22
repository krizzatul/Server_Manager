"""Operațiile care pot strica serverul: discuri, repornire, conturi Windows, sarcini, partajări, servicii, firewall.

PowerShell e înlocuit cu un înregistrator: verificăm ce ar rula, fără să ruleze nimic. Regula comună a tuturor
testelor: când o operație trebuie refuzată, la Windows nu ajunge nicio comandă.
"""
import json
import re

import pytest

from app import disks, power, shares, winadmin, winops
from app.winops import WinOpsError

GB = 1024 ** 3
RAU = "x'; Remove-Item C:\\ -Recurse; '"


class Rec:
    def __init__(self):
        self.calls = []

    def __call__(self, script, args=None, timeout=60):
        self.calls.append((script, {k: str(v) for k, v in (args or {}).items()}))
        return None


@pytest.fixture
def rec(monkeypatch):
    r = Rec()
    for m in (disks, shares, winadmin, winops, power):
        monkeypatch.setattr(m, "ps", r)
    winops._cache.clear()
    yield r
    winops._cache.clear()


def refuzat(rec, fn, *a, match=None):
    n = len(rec.calls)
    with pytest.raises(WinOpsError, match=match):
        fn(*a)
    assert len(rec.calls) == n, "operația refuzată a ajuns totuși la Windows"


# ------------------------------------------------------------------ discuri
def _p(n, letter, **k):
    return {"n": n, "letter": letter, "fs": "NTFS", "kind": "data", "size": 100 * GB, "offset": n * 200 * GB,
            "protected": [], "shared": False, **k}


@pytest.fixture
def dsk(monkeypatch, rec):
    d = {"disks": [
        {"n": 0, "protected": True, "style": "GPT", "offline": False, "readonly": False, "free": [],
         "parts": [_p(1, "", kind="efi", protected=["partiție efi de sistem"]), _p(2, "C", protected=["Windows"])]},
        {"n": 1, "protected": False, "style": "GPT", "offline": False, "readonly": False,
         "parts": [_p(1, "D"), _p(2, "E", shared=True), _p(3, "")],
         "free": [{"offset": 300 * GB, "size": 50 * GB}]}]}
    monkeypatch.setattr(disks, "overview", lambda: d)
    return d


@pytest.mark.parametrize("a", ["format", "delete"])
def test_disc_protejat_sau_partajat_nu_se_sterge(rec, dsk, a):
    refuzat(rec, disks.action, {"action": a, "disk": 0, "part": 2, "confirm": "C"}, match="protejat")
    refuzat(rec, disks.action, {"action": a, "disk": 0, "part": 1, "confirm": "1"}, match="protejat")
    refuzat(rec, disks.action, {"action": a, "disk": 1, "part": 2, "confirm": "E"}, match="partaj")


@pytest.mark.parametrize("confirm", ["", "E", "D:x", "da", None])
def test_stergerea_cere_litera_exacta(rec, dsk, confirm):
    refuzat(rec, disks.action, {"action": "delete", "disk": 1, "part": 1, "confirm": confirm}, match="Confirmarea")


def test_stergerea_corecta_atinge_doar_partitia_ceruta(rec, dsk):
    disks.action({"action": "delete", "disk": 1, "part": 1, "confirm": "d:"})
    (s, a), = rec.calls
    assert s.startswith("Remove-Partition") and (a["D"], a["P"]) == ("1", "1")


def test_stergerea_reciteste_discurile(rec, dsk):
    winops._cache["disks"] = (9e12, "lista veche")
    disks.action({"action": "delete", "disk": 1, "part": 1, "confirm": "D"})
    assert "disks" not in winops._cache


@pytest.mark.parametrize("size", [None, 0, "0", -5, 100, 500])
def test_micsorare_marimi_gresite(rec, dsk, size):
    refuzat(rec, disks.action, {"action": "shrink", "disk": 1, "part": 1, "size_gb": size})


def test_micsorare_sub_minimul_windows(rec, dsk):
    winops._cache["disks:size:1:1"] = (9e12, {"min": 40 * GB, "max": 100 * GB})
    refuzat(rec, disks.action, {"action": "shrink", "disk": 1, "part": 1, "size_gb": 30}, match="40.0 GB")
    disks.action({"action": "shrink", "disk": 1, "part": 1, "size_gb": 60})
    assert rec.calls[-1][1]["S"] == str(60 * GB)


def test_extinderea_nu_depaseste_spatiul_liber(rec, dsk):
    disks.action({"action": "extend", "disk": 1, "part": 1, "size_gb": 9999})
    assert int(rec.calls[-1][1]["S"]) == 150 * GB
    refuzat(rec, disks.action, {"action": "extend", "disk": 1, "part": 3}, match="spațiu nealocat")


def test_litera_si_offline(rec, dsk):
    refuzat(rec, disks.action, {"action": "letter", "disk": 0, "part": 2, "letter": "X"})
    refuzat(rec, disks.action, {"action": "letter", "disk": 1, "part": 1, "letter": "C"}, match="invalid")
    refuzat(rec, disks.action, {"action": "letter", "disk": 1, "part": 1, "letter": "E"}, match="folosit")
    refuzat(rec, disks.action, {"action": "offline", "disk": 0}, match="sistem")
    refuzat(rec, disks.action, {"action": "init", "disk": 1}, match="deja")
    refuzat(rec, disks.action, {"action": "altceva", "disk": 1})


# ------------------------------------------------------------------ repornire / oprire
@pytest.fixture
def pw(monkeypatch, tmp_path):
    cmds = []
    monkeypatch.setattr(power, "IS_WINDOWS", True)
    monkeypatch.setattr(power, "STATE", tmp_path / "power.json")
    monkeypatch.setattr(power, "_shutdown", lambda a: (cmds.append(a), (0, ""))[1])
    monkeypatch.setattr(power.alerts, "notify", lambda *a, **k: None)
    return cmds


def test_repornire_argumente(pw):
    power.schedule("restart", "in", 10, "", 'motiv "cu ghilimele"\n', "igm")
    assert pw[0] == ["/a"]                       # întâi anulează programarea veche
    assert pw[1][:3] == ["/r", "/t", "600"]
    assert '"' not in pw[1][-1] and "\n" not in pw[1][-1]
    power.schedule("shutdown", "now", 0, "", "", "igm")
    assert pw[-1][:3] == ["/s", "/t", "15"]


@pytest.mark.parametrize("a,w,at", [("format", "now", ""), ("restart", "at", "25:00"), ("restart", "at", "9:5"), ("restart", "cândva", "")])
def test_repornire_refuzata(pw, a, w, at):
    with pytest.raises(WinOpsError):
        power.schedule(a, w, 0, at, "", "igm")
    assert pw == []


def test_ora_trecuta_inseamna_maine(pw):
    from datetime import datetime, timedelta
    t = datetime.now() - timedelta(minutes=5)
    r = power.schedule("restart", "at", 0, f"{t:%H:%M}", "", "igm")
    assert datetime.fromisoformat(r["at"]) > datetime.now()
    assert 0 < int(pw[-1][2]) <= 86400


# ------------------------------------------------------------------ conturi Windows și sarcini
def _u(name, admin=False, enabled=True, builtin=None):
    return {"name": name, "admin": admin, "enabled": enabled, "builtin": builtin}


@pytest.fixture
def conturi(monkeypatch, rec):
    lst = [_u("Administrator", True, True, "administratorul încorporat"), _u("igm", True, False), _u("ana")]
    monkeypatch.setattr(winadmin, "users", lambda: {"users": lst})
    return lst


def test_ultimul_administrator_nu_se_poate_pierde(rec, conturi):
    for a in ("disable", "admin_off", "delete"):
        refuzat(rec, winadmin.user_action, {"action": a, "name": "administrator"}, "igm")
    conturi[1]["enabled"] = True                 # acum există un al doilea administrator activ
    winadmin.user_action({"action": "disable", "name": "Administrator"}, "igm")
    assert rec.calls[-1][0].startswith("Disable-LocalUser")
    refuzat(rec, winadmin.user_action, {"action": "delete", "name": "Administrator"}, "igm", match="încorporat")


def test_parole_si_nume_de_cont(rec, conturi):
    refuzat(rec, winadmin.user_action, {"action": "create", "name": "ion", "password": "scurta"}, "igm")
    refuzat(rec, winadmin.user_action, {"action": "create", "name": RAU, "password": "o-parola-lunga"}, "igm")
    refuzat(rec, winadmin.user_action, {"action": "password", "name": "ana", "password": "scurta"}, "igm")
    refuzat(rec, winadmin.user_action, {"action": "delete", "name": "nimeni"}, "igm", match="nu există")


def test_valorile_nu_ajung_in_textul_scriptului(rec, conturi):
    winadmin.user_action({"action": "create", "name": "ion", "password": RAU, "full": RAU, "desc": RAU}, "igm")
    winadmin.user_action({"action": "password", "name": "ana", "password": RAU}, "igm")
    winops.service_action(RAU, "stop")
    for script, _ in rec.calls:
        assert "Remove-Item" not in script


def test_sarcinile_panoului_nu_se_dezactiveaza(rec):
    refuzat(rec, winadmin.task_action, "\\", "ServerManager", "disable")
    refuzat(rec, winadmin.task_action, "\\", "servermanager-ollama", "disable")
    refuzat(rec, winadmin.task_action, "\\..\"", "x", "run")
    refuzat(rec, winadmin.task_action, "\\", "x", "delete")
    winadmin.task_action("\\", "eSurveyAIHub", "run")
    assert rec.calls[-1][0].startswith("Start-ScheduledTask")


@pytest.mark.parametrize("rel", ["..\\..\\Windows", "a/../../b", "C:\\x", "x\\D:"])
def test_copii_de_umbra_nu_ies_din_copie(rel):
    with pytest.raises(WinOpsError):
        winadmin._inside({"device": "X"}, rel)


# ------------------------------------------------------------------ partajări
@pytest.fixture
def part(monkeypatch, rec, tmp_path):
    from app.config import CONFIG
    monkeypatch.setitem(CONFIG, "file_roots", [str(tmp_path)])
    monkeypatch.setattr(shares, "_local_users", lambda: {"ana"})
    monkeypatch.setattr(shares, "overview", lambda: {"shares": [
        {"name": "C$", "special": True, "path": "C:\\"}, {"name": "Date", "special": False, "path": "D:\\Date"}]})
    monkeypatch.setattr(shares, "_check_path", lambda p: p)
    return tmp_path


def test_partajare_refuzata(rec, part):
    ok = [{"user": "ana", "right": "Read"}]
    refuzat(rec, shares.create, {"name": RAU, "path": "D:\\x", "access": ok}, match="Nume")
    refuzat(rec, shares.create, {"name": "a", "path": "D:\\x", "access": []}, match="cel puțin un cont")
    refuzat(rec, shares.create, {"name": "a", "path": "D:\\x", "access": [{"user": "necunoscut", "right": "Read"}]})
    refuzat(rec, shares.create, {"name": "a", "path": "D:\\x", "access": [{"sid": "S-1-5-18", "right": "Full"}]})
    refuzat(rec, shares.create, {"name": "a", "path": "D:\\x", "access": [{"user": "ana", "right": "Owner"}]})
    refuzat(rec, shares.remove, "c$", match="sistem")
    refuzat(rec, shares.remove, "altceva", match="nu există")
    refuzat(rec, shares.close_session, "1; whoami")


def test_partajare_creata(rec, part):
    shares.create({"name": "Lucrări".replace("ă", "a"), "path": "D:\\x", "desc": RAU, "access": [{"user": "ana", "right": "Change"}]})
    s, a = rec.calls[-1]
    assert json.loads(a["ACC"]) == [{"user": "ana", "right": "Change"}] and "Remove-Item" not in s


def test_dosarul_panoului_nu_se_partajeaza(monkeypatch):
    from app import files
    from app.config import BASE_DIR
    monkeypatch.setattr(files, "safe_path", lambda p: __import__("pathlib").Path(p))
    for p in (BASE_DIR, BASE_DIR / "app", BASE_DIR.parent):
        with pytest.raises(WinOpsError):
            shares._check_path(str(p))


# ------------------------------------------------------------------ servicii și firewall
def test_servicii(rec):
    refuzat(rec, winops.service_action, "Spooler", "delete")
    refuzat(rec, winops.service_startup, "Spooler", "Boot")
    winops.service_action("Spooler", "restart")
    assert rec.calls[-1][1] == {"NAME": "Spooler"}


def test_regula_panoului_nu_se_atinge(rec):
    for name in winops.protected_rules() + ["SM-Geo-1"]:
        refuzat(rec, winops.firewall_rule_delete, name)
        refuzat(rec, winops.firewall_rule_toggle, name, False)


@pytest.mark.parametrize("k,v", [("display", ""), ("direction", "Both"), ("action", "Drop"), ("protocol", "ICMP"), ("profile", "x"),
                                 ("localPort", "80;calc"), ("remoteAddress", "1.2.3.4 ; x"), ("localPort", "abc")])
def test_regula_de_firewall_invalida(rec, k, v):
    d = {"display": "test", "direction": "Inbound", "action": "Allow", "protocol": "TCP", "profile": "Any", "localPort": "80"}
    refuzat(rec, winops.firewall_rule_create, {**d, k: v})
    assert re.match(r"SM-\d+$", winops.firewall_rule_create(d))
