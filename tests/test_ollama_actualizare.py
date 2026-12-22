"""Verificarea versiunii Ollama pe GitHub."""
import io
import urllib.error

import pytest

from app import ai

ZIP = {"name": ai.ASSET, "size": 5}


@pytest.fixture(autouse=True)
def curat(monkeypatch):
    monkeypatch.setattr(ai, "_upd", {"checked": None, "available": "", "published": "", "size": 0, "error": ""})


def _rel(monkeypatch, rel):
    monkeypatch.setattr(ai, "_gh_json", lambda url: rel)


def test_comparare(monkeypatch):
    assert ai.update_info("0.40.24")["checked"] is None and ai.update_info("0.40.24")["update"] is None
    _rel(monkeypatch, {"tag_name": "v0.41.0", "published_at": "2026-12-20T10:00:00Z", "assets": [ZIP]})
    r = ai.check_update()
    assert (r["available"], r["published"], r["error"]) == ("0.41.0", "2026-12-20", "")
    assert ai.update_info("0.40.24")["update"] is True
    assert ai.update_info("0.41.0")["update"] is False
    assert ai.update_info("0.100.0")["update"] is False      # numeric, nu alfabetic
    assert ai.update_info("")["update"] is None               # Ollama oprit


def test_erori_clare(monkeypatch):
    def cade(e):
        def f(url):
            raise e
        monkeypatch.setattr(ai, "_gh_json", f)
        return ai.check_update()["error"]
    assert "limitat" in cade(urllib.error.HTTPError("u", 403, "x", {}, io.BytesIO()))
    assert "Nu pot întreba GitHub" in cade(urllib.error.URLError("fără rețea"))
    _rel(monkeypatch, {"tag_name": "<b>x", "assets": [ZIP]})
    assert "nu a returnat" in ai.check_update()["error"]
    _rel(monkeypatch, {"tag_name": "v0.41.0", "assets": []})
    assert "nu e publicată încă" in ai.check_update()["error"]


def test_ruta(login, monkeypatch):
    _rel(monkeypatch, {"tag_name": "v9.9.9", "assets": [ZIP]})
    assert login.post("/api/ai", json={"action": "check"}).json()["available"] == "9.9.9"
