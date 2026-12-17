"""S04: arhivele de actualizare sunt verificate (structură, căi, mărime după dezarhivare)."""
import io
import zipfile

import pytest

from app import updater


def _zip(files: dict, big=None) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for n, c in files.items():
            z.writestr(n, c)
        if big:
            z.writestr("app/mare.bin", b"\0" * big)
    return b.getvalue()


BASE = {"x/app/main.py": "", "x/VERSION": "9.9.9", "x/static/index.html": "", "x/requirements.txt": ""}


def test_arhiva_buna():
    _, prefix, v = updater._inspect(_zip(BASE))
    assert prefix == "x/" and v == "9.9.9"


def test_cale_nepermisa():
    with pytest.raises(updater.UpdateError):
        updater._inspect(_zip({**BASE, "x/../evil.py": "x"}))


def test_bomba_de_arhiva(monkeypatch):
    monkeypatch.setattr(updater, "MAX_UNZIPPED", 5 * 1024 * 1024)
    with pytest.raises(updater.UpdateError):
        updater._inspect(_zip({k.replace("x/", ""): v for k, v in BASE.items()}, big=8 * 1024 * 1024))


def test_comprimare_anormala():
    with pytest.raises(updater.UpdateError):
        updater._inspect(_zip({k.replace("x/", ""): v for k, v in BASE.items()}, big=3 * 1024 * 1024))


def test_descarcare_doar_commit_verificat(monkeypatch):
    calls = []
    monkeypatch.setitem(updater._state, "sha", "a" * 40)
    monkeypatch.setitem(updater._state, "available", "9.9.9")
    monkeypatch.setattr(updater, "_gh", lambda path, *a, **k: calls.append(path) or _zip(BASE))
    updater.download_github()
    assert calls == ["zipball/" + "a" * 40]
    monkeypatch.setitem(updater._state, "available", "9.9.8")
    with pytest.raises(updater.UpdateError):
        updater.download_github()


def test_lista_blocata_are_hashuri():
    from app.config import BASE_DIR
    lock = (BASE_DIR / "requirements.lock").read_text()
    pk = [l for l in lock.splitlines() if l and not l.startswith((" ", "#"))]
    assert pk and all("==" in l for l in pk)
    assert lock.count("--hash=sha256:") >= len(pk)


def test_lista_blocata_contine_dependentele():
    import re
    from app.config import BASE_DIR
    lock = (BASE_DIR / "requirements.lock").read_text().lower()
    for l in (BASE_DIR / "requirements.txt").read_text().splitlines():
        name = re.split(r"[<>=!~ ;\[]", l.strip())[0].lower()
        if name:
            assert re.search(rf"^{re.escape(name)}==", lock, re.M), f"{name} lipsește din requirements.lock (regenerează-l)"
