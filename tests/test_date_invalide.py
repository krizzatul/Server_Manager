"""S06: date JSON greșite primesc 400, nu 500."""
from fastapi.testclient import TestClient

from app import main, ratelimit

anon = TestClient(main.app, base_url="http://127.0.0.1", raise_server_exceptions=False)


def test_login_cu_json_stricat():
    for body in ['{"username": "a"', "null", "[1,2]", '"text"', "nu e json"]:
        r = anon.post("/api/login", content=body, headers={"Content-Type": "application/json"})
        assert r.status_code == 400, (body, r.status_code)
        ratelimit._api.clear()


def test_cerere_autentificata_incompleta(login):
    r = login.post("/api/files/text", json={"path": "x"})        # lipsește textul
    assert r.status_code == 400
    r = login.post("/api/files/text", content="[]", headers={"Content-Type": "application/json"})
    assert r.status_code == 400
    r = login.post("/api/files/mkdir", json={"folder": None, "name": 5})
    assert r.status_code == 400
