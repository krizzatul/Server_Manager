"""S01: Fișiere nu poate citi datele panoului și nu poate modifica dosarul panoului (doar site-ul)."""
import os
from pathlib import Path

import pytest

from app import files
from app.config import BASE_DIR, CONFIG, DATA_DIR


@pytest.fixture
def roots(monkeypatch, tmp_path):
    monkeypatch.setitem(CONFIG, "file_roots", [str(BASE_DIR.parent), str(tmp_path)])
    return tmp_path


def test_date_panou_nu_se_citesc(roots):
    (DATA_DIR / "config.json").touch(exist_ok=True)
    for p in (DATA_DIR, DATA_DIR / "config.json", DATA_DIR / "nu-exista.txt"):
        with pytest.raises(files.FileError):
            files.safe_path(str(p))
    with pytest.raises(files.FileError):
        files.read_text(str(DATA_DIR / "config.json"))
    with pytest.raises(files.FileError):
        files.list_dir(str(DATA_DIR))


def test_cod_panou_nu_se_modifica(roots):
    tinta = BASE_DIR / "app" / "files.py"
    before = tinta.read_bytes()
    with pytest.raises(files.FileError):
        files.write_text(str(tinta), "print('x')")
    assert tinta.read_bytes() == before
    for folder in (BASE_DIR, BASE_DIR / "app", BASE_DIR / "static"):
        with pytest.raises(files.FileError):
            files.upload_target(str(folder), "x.py")
        with pytest.raises(files.FileError):
            files.make_dir(str(folder), "nou")
    with pytest.raises(files.FileError):
        files.rename(str(BASE_DIR / "VERSION"), "V2")
    with pytest.raises(files.FileError):
        files.delete(str(BASE_DIR / "VERSION"))
    # nume care pe Windows ar ajunge la același fișier
    with pytest.raises(files.FileError):
        files.upload_target(str(roots), "a.txt.")
    with pytest.raises(files.FileError):
        files.upload_target(str(roots), "a.txt:ads")


def test_in_afara_panoului_se_lucreaza_normal(roots):
    t = files.upload_target(str(roots), "..\\..\\nota.txt")
    assert t.parent == Path(os.path.realpath(roots)) and t.name == "nota.txt"
    t.write_text("ok")
    files.write_text(str(t), "modificat")
    assert t.read_text() == "modificat"
    files.make_dir(str(roots), "dosar")
    files.rename(str(t), "nota2.txt")
    files.delete(str(roots / "nota2.txt"))


def test_site_din_dosarul_panoului_ramane_editabil(roots):
    from app import website
    site = website.root_dir()
    site.mkdir(parents=True, exist_ok=True)
    f = site / "test-audit.html"
    try:
        f.write_text("<p>a</p>")
        files.write_text(str(f), "<p>b</p>")
        assert f.read_text() == "<p>b</p>"
        with pytest.raises(files.FileError):
            files.delete(str(site))
    finally:
        f.unlink(missing_ok=True)


def test_dosarul_hub_protejat(roots, monkeypatch, tmp_path):
    from app import hub
    h = tmp_path / "eSurveyAIHub"
    (h / "app").mkdir(parents=True)
    (h / "data").mkdir()
    (h / "app" / "main.py").write_text("x")
    (h / "data" / "users.json").write_text("{}")
    monkeypatch.setattr(hub, "CANDIDATES", [str(h)])
    with pytest.raises(files.FileError):
        files.write_text(str(h / "app" / "main.py"), "cod nou")
    with pytest.raises(files.FileError):
        files.upload_target(str(h / "app"), "x.py")
    with pytest.raises(files.FileError):
        files.read_text(str(h / "data" / "users.json"))
    with pytest.raises(files.FileError):
        files.delete(str(h))
    assert (h / "app" / "main.py").read_text() == "x"
