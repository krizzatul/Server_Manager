import io
import zipfile

import pytest

from app import hub


def _zip(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, c in files.items():
            z.writestr(n, c)
    return b.getvalue()


GOOD = {"r-abc/app/main.py": '"""eSurvey AI Hub — aplicația"""', "r-abc/VERSION": "0.2.2", "r-abc/instalare.ps1": "x",
        "r-abc/requirements.lock": "x", "r-abc/configurare.py": "x"}


def test_arhiva_buna(tmp_path):
    z, prefix = hub._check_zip(_zip(GOOD))
    assert prefix == "r-abc/"
    hub._extract(z, prefix, tmp_path)
    assert (tmp_path / "app" / "main.py").exists() and (tmp_path / "VERSION").read_text() == "0.2.2"


@pytest.mark.parametrize("extra", [{"r-abc/../evil.py": "x"}, {"r-abc/data/users.json": "{}"}, {"r-abc/.venv/x.py": "x"}])
def test_arhiva_refuzata(extra):
    with pytest.raises(hub.HubError):
        hub._check_zip(_zip({**GOOD, **extra}))


def test_alta_aplicatie_refuzata():
    with pytest.raises(hub.HubError, match="nu conține"):
        hub._check_zip(_zip({**GOOD, "r-abc/app/main.py": "altceva"}))


def test_validari(monkeypatch, tmp_path):
    monkeypatch.setattr(hub, "find_dir", lambda: None)
    monkeypatch.setattr(hub, "_python_ok", lambda: (True, "C:\\Python312\\python.exe"))
    monkeypatch.setattr(hub, "INSTALL_DIR", tmp_path / "hub")
    with pytest.raises(hub.HubError, match="12"):
        hub.install("igm", "scurta")
    with pytest.raises(hub.HubError, match="numele"):
        hub.install("igm", "parola-igm-lunga")
    with pytest.raises(hub.HubError, match="invalid"):
        hub.install("a b", "o-parola-foarte-lunga")
    (tmp_path / "hub").mkdir(); (tmp_path / "hub" / "x").write_text("1")
    with pytest.raises(hub.HubError, match="nu e gol"):
        hub.install("igm", "o-parola-foarte-lunga")


def test_deja_instalat_si_pornit(monkeypatch):
    monkeypatch.setattr(hub, "find_dir", lambda: "C:\\eSurveyAIHub")
    monkeypatch.setattr(hub, "overview", lambda: {"found": True, "running": True})
    with pytest.raises(hub.HubError, match="deja"):
        hub.install("igm", "o-parola-foarte-lunga")


def test_reparare_permisa(monkeypatch, tmp_path):
    d = tmp_path / "hub"
    (d / "app").mkdir(parents=True); (d / "app" / "main.py").write_text('"""eSurvey AI Hub"""'); (d / "VERSION").write_text("0.2.2")
    monkeypatch.setattr(hub, "INSTALL_DIR", d)
    monkeypatch.setattr(hub, "find_dir", lambda: str(d))
    monkeypatch.setattr(hub, "overview", lambda: {"found": True, "running": False})
    monkeypatch.setattr(hub, "_python_ok", lambda: (True, "C:\\Python312\\python.exe"))
    started = []
    monkeypatch.setattr(hub.threading, "Thread", lambda **k: type("T", (), {"start": lambda self: started.append(1)})())
    hub.install("igm", "o-parola-foarte-lunga")
    assert started and hub._inst["running"]
    hub._inst["running"] = False


def test_adresa_hub(monkeypatch):
    import socket
    from app import publicaccess
    hub._host_cache.update(t=0, key="", host="")
    monkeypatch.setattr(publicaccess, "lan_ips", lambda: ["10.0.0.5", "192.168.50.101"])
    monkeypatch.setattr(socket, "gethostbyname", lambda n: "192.168.50.101")
    assert hub._host("hub.esurvey.ro") == "hub.esurvey.ro"
    hub._host_cache.update(t=0)
    monkeypatch.setattr(socket, "gethostbyname", lambda n: "82.76.238.113")   # nume public -> IP-ul din birou
    assert hub._host("panou.esurvey.ro") == "192.168.50.101"
    hub._host_cache.update(t=0)
    def nx(n): raise OSError("nu există")
    monkeypatch.setattr(socket, "gethostbyname", nx)
    assert hub._host("hub.esurvey.ro") == "192.168.50.101"


def test_actualizare_fara_admin(monkeypatch, tmp_path):
    d = tmp_path / "hub"
    (d / "app").mkdir(parents=True); (d / "app" / "main.py").write_text('"""eSurvey AI Hub"""'); (d / "VERSION").write_text("0.2.2")
    monkeypatch.setattr(hub, "INSTALL_DIR", d)
    monkeypatch.setattr(hub, "find_dir", lambda: str(d))
    monkeypatch.setattr(hub, "_python_ok", lambda: (True, "C:\\\\Python312\\\\python.exe"))
    started = []
    monkeypatch.setattr(hub.threading, "Thread", lambda **k: type("T", (), {"start": lambda self: started.append(1)})())
    hub.install("", "", update=True)
    assert started and hub._inst["update"]
    hub._inst["running"] = False
    monkeypatch.setattr(hub, "find_dir", lambda: None)
    with pytest.raises(hub.HubError, match="Actualizarea"):
        hub.install("", "", update=True)


def test_verificare_versiune(monkeypatch, tmp_path):
    (tmp_path / "VERSION").write_text("0.2.6")
    monkeypatch.setattr(hub, "find_dir", lambda: str(tmp_path))
    log = "# Noutăți\n\n## 0.3.0\n- documente\n\n## 0.2.6\n- vechi\n"
    def gh(path, tok, accept="", timeout=60):
        if path.startswith("commits/"):
            return b'{"sha": "' + b"a" * 40 + b'"}'
        return b"0.3.0" if "VERSION" in path else log.encode()
    monkeypatch.setattr(hub, "_gh", gh)
    d = hub.check_update(force=True)
    assert d["update"] and d["available"] == "0.3.0" and d["current"] == "0.2.6"
    assert "documente" in d["changelog"] and "vechi" not in d["changelog"]
    assert hub._upd["sha"] == "a" * 40
