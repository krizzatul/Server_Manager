"""Dosarele de sistem Windows și cele cu parole: scriere, citire, copii de umbră, nume cu „*”."""
import os
import uuid
from pathlib import Path

import pytest

from app import files, security, shares, winadmin, winops
from app.config import CONFIG, IS_WINDOWS
from app.winops import WinOpsError


@pytest.fixture
def disc(tmp_path, monkeypatch):
    """Un „C:” de probă."""
    c = Path(os.path.realpath(tmp_path)) / "C"
    for d in ("Windows/System32/config", "Program Files/X", "ProgramData/Y", "Users/ana/Desktop", "Users/ana/AppData/Roaming", "Lucrari", "Caddy"):
        (c / d).mkdir(parents=True)
    (c / "Windows/System32/config/SAM").write_text("CONTURI")
    monkeypatch.setattr(files, "_sys_drive", lambda: c)
    monkeypatch.setenv("SystemRoot", str(c / "Windows"))
    monkeypatch.setattr("app.website.caddy_dir", lambda: c / "Caddy")
    monkeypatch.setitem(CONFIG, "file_roots", [str(c)])
    files._secret["key"] = None
    yield c
    files._secret["key"] = None


@pytest.mark.parametrize("d", ["Windows/System32", "Program Files/X", "ProgramData/Y", "Users/ana/AppData/Roaming"])
def test_in_dosarele_de_sistem_nu_se_scrie(disc, d):
    f = disc / d / "a.txt"; f.write_text("vechi")
    for call in (lambda: files.upload_target(str(disc / d), "x.dll"), lambda: files.make_dir(str(disc / d), "nou"),
                 lambda: files.write_text(str(f), "nou"), lambda: files.rename(str(f), "b.txt"), lambda: files.delete(str(f))):
        with pytest.raises(files.FileError):
            call()
    assert f.read_text() == "vechi" and [x.name for x in (disc / d).iterdir() if x.is_file()] == ["a.txt"]


def test_radacina_discului_si_locurile_obisnuite(disc):
    with pytest.raises(files.FileError, match="rădăcina"):
        files.upload_target(str(disc), "Program.exe")
    files.make_dir(str(disc), "Nou")
    for d in ("Lucrari", "Users/ana/Desktop", "Nou"):
        assert files.upload_target(str(disc / d), "plan.dwg").name == "plan.dwg"


@pytest.mark.parametrize("p", ["Windows/System32/config", "Windows/System32/config/SAM", "Caddy", "Caddy/cheie.key"])
def test_parolele_si_cheile_nu_se_citesc(disc, p):
    with pytest.raises(files.FileError):
        files.safe_path(str(disc / p))


# ------------------------------------------------------------------ copii de umbră
@pytest.fixture
def umbra(disc, tmp_path, monkeypatch):
    """Copia de umbră a „discului” de probă, cu dosarul panoului în ea."""
    dev = Path(os.path.realpath(tmp_path)) / "umbra"
    for d in ("Panou/data", "Panou/app", "Windows/System32/config", "Lucrari/L1", "Lucrari/L1/sub"):
        (dev / d).mkdir(parents=True, exist_ok=True)
        (disc / d).mkdir(parents=True, exist_ok=True)
    (dev / "Panou/data/key.pem").write_text("CHEIE")
    (dev / "Windows/System32/config/SAM").write_text("CONTURI")
    (dev / "Lucrari/L1/plan.txt").write_text("plan")
    monkeypatch.setattr(files, "_panel_dirs", lambda: (disc / "Panou", disc / "Panou" / "data"))
    monkeypatch.setattr(winadmin, "_snap", lambda i: {"device": str(dev), "letter": str(disc), "created": "2026-12-01T10:00"})
    return dev


@pytest.mark.parametrize("rel", ["Panou", "Panou\\data", "Panou\\data\\key.pem", "Panou\\app", "Windows", "Windows\\System32\\config\\SAM", "Windows\\System32"])
def test_din_copie_nu_ies_date_protejate(umbra, disc, rel):
    inainte = sorted(str(x) for x in disc.rglob("*"))
    with pytest.raises(WinOpsError):
        winadmin.vss_restore("x", rel, "t")
    assert sorted(str(x) for x in disc.rglob("*")) == inainte


def test_dosarul_care_cuprinde_date_protejate(umbra, disc, monkeypatch):
    monkeypatch.setattr(files, "_panel_dirs", lambda: (disc / "Lucrari/L1/sub", disc / "Lucrari/L1/sub/data"))
    (disc / "Lucrari/L1/sub/data").mkdir()
    with pytest.raises(WinOpsError, match="cuprinde"):
        winadmin.vss_restore("x", "Lucrari", "t")


def test_numele_trebuie_sa_fie_cel_din_copie(umbra):
    for rel in ("PANOU~1\\data\\key.pem", "Panou.\\data", "Panou \\data"):
        with pytest.raises(WinOpsError):
            winadmin.vss_browse("x", rel)


def test_datele_protejate_nu_se_vad_in_copie(umbra):
    assert {x["name"] for x in winadmin.vss_browse("x", "")["items"]} == {"Panou", "Windows", "Lucrari"}
    for rel in ("Panou\\data", "Windows\\System32\\config"):
        with pytest.raises(WinOpsError):
            winadmin.vss_browse("x", rel)


