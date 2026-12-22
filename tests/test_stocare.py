"""Mutarea modelelor și a documentelor: originalele nu se pierd niciodată, indiferent unde apare eroarea."""
import json
import os
import sqlite3
import sys
import time

import pytest

from app import ai, files, hub, safecopy, storage
from app.config import CONFIG


@pytest.fixture(autouse=True)
def _doar_linux(request):
    """Pe Windows dosarele de probă stau în C:\\Users, pe care check_target le refuză corect; acolo rulează test_windows_*."""
    if sys.platform == "win32" and not request.node.name.startswith("test_windows"):
        pytest.skip("căi de probă de Linux")


@pytest.fixture
def lume(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "RESERVE", 0)
    monkeypatch.setattr(storage.time, "sleep", lambda s: None)
    monkeypatch.setattr(storage, "_state", {"running": False, "what": "", "step": "", "done": 0, "total": 0, "error": "", "msg": ""})
    m = tmp_path / "c" / "models"
    (m / "blobs").mkdir(parents=True)
    (m / "manifests" / "lib").mkdir(parents=True)
    (m / "blobs" / "sha256-1").write_bytes(b"x" * 5000)
    (m / "manifests" / "lib" / "a").write_text("m", encoding="utf-8")
    monkeypatch.setitem(CONFIG, "ai", {"models_dir": str(m), "install_dir": str(tmp_path / "ollama")})
    monkeypatch.setattr(ai, "_save", lambda c: CONFIG.__setitem__("ai", c))
    srv = {"up": True, "log": []}
    monkeypatch.setattr(ai, "running", lambda: srv["up"])
    monkeypatch.setattr(ai, "stop_service", lambda: (srv.update(up=False), srv["log"].append("stop")))
    monkeypatch.setattr(ai, "start_service", lambda: (srv.update(up=True), srv["log"].append(CONFIG["ai"]["models_dir"])))
    monkeypatch.setattr(storage, "_names", lambda: {p.name for p in (storage.Path(CONFIG["ai"]["models_dir"]) / "manifests" / "lib").glob("*")})

    h = tmp_path / "hub"
    (h / "app").mkdir(parents=True)
    (h / "app" / "main.py").write_text("eSurvey AI Hub", encoding="utf-8")
    (h / "VERSION").write_text("0.3.1", encoding="utf-8")
    d = h / "data"
    (d / "documente" / "c1").mkdir(parents=True)
    (d / "documente" / "_primire").mkdir()
    (d / "documente" / "_primire" / "rest").write_text("x", encoding="utf-8")
    (d / "documente" / "c1" / "a.pdf").write_bytes(b"pdf" * 1000)
    (d / "config.json").write_text('{"port": 8600, "update": {"token": "dpapi:x"}}', encoding="utf-8-sig")
    (d / "users.json").write_text("{}", encoding="utf-8")
    con = sqlite3.connect(d / "documente.db")
    con.execute("CREATE TABLE t (x)")
    con.execute("INSERT INTO t VALUES (7)")
    con.commit()
    con.close()
    monkeypatch.setattr(hub, "find_dir", lambda: str(h))
    monkeypatch.setattr(hub, "known_dirs", lambda: [str(h)])
    st = {"up": True, "fail": False, "dirs": []}

    def task(verb):
        st["up"] = verb == "Start"
        if verb == "Start":                       # ce face Hub-ul la pornire
            root = hub.docs_root(str(h))
            st["dirs"].append(str(root))
            bad = st["fail"] and root != d
            (d / "stare_documente.json").write_text(json.dumps({"dir": str(root), "ok": not bad, "error": "fără drepturi", "time": time.time()}), encoding="utf-8")
    monkeypatch.setattr(safecopy, "_hub_task", task)
    monkeypatch.setattr(hub, "overview", lambda: {"found": True, "running": st["up"]})
    return {"tmp": tmp_path, "models": m, "srv": srv, "hub": h, "data": d, "st": st}


def wait():
    end = time.time() + 20
    while storage.busy() and time.time() < end:
        os.sched_yield()
    assert not storage.busy() and not safecopy._state["running"] and not hub._watch["paused"]
    return storage._state


def test_modele_mutate(lume):
    new = lume["tmp"] / "d" / "AI" / "modele"
    storage.move_models(str(new))
    s = wait()
    assert s["error"] == "" and s["done"] == s["total"] == 5001
    assert CONFIG["ai"]["models_dir"] == str(new) and (new / "blobs" / "sha256-1").stat().st_size == 5000
    assert not lume["models"].exists() and not (new / storage.MARKER).exists() and lume["srv"]["up"]


