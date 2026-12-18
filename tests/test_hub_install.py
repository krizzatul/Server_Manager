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


def test_deja_instalat(monkeypatch):
    monkeypatch.setattr(hub, "find_dir", lambda: "C:\\eSurveyAIHub")
    with pytest.raises(hub.HubError, match="deja"):
        hub.install("igm", "o-parola-foarte-lunga")