def test_restaurarea_obisnuita_merge(umbra, disc):
    assert Path(winadmin.vss_restore("x", "Lucrari\\L1\\plan.txt", "t")).read_text() == "plan"
    t = Path(winadmin.vss_restore("x", "Lucrari\\L1", "t"))
    assert t.parent == disc / "Lucrari" and (t / "plan.txt").read_text() == "plan"


@pytest.mark.skipif(IS_WINDOWS, reason="legăturile cer drepturi speciale pe Windows")
def test_legaturile_din_copie_nu_se_urmeaza(umbra, disc):
    (umbra / "Lucrari/L1/leg").symlink_to(umbra / "Panou")
    t = Path(winadmin.vss_restore("x", "Lucrari\\L1", "t"))
    assert not (t / "leg").exists()
    with pytest.raises(WinOpsError, match="Legăturile"):
        winadmin.vss_browse("x", "Lucrari\\L1\\leg\\data")


def test_copia_veche_a_panoului_ramane_inchisa(umbra, disc):
    v = disc / "Panou.vechi_20261201_100000" / "data"; v.mkdir(parents=True); (v / "users.json").write_text("{}")
    files._secret["key"] = None
    with pytest.raises(files.FileError):
        files.safe_path(str(v / "users.json"))


def test_nu_se_partajeaza_ce_cuprinde_parole(disc, monkeypatch):
    (disc / "ArkManager/data").mkdir(parents=True)
    monkeypatch.setattr(files, "_ark_dirs", lambda: [disc / "ArkManager"])
    with pytest.raises(WinOpsError):
        shares._check_path(str(disc / "ArkManager"))


# ------------------------------------------------------------------ nume exacte
@pytest.fixture
def rec(monkeypatch):
    calls = []
    for m in (winops, security, winadmin):
        monkeypatch.setattr(m, "ps", lambda s, a=None, **k: calls.append((s, a)))
    return calls


@pytest.mark.parametrize("n", ["*", "Server*", "servermanager-panel", "SERVERMANAGER-WEB-HTTPS", "sm-geo-RO", "SM-?eo-1", "ServerManager-Pane[l]", "a`*", ""])
def test_regulile_protejate_nu_se_ocolesc(rec, n):
    for fn in (lambda: winops.firewall_rule_delete(n), lambda: winops.firewall_rule_toggle(n, False), lambda: winops.firewall_rule_restrict(n)):
        with pytest.raises(WinOpsError):
            fn()
    assert not rec


def test_servicii_sarcini_si_deblocare_cu_stea(rec):
    for fn in (lambda: winops.service_action("*", "stop"), lambda: winops.service_startup("S*", "Disabled"), lambda: winadmin.task_action("\\", "*", "disable"),
               lambda: winadmin.task_action("\\*", "x", "disable")):
        with pytest.raises(WinOpsError):
            fn()
    for ip in ("*", "1.2.3.*", "", "SM"):
        with pytest.raises(security.SecurityError):
            security.unblock(ip)
    assert not rec
    winops.firewall_rule_delete("{5C1A2B3D-0000-4000-8000-000000000001}")
    winops.service_action("W32Time", "restart")
    assert len(rec) == 2


@pytest.mark.skipif(not IS_WINDOWS, reason="numai pe Windows")
def test_pe_windows_steaua_chiar_atinge_mai_multe_reguli():
    """Motivul verificării: pentru PowerShell, „-Name Proba*” înseamnă toate regulile care încep așa."""
    n = "Proba-" + uuid.uuid4().hex[:8]
    try:
        for i in "12":
            winops.ps("New-NetFirewallRule -Name $env:SM_N -DisplayName $env:SM_N -Direction Inbound -Action Block -Protocol TCP -LocalPort 64999 -Enabled False | Out-Null", {"N": f"{n}-{i}"})
        count = lambda: int(winops.ps("@(Get-NetFirewallRule -Name $env:SM_N -ErrorAction SilentlyContinue).Count", {"N": n + "*"}) or 0)  # noqa: E731
        assert count() == 2
        with pytest.raises(WinOpsError):
            winops.firewall_rule_delete(n + "*")
        assert count() == 2
        winops.firewall_rule_delete(f"{n}-1")
        assert count() == 1
    finally:
        winops.ps("Remove-NetFirewallRule -Name $env:SM_N -ErrorAction SilentlyContinue", {"N": n + "*"})


@pytest.mark.skipif(not IS_WINDOWS, reason="numai pe Windows")
def test_pe_windows_dosarele_adevarate(monkeypatch):
    monkeypatch.setitem(CONFIG, "file_roots", ["C:\\"])
    files._secret["key"] = None
    for p in (r"C:\Windows\System32\config\SAM", r"c:\windows\system32\CONFIG", r"C:\Windows\System32\config\systemprofile\AppData\Roaming\Caddy"):
        with pytest.raises(files.FileError):
            files.safe_path(p)
    for d in (r"C:\Windows\System32", r"C:\Program Files", r"C:\PROGRA~1", r"C:\ProgramData", r"C:\Users\All Users", "C:\\"):
        with pytest.raises(files.FileError):
            files.upload_target(d, "proba.exe")
