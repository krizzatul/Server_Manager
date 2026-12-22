"""Butonul „Răsfoiește…”: ce dosare se văd, în ce locuri, și ce rămâne ascuns."""
import os
from pathlib import Path

import pytest

from app import files, folders, hub
from app.config import BASE_DIR, CONFIG


@pytest.fixture
def t(tmp_path, monkeypatch):
    tmp_path = Path(os.path.realpath(tmp_path))
    h = tmp_path / "hub"
    (h / "data" / "documente").mkdir(parents=True)
    (h / "app").mkdir()
    monkeypatch.setattr(hub, "known_dirs", lambda: [str(h)])
    for d in ("Lucrari/2026", "gol", "ollama/blobs", "ollama/manifests"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "Lucrari" / "a.txt").write_text("x", encoding="utf-8")
    (tmp_path / "f.txt").write_text("x", encoding="utf-8")
    monkeypatch.setitem(CONFIG, "file_roots", [str(tmp_path)])
    return tmp_path


def names(r):
    return [d["name"] for d in r["dirs"]]


def test_sursa_si_destinatie(login, t):
    def get(p, **k):
        return login.get("/api/folders", params={"path": str(p), "scope": "roots", **k})
    r = get(t).json()
    assert names(r) == ["gol", "hub", "Lucrari", "ollama"] and r["parent"] == "" and r["empty"] is False
    assert {d["name"]: (d["empty"], d["models"]) for d in r["dirs"]}["gol"] == (True, False) and r["dirs"][3]["models"] is True
    assert names(get(t, write=1).json()) == ["gol", "Lucrari", "ollama"]                 # în Hub nu se scrie
    assert names(get(t / "hub").json()) == ["app"]                                        # datele lui nu apar niciodată
    assert get(t / "hub", write=1).status_code == 400
    assert get(t / "hub" / "data" / "documente").status_code == 400
    assert get(t / "gol" / "nu" / "exista").json()["path"] == str(t / "gol")


def test_doar_locurile_permise(login, t):
    r = login.get("/api/folders", params={"scope": "roots"}).json()
    assert names(r)[0] == str(t)
    for bad in (str(t.parent), "relativ", str(t / ".." / "x"), str(BASE_DIR / "data")):
        assert login.get("/api/folders", params={"path": bad, "scope": "roots"}).status_code == 400, bad


def test_legaturile_nu_ies_din_locul_permis(t):
    try:
        (t / "link").symlink_to(t.parent, target_is_directory=True)
    except OSError:
        pytest.skip("fără drept de a crea legături")
    assert "link" not in names(folders.browse(str(t), "roots"))
    with pytest.raises(folders.FolderError):
        folders.browse(str(t / "link"), "roots")


def test_dosare_de_sistem(monkeypatch, t):
    monkeypatch.setattr(files, "SYSTEM_ROOT_NAMES", {t.parts[1].lower()})
    root = str(Path(t.anchor))
    monkeypatch.setattr(folders, "fixed_drives", lambda: [{"path": root, "free": 1, "total": 2}])
    assert t.parts[1] in names(folders.browse(root)) and t.parts[1] not in names(folders.browse(root, write=True))


def test_fara_sesiune(t):
    from fastapi.testclient import TestClient
    from app import main
    assert TestClient(main.app, base_url="http://127.0.0.1").get("/api/folders").status_code == 401