@pytest.mark.parametrize("unde", ["copiere", "pornire", "lipsa"])
def test_modele_eroare_revine(lume, monkeypatch, unde):
    new = lume["tmp"] / "d"
    if unde == "copiere":
        monkeypatch.setattr(storage, "_copy_tree", lambda *a: (_ for _ in ()).throw(OSError("disc plin")))
    if unde == "pornire":
        real = ai.start_service
        monkeypatch.setattr(ai, "start_service", lambda: real() if CONFIG["ai"]["models_dir"] == str(lume["models"]) else (_ for _ in ()).throw(RuntimeError("nu pornește")))
    if unde == "lipsa":
        real_n = storage._names
        monkeypatch.setattr(storage, "_names", lambda: real_n() if CONFIG["ai"]["models_dir"] == str(lume["models"]) else set())
    storage.move_models(str(new))
    assert wait()["error"]
    assert CONFIG["ai"]["models_dir"] == str(lume["models"]) and (lume["models"] / "blobs" / "sha256-1").exists() and lume["srv"]["up"]
    assert not new.exists()


def test_modele_pe_acelasi_disc(lume, monkeypatch):
    """Redenumire, nu copiere; la eroare originalele se întorc, iar dosarul nou nu e niciodată marcat „de șters”."""
    new = lume["tmp"] / "d"
    monkeypatch.setattr(ai, "running", lambda: False)
    storage._do_models(lume["models"], new, False, 0, True)
    assert (new / "blobs" / "sha256-1").exists() and not (new / storage.MARKER).exists() and not lume["models"].exists()
    monkeypatch.setattr(ai, "_save", lambda c: (_ for _ in ()).throw(OSError("x")) if c["models_dir"] != str(new) else CONFIG.__setitem__("ai", c))
    with pytest.raises(OSError):
        storage._do_models(new, lume["tmp"] / "e", False, 0, True)
    assert (new / "blobs" / "sha256-1").exists() and not (lume["tmp"] / "e").exists()


def test_modele_existente(lume):
    new = lume["tmp"] / "d"
    (new / "blobs").mkdir(parents=True)
    (new / "manifests" / "lib").mkdir(parents=True)
    with pytest.raises(storage.StorageError, match="deja modele"):
        storage.move_models(str(new))
    storage.move_models(str(new), adopt=True)
    assert "au rămas" in wait()["msg"] and CONFIG["ai"]["models_dir"] == str(new) and (lume["models"] / "blobs" / "sha256-1").exists()


def test_documente_mutate_si_inapoi(lume):
    new, d = lume["tmp"] / "d" / "Documente", lume["data"]
    storage.move_docs(str(new))
    assert wait()["error"] == ""
    c = json.loads((d / "config.json").read_text(encoding="utf-8"))
    assert c == {"port": 8600, "update": {"token": "dpapi:x"}, "docs_dir": str(new)}
    assert (new / "documente" / "c1" / "a.pdf").stat().st_size == 3000 and not (new / "documente" / "_primire").exists()
    con = sqlite3.connect(new / "documente.db")
    assert con.execute("SELECT x FROM t").fetchone() == (7,)
    con.close()
    assert not (d / "documente").exists() and not (d / "documente.db").exists() and (d / "users.json").exists()
    # panoul le protejează și în dosarul nou
    CONFIG_roots = CONFIG["file_roots"]
    CONFIG["file_roots"] = [str(lume["tmp"])]
    try:
        for p in (new / "documente.db", new):
            with pytest.raises(files.FileError):
                files.safe_path(str(p))
        assert files.is_protected(new.parent)
    finally:
        CONFIG["file_roots"] = CONFIG_roots
    storage.move_docs("")
    assert wait()["error"] == "" and (d / "documente" / "c1" / "a.pdf").exists() and not new.exists() and (d / "users.json").exists()


@pytest.mark.parametrize("unde", ["copiere", "hub"])
def test_documente_eroare_revine(lume, monkeypatch, unde):
    new, d = lume["tmp"] / "d", lume["data"]
    if unde == "hub":
        lume["st"]["fail"] = True
    else:
        monkeypatch.setattr(storage, "_copy_db", lambda *a: (_ for _ in ()).throw(sqlite3.DatabaseError("stricat")))
    storage.move_docs(str(new))
    assert ("fără drepturi" if unde == "hub" else "stricat") in wait()["error"]
    assert hub.docs_root(str(lume["hub"])) == d and (d / "documente" / "c1" / "a.pdf").exists() and (d / "documente.db").exists()
    assert not new.exists() and lume["st"]["up"] and lume["st"]["dirs"][-1] == str(d)


def test_copiere_intrerupta_se_reia(lume):
    new = lume["tmp"] / "d"
    new.mkdir()
    (new / "rest").write_text("x", encoding="utf-8")
    with pytest.raises(storage.StorageError, match="nu este gol"):
        storage.move_docs(str(new))
    (new / storage.MARKER).write_text("", encoding="utf-8")
    storage.move_docs(str(new))
    assert wait()["error"] == "" and not (new / "rest").exists()


