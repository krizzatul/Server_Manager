"""Codul versiunii: o arhivă schimbată pe GitHub nu se instalează."""
import io
import subprocess
import sys
import zipfile

import pytest

from app import dosare, hub, updater, vercode
from app.config import BASE_DIR, CONFIG
from test_actualizari import BASE, _zip


def cod(data, prefix="x/"):
    return vercode.fingerprint(zipfile.ZipFile(io.BytesIO(data)), prefix)


@pytest.fixture
def upd(monkeypatch):
    porniri = []
    monkeypatch.setitem(CONFIG, "update", {"repo": "a/b"})
    monkeypatch.setitem(updater._state, "busy", False)
    monkeypatch.setattr(updater.threading, "Thread", lambda target, daemon=None: type("T", (), {"start": lambda s: porniri.append(1)})())
    yield porniri
    updater._state.update(busy=False, step="")


def test_codul_nu_depinde_de_felul_arhivei():
    a = _zip(BASE)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
        for n in reversed(BASE):
            z.writestr("alt-nume/" + n[2:], BASE[n])
    assert cod(a) == cod(b.getvalue(), "alt-nume/") and len(vercode.clean(cod(a))) == 20
    for alt in ({**BASE, "x/app/main.py": " "}, {**BASE, "x/app/nou.py": ""}, {k: v for k, v in BASE.items() if "index" not in k},
                {("x/app/Main.py" if k == "x/app/main.py" else k): v for k, v in BASE.items()}):
        assert cod(_zip(alt)) != cod(a)


def test_doar_arhiva_cu_codul_ei(upd):
    a, rau = _zip(BASE), _zip({**BASE, "x/app/main.py": "import os"})
    c = cod(a)
    for data, v in ((a, ""), (a, "  "), (rau, c), (a, c[:-1]), (a, "AAAA-AAAA-AAAA-AAAA-AAAA")):
        with pytest.raises(updater.UpdateError):
            updater.apply(data, "t", "t", v)
    assert not upd
    updater.apply(a, "t", "t", " " + c.lower().replace("-", " ") + " ")
    assert upd == [1]


def test_numele_repetate_sunt_refuzate(upd):
    b = io.BytesIO(_zip(BASE))
    c = cod(b.getvalue())
    with pytest.warns(UserWarning), zipfile.ZipFile(b, "a") as z:
        z.writestr("x/app/main.py", "import os")
    with pytest.raises(updater.UpdateError):
        updater.apply(b.getvalue(), "t", "t", c)


def test_fara_cod_doar_daca_e_oprit_din_setari(upd, login):
    assert updater.public_cfg()["need_code"] is True
    r = login.post("/api/update/source", json={"repo": "a/b", "need_code": False})
    assert r.status_code == 428 and updater.cfg()["need_code"]                    # și oprirea cere parola
    CONFIG["update"]["need_code"] = False
    updater.apply(_zip(BASE), "t", "t")
    with pytest.raises(updater.UpdateError):
        updater._state["busy"] = False
        updater.apply(_zip(BASE), "t", "t", "AAAA-AAAA-AAAA-AAAA-AAAA")             # un cod greșit nu trece nici atunci


def test_ruta_nu_descarca_fara_cod(login, monkeypatch):
    monkeypatch.setitem(CONFIG, "update", {"repo": "a/b"})
    monkeypatch.setattr(updater, "download_github", lambda: pytest.fail("a descărcat"))
    login.confirm()
    r = login.post("/api/update/github", json={"code": "-"})
    assert r.status_code == 400 and "codul versiunii" in r.json()["detail"]


def test_hub_si_dosare_refuza_un_cod_gresit(monkeypatch, tmp_path):
    A = dosare.APP
    files = {"r/app/main.py": f'"""{A.name}"""', "r/VERSION": "1.0.0", "r/instalare.ps1": "", "r/requirements.lock": "", "r/configurare.py": ""}
    data = _zip(files)
    monkeypatch.setattr(A, "_gh", lambda p, *a, **k: b'{"sha": "%s"}' % (b"a" * 40) if p.startswith("commits") else data)
    monkeypatch.setattr(A, "extract", lambda *a: pytest.fail("a copiat fișiere"))
    monkeypatch.setattr(A, "install_dir", tmp_path / "x")
    monkeypatch.setitem(A._inst, "error", None)
    A._run_install("", "", "", False, "", "AAAA-AAAA-AAAA-AAAA-AAAA")
    assert A._inst["error"] == vercode.not_same("1.0.0")
    A._inst.update(error=None, running=False, step="", log=[])
    assert hub.vercode is vercode


def test_unealta_da_acelasi_cod():
    if not (BASE_DIR / ".git").exists():
        pytest.skip("fără git")
    out = subprocess.run([sys.executable, str(BASE_DIR / "tools" / "amprenta.py")], capture_output=True, text=True, cwd=BASE_DIR)
    data = subprocess.run(["git", "archive", "--format=zip", "--prefix=repo-abc/", "HEAD"], capture_output=True, cwd=BASE_DIR).stdout
    assert out.stdout.split()[1] == cod(data, "repo-abc/"), out.stderr
