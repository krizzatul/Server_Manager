"""eSurvey Dosare în panou: instalarea din GitHub, accesul din internet prin Caddy, protecția în Fișiere și copia setărilor."""
import io
import json
import zipfile

import pytest

from app import companion, dosare, files, hub, hubpublic, publicaccess, safecopy, secretbox, website
from app.config import CONFIG

import test_copie_setari
from test_copie_setari import PW

lume = test_copie_setari.lume          # aceeași „lume” (panou + Hub), plus eSurvey Dosare

APP = dosare.APP
DOM = "ocpi.esurvey.ro"
COD = "ABCD-EFGH-IJKL-MNOP-QRST"


def _zip(files_: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, c in files_.items():
            z.writestr(n, c)
    return b.getvalue()


GOOD = {"r-x/app/main.py": '"""eSurvey Dosare — tracker-ul firmei"""', "r-x/VERSION": "1.0.0", "r-x/instalare.ps1": "x",
        "r-x/requirements.lock": "x", "r-x/configurare.py": "x", "r-x/static/index.html": "<html>"}


# ------------------------------------------------------------ instalare
def test_arhiva(tmp_path):
    z, prefix = APP.check_zip(_zip(GOOD))
    APP.extract(z, prefix, tmp_path)
    assert (tmp_path / "static" / "index.html").exists()
    with pytest.raises(companion.AppError, match="nu conține"):
        APP.check_zip(_zip({**GOOD, "r-x/app/main.py": '"""eSurvey AI Hub"""'}))     # Hub-ul nu trece drept Dosare
    for extra in ({"r-x/data/dosare.db": "x"}, {"r-x/../x": "x"}, {"r-x/.venv/a": "x"}):
        with pytest.raises(companion.AppError):
            APP.check_zip(_zip({**GOOD, **extra}))


def test_validari_instalare(monkeypatch, tmp_path):
    monkeypatch.setattr(APP, "find_dir", lambda: None)
    monkeypatch.setattr(APP, "python_ok", lambda: (True, "C:\\Python312\\python.exe"))
    monkeypatch.setattr(APP, "install_dir", tmp_path / "d")
    with pytest.raises(companion.AppError, match="12"):
        APP.install("igm", "scurta", code=COD)
    with pytest.raises(companion.AppError, match="numele"):
        APP.install("igm", "parola-igm-lunga", code=COD)
    monkeypatch.setattr(APP, "find_dir", lambda: "C:\\eSurveyDosare")
    monkeypatch.setattr(APP, "overview", lambda: {"found": True, "running": True})
    with pytest.raises(companion.AppError, match="deja"):
        APP.install("igm", "o-parola-foarte-lunga", code=COD)


@pytest.mark.parametrize("update", [True, False])
def test_fara_codul_versiunii_nu_se_descarca_nimic(monkeypatch, update):
    monkeypatch.setattr(companion, "save_config", lambda c: None)
    monkeypatch.setitem(CONFIG, "dosare", {"dir": "x"})
    monkeypatch.setattr(APP, "_gh", lambda *a, **k: pytest.fail("a descărcat"))
    monkeypatch.setattr(companion.threading, "Thread", lambda **k: pytest.fail("a pornit"))
    for c in ("", " - "):
        with pytest.raises(companion.AppError, match="Scrie codul versiunii"):
            APP.install("igm", "o-parola-foarte-lunga", update=update, code=c)
    APP.set_need_code(False)
    assert CONFIG["dosare"] == {"dir": "x", "need_code": False} and APP.install_state()["need_code"] is False
    monkeypatch.setattr(APP, "find_dir", lambda: "C:\\alt dosar")
    monkeypatch.setattr(APP, "overview", lambda: {"running": True})
    with pytest.raises(companion.AppError) as e:                 # trece de cod și se oprește la verificarea următoare
        APP.install("igm", "o-parola-foarte-lunga", update=update)
    assert "codul" not in str(e.value)


def test_oprirea_codului_cere_parola(login):
    assert login.post("/api/dosare/need-code", json={"on": False}).status_code == 428 and APP.need_code()


def test_rute_cer_autentificare_si_cod(login):
    login.confirm()
    from fastapi.testclient import TestClient
    from app import main
    anon = TestClient(main.app, base_url="http://127.0.0.1", raise_server_exceptions=False)
    for path in ("/api/dosare/overview", "/api/dosare/public", "/api/dosare/install", "/api/dosare/update"):
        assert anon.get(path).status_code == 401
    assert login.get("/api/dosare/overview").json()["found"] in (True, False)
    r = login.post("/api/dosare/install", json={"admin": "igm", "password": "x", "version_code": COD})
    assert r.status_code == 400 and not APP._inst["running"]          # pe Linux: „doar pe Windows”


# ------------------------------------------------------------ acces din internet
@pytest.fixture
def srv(monkeypatch, tmp_path):
    d = tmp_path / "dosare"
    (d / "data").mkdir(parents=True)
    (d / "VERSION").write_text("1.0.0")
    (d / "data" / "config.json").write_text(json.dumps({"port": 8700, "name": "dosare.esurvey.ro"}))
    monkeypatch.setitem(CONFIG, "public", {"active": True, "domain": "panou.esurvey.ro", "port": 8443, "extra": ["alt.esurvey.ro"], "allowed": "Any",
                                           "hub": {"domain": "ai.esurvey.ro", "port": 8600}})
    st = type("S", (), {"real": True, "reloads": 0, "run": "1.0.0", "dns": ["82.1.1.1"], "file": d / "data" / "public.json"})()
    monkeypatch.setattr(APP, "find_dir", lambda: str(d))
    monkeypatch.setattr(APP, "health", lambda *a: {"version": st.run} if st.run else None)
    monkeypatch.setattr(APP, "_dns", lambda x: st.dns)
    monkeypatch.setattr(hub, "find_dir", lambda: None)
    for m in (companion, hubpublic, publicaccess):
        monkeypatch.setattr(m, "save_config", lambda c: None)
    monkeypatch.setattr(website, "public_ip", lambda: "82.1.1.1")
    monkeypatch.setattr(website, "reload", lambda: setattr(st, "reloads", st.reloads + 1))
    monkeypatch.setattr(publicaccess, "cert_for", lambda *a: {"real": st.real, "ok": True, "issuer": "x", "expires": "2027-01-01"})
    monkeypatch.setattr(publicaccess, "CERT_WAIT", 0)
    monkeypatch.setattr(publicaccess, "_state", lambda: {})
    monkeypatch.setattr(publicaccess, "_caddy_log_tail", lambda: "")
    monkeypatch.setattr(publicaccess, "_audit", lambda *a: None)
    monkeypatch.setattr(publicaccess, "_port_owner", lambda p: "caddy.exe")
    monkeypatch.setattr(companion.time, "sleep", lambda s: None)
    monkeypatch.setattr(companion.threading, "Thread", lambda target, args=(), **k: type("T", (), {"start": lambda self: target(*args)})())
    APP._pub.update(running=False, step="", error=None)
    return st


def test_internet_pornire_si_oprire(srv):
    APP.enable_public("https://OCPI.esurvey.ro/", "igm")
    assert json.loads(srv.file.read_text()) == {"domain": DOM, "port": 443}
    c = website.caddyfile()
    assert "\nocpi.esurvey.ro {\n\treverse_proxy https://127.0.0.1:8700 {" in c and "panou.esurvey.ro:8443" in c
    assert "\nocpi.esurvey.ro:8443 {" in c and "redir @pagina https://{host}{uri} 302" in c       # adresa veche duce la cea nouă
    assert APP.public_status()["url"] == "https://ocpi.esurvey.ro/" and c.count("{") == c.count("}")
    with pytest.raises(website.SiteError, match="eSurvey Dosare"):
        website.save_settings({"domain": DOM, "email": "a@esurvey.ro"})
    with pytest.raises(publicaccess.PublicError, match="eSurvey Dosare"):
        publicaccess.set_extra(DOM, "igm")                          # panoul nu poate prelua numele aplicației
    with pytest.raises(hub.HubError):
        hubpublic.enable(DOM, "igm")                                # nici Hub-ul
    APP.disable_public("igm")
    assert not srv.file.exists() and DOM not in website.caddyfile()


def test_internet_panoul_pe_443(srv):
    APP.enable_public(DOM, "igm")
    CONFIG["public"]["port"] = 443
    assert website.caddyfile().count(DOM) == 1                      # un singur bloc, fără redirecționare spre el însuși


def test_internet_portul_443_ocupat(srv, monkeypatch):
    monkeypatch.setattr(publicaccess, "_port_owner", lambda p: "nginx.exe")
    with pytest.raises(companion.AppError, match="443"):
        APP.enable_public(DOM, "igm")


def test_internet_fara_certificat_ramane_oprit(srv):
    srv.real = False
    APP.enable_public(DOM, "igm")
    assert not srv.file.exists() and "dosare" not in CONFIG["public"] and "rămas oprit" in APP._pub["error"]


@pytest.mark.parametrize("dom", ["panou.esurvey.ro", "alt.esurvey.ro", "ai.esurvey.ro", "dosare.esurvey.ro", "www.esurvey.ro", "x", "a b.ro"])
def test_internet_nume_refuzate(srv, dom):
    with pytest.raises(companion.AppError):
        APP.enable_public(dom, "igm")
    assert "dosare" not in CONFIG["public"] and not srv.reloads


def test_internet_dns_si_versiune(srv):
    srv.dns = ["1.2.3.4"]
    with pytest.raises(companion.AppError, match="ClouDNS"):
        APP.enable_public(DOM, "igm")
    srv.dns, srv.run = ["82.1.1.1"], None
    with pytest.raises(companion.AppError, match="nu răspunde"):
        APP.enable_public(DOM, "igm")


def test_portul_aplicatiei_ramane_rezervat(monkeypatch):
    monkeypatch.setattr(APP, "find_dir", lambda: None)
    assert 8700 in companion.ports()


# ------------------------------------------------------------ Fișiere și copia setărilor
def test_fisiere_protejate(monkeypatch, tmp_path):
    d = tmp_path / "eSurveyDosare"
    (d / "data").mkdir(parents=True)
    monkeypatch.setattr(companion, "all_known_dirs", lambda: [str(d)])
    with pytest.raises(files.FileError, match="date"):
        files.guard_read(d / "data" / "dosare.db")
    with pytest.raises(files.FileError, match="protejat"):
        files.guard_write(d / "app" / "main.py")
    assert files.is_protected(d / "app") == "folosit de eSurvey Dosare"


@pytest.fixture
def cu_dosare(lume, monkeypatch, tmp_path):
    import sqlite3
    d = tmp_path / "eSurveyDosare"
    dd = d / "data"
    (dd / "copii").mkdir(parents=True)
    (d / "VERSION").write_text("1.0.0", encoding="utf-8")
    (dd / "config.json").write_text(json.dumps({"port": 8700, "name": "dosare.x"}), encoding="utf-8")
    (dd / "users.json").write_text(json.dumps({"igm": {"totp": secretbox.protect("TOTPDOSARE", safecopy.DOSARE_ENTROPY)}}), encoding="utf-8")
    c = sqlite3.connect(dd / "dosare.db")
    c.execute("CREATE TABLE revizii (id INTEGER PRIMARY KEY, data TEXT)")
    c.execute("INSERT INTO revizii (data) VALUES ('Popescu Ion')")
    c.commit()
    c.close()
    (dd / "copii" / "dosare_2026-12-22.json.gz").write_bytes(b"x")
    (dd / "public.json").write_text('{"domain": "ocpi.esurvey.ro"}', encoding="utf-8")
    tasks = []
    monkeypatch.setattr(APP, "find_dir", lambda: str(d))
    monkeypatch.setattr(APP, "overview", lambda: {"found": True, "running": False})
    monkeypatch.setattr(APP, "run_task", lambda verb: tasks.append(verb))
    monkeypatch.setattr(safecopy, "IS_WINDOWS", True)
    lume.update(dosare=dd, dtasks=tasks)
    return lume


def test_copia_pastreaza_doar_setarile_despre_aplicatie(cu_dosare):
    """Datele nu mai intră; dosarul, tokenul GitHub și accesul din internet sunt setări ale panoului și rămân."""
    CONFIG["dosare"] = {"dir": "C:\\eSurveyDosare", "token": "TOKENDOSARE", "public": {"domain": DOM}}
    from app.config import save_config
    save_config(CONFIG)
    r = safecopy.run()
    assert r["status"] == "ok", r
    items = safecopy._unpack((cu_dosare["dest"] / r["file"]).read_bytes(), PW)[1]
    assert not any(n.startswith("dosare/") for n in items)
    assert json.loads(items["panou/config.json"])["dosare"] == CONFIG["dosare"]


def test_avertisment_versiune_veche(cu_dosare):
    def warn():
        return safecopy.status()["apps"][1]["warn"]
    assert "nu sunt salvate" in warn()
    (cu_dosare["dosare"].parent / "VERSION").write_text("1.3.0", encoding="utf-8")
    assert "1.3.1" in warn() and "nu sunt salvate" not in warn()


def test_restaurare_dosare(cu_dosare):
    import sqlite3
    f = test_copie_setari._veche(cu_dosare)
    dd = cu_dosare["dosare"]
    (dd / "config.json").write_text('{"port": 8700, "backup": {"passphrase": "dpapi:acum"}}', encoding="utf-8")
    c = sqlite3.connect(dd / "dosare.db")
    c.execute("DELETE FROM revizii")
    c.commit()
    c.close()
    assert safecopy.inspect(f.name, PW)["has_dosare"]
    assert safecopy.restore(f.name, PW, False, False, True) == {"panel": False, "hub": False, "dosare": True, "ark": False}
    c = sqlite3.connect(dd / "dosare.db")
    assert c.execute("SELECT data FROM revizii").fetchone()[0] == "Popescu Ion"
    c.close()
    assert cu_dosare["dtasks"] == ["Stop", "Start"]
    assert (dd / "inainte_de_restaurare" / "dosare.db").exists()
    u = json.loads((dd / "users.json").read_text(encoding="utf-8"))
    assert secretbox.reveal(u["igm"]["totp"], safecopy.DOSARE_ENTROPY) == "TOTPDOSARE"
    conf = json.loads((dd / "config.json").read_text(encoding="utf-8"))
    assert conf["name"] == "dosare.x" and conf["backup"] == {"passphrase": "dpapi:acum"}     # parola copiilor ei nu se pierde