def test_dosare_refuzate(lume):
    t = lume["tmp"]
    (t / "link").symlink_to(t / "c")
    for bad in ("", "relativ/x", "/", str(t / "a" / ".." / "b"), str(lume["hub"] / "x"), str(lume["models"]), str(lume["models"] / "x"), str(t / "c"),
                str(t / "link" / "x"), str(storage.BASE_DIR / "x"), str(t)):
        with pytest.raises(storage.StorageError):
            storage.move_models(bad)
    (lume["hub"] / "VERSION").write_text("0.3.0", encoding="utf-8")
    with pytest.raises(storage.StorageError, match="Actualizează"):
        storage.move_docs(str(t / "d"))
    assert not storage.busy()


def test_fara_loc_pe_disc(lume, monkeypatch):
    monkeypatch.setattr(storage, "RESERVE", 10 ** 18)
    for f in (storage.move_models, storage.move_docs):
        with pytest.raises(storage.StorageError, match="liberi"):
            f(str(lume["tmp"] / "d"))
    assert not safecopy._state["running"]


def test_cai_windows(lume, monkeypatch):
    monkeypatch.setattr(storage, "IS_WINDOWS", True)
    for bad in ("D:\\", "\\\\NAS\\x", "D:\\a&calc", "D:\\a%b", "D:\\Fișiere", "D:\\a\"b", "D:x", "D:\\a\\\\b"):
        with pytest.raises(storage.StorageError, match="calea completă"):
            storage.check_target(bad, lume["models"])


def test_copia_setarilor_cu_documente_mutate(lume, monkeypatch, tmp_path):
    storage.move_docs(str(tmp_path / "d"))
    assert wait()["error"] == ""
    monkeypatch.setattr(safecopy, "_load", lambda p: {"u": {}} if p.name == "users.json" else {})
    items = safecopy.collect(True)[1]
    assert {"hub/documente.db", "hub/documente/c1/a.pdf"} <= set(items)


def test_windows_mutare_directa(lume):
    """Rulează și pe Windows: drepturile reale (icacls), înlocuirea fișierelor, mutarea pe același disc."""
    d, new = lume["data"], lume["tmp"] / "d"
    storage._do_docs(lume["hub"], d, new, 0)
    assert (new / "documente" / "c1" / "a.pdf").exists() and not (d / "documente").exists() and hub.docs_root(str(lume["hub"])) == new
    if sys.platform == "win32":
        import subprocess
        acl = subprocess.run(["icacls", str(new)], capture_output=True, text=True).stdout
        assert "LOCAL SERVICE" in acl and "BUILTIN\\Users" not in acl and "Everyone" not in acl
    storage._do_docs(lume["hub"], new, d, 0)
    assert (d / "documente" / "c1" / "a.pdf").exists() and not new.exists()
    storage._do_models(lume["models"], lume["tmp"] / "m", False, 0, True)
    assert (lume["tmp"] / "m" / "blobs" / "sha256-1").exists() and not lume["models"].exists()


def test_ruta(login, lume):
    r = login.get("/api/ai/storage").json()
    assert r["docs"]["default"] is True and r["docs"]["size"] > 3000 and r["models"]["size"] == 5001
    assert login.post("/api/ai/storage", json={"what": "x"}).status_code == 400
    assert login.post("/api/ai/storage", json={"what": "docs", "dir": "relativ"}).status_code == 400


def test_rasfoire(login, lume):
    t = lume["tmp"]
    (t / "gol").mkdir()
    (t / "link").symlink_to(t / "c")
    (t / "fisier.txt").write_text("x", encoding="utf-8")
    r = login.get("/api/ai/storage/folders", params={"path": str(t)}).json()
    assert {d["name"]: d["empty"] for d in r["dirs"]} == {"c": False, "gol": True}        # fără Hub, legături și fișiere
    assert r["parent"] == str(t.parent) and r["empty"] is False
    assert login.get("/api/ai/storage/folders", params={"path": str(t / "c")}).json()["dirs"][0]["models"] is True
    # o cale care nu există încă deschide cel mai apropiat dosar existent
    assert login.get("/api/ai/storage/folders", params={"path": str(t / "gol" / "x" / "y")}).json()["path"] == str(t / "gol")
    assert login.get("/api/ai/storage/folders").json()["path"] == ""
    for bad in ("relativ", str(t / ".." / "x"), str(lume["hub"]), str(lume["data"] / "documente"), str(storage.BASE_DIR / "data"), str(t / "link")):
        assert login.get("/api/ai/storage/folders", params={"path": bad}).status_code == 400, bad
