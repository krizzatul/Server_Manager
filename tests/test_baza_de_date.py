"""MariaDB: bazele de sistem și conturile interne nu se pot atinge, iar valorile merg ca parametri, nu în textul SQL."""
import pytest

from app import database
from app.database import DBError


@pytest.fixture
def sql(monkeypatch):
    out = []
    monkeypatch.setattr(database, "_exec", lambda s, args=None, db=None: out.append((s, args)))
    monkeypatch.setattr(database, "user_dbs", lambda: ["cadastru"])
    return out


@pytest.mark.parametrize("db", ["mysql", "MySQL", "SYS", "Information_Schema"])
def test_bazele_de_sistem_sunt_protejate(sql, db, monkeypatch, tmp_path):
    (tmp_path / "b.sql.gz").write_bytes(b"")
    monkeypatch.setattr(database, "backup_dest", lambda: tmp_path)
    for fn in (lambda: database.drop_db(db), lambda: database.create_db(db), lambda: database.grant("ana", db, "all"),
               lambda: database.restore("b.sql.gz", db, True)):
        with pytest.raises(DBError):
            fn()
    assert sql == []


@pytest.mark.parametrize("name", ["", "a b", "a`b", "a;DROP", "x" * 65, "../x", None])
def test_nume_de_baza_invalide(sql, name):
    with pytest.raises(DBError):
        database.q(name)


def test_conturile_interne_sunt_protejate(sql):
    for u in ("root", "servermanager"):
        for fn in (lambda: database.drop_user(u, "localhost"), lambda: database.set_password(u, "localhost", "o-parola-lunga"),
                   lambda: database.grant(u, "cadastru", "ro"), lambda: database.revoke(u, "cadastru"),
                   lambda: database.create_user(u, "o-parola-lunga", None, "ro")):
            with pytest.raises(DBError):
                fn()
    assert sql == []


def test_parola_nu_apare_in_textul_sql(sql):
    database.create_user("ana", "parola-secreta-1", "cadastru", "ro")
    assert ("ana", "parola-secreta-1") in [a for _, a in sql]
    assert not any("parola-secreta-1" in s for s, _ in sql)
    assert "SELECT, SHOW VIEW ON `cadastru`.*" in sql[-1][0]


@pytest.mark.parametrize("s", ["", "  ;", "SELECT 1; DROP TABLE x", "SELECT 'a'; DELETE FROM x"])
def test_o_singura_instructiune(monkeypatch, s):
    monkeypatch.setattr(database, "connect", lambda *a, **k: pytest.fail("nu trebuia să se conecteze"))
    with pytest.raises(DBError):
        database.query("cadastru", s)


def test_restaurarea_ramane_in_dosarul_de_backup(sql, monkeypatch, tmp_path):
    (tmp_path / "afara.sql.gz").write_bytes(b"")
    (tmp_path / "b").mkdir()
    monkeypatch.setattr(database, "backup_dest", lambda: tmp_path / "b")
    with pytest.raises(DBError, match="inexistent"):
        database.restore("../afara.sql.gz", "cadastru", False)
