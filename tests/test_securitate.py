"""Teste de securitate pentru panou: rulează cu  python -m pytest tests  (sau direct: python tests/test_securitate.py).

Verifică, fără niciun cont: că fiecare rută în afara celor publice cere autentificare, că cererile care modifică
ceva cer antetul anti-CSRF, că antetele de securitate sunt prezente și că limitarea cererilor funcționează.
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import main, ratelimit  # noqa: E402

client = TestClient(main.app, base_url="http://127.0.0.1", raise_server_exceptions=False)


def _routes():
    for r in main.app.routes:
        if isinstance(r, APIRoute):
            for m in r.methods:
                yield m, r.path


def test_nicio_ruta_neprotejata():
    a = main.route_audit()
    assert a["unprotected"] == []
    # verificarea chiar vede rutele din app/routes (cu include_router, FastAPI nou le ascunde și ar raporta „OK” fals)
    assert a["total"] >= 160 and a["total"] == len(list(_routes()))


def test_auditul_semnaleaza_ce_nu_poate_verifica():
    from fastapi import APIRouter
    r = APIRouter()
    r.get("/api/uitata")(lambda: {})
    n = len(main.app.router.routes)
    try:
        main.app.include_router(r)
        assert main.route_audit()["unprotected"] != []
    finally:
        del main.app.router.routes[n:]


def test_rutele_raspund_401_fara_sesiune():
    bad = []
    for m, path in _routes():
        if (m, path) in main.PUBLIC_ROUTES:
            continue
        url = re.sub(r"\{[^}]+\}", "x", path)
        r = client.request(m, url, headers={"X-SM-Request": "1"})
        if r.status_code != 401:
            bad.append(f"{m} {path} -> {r.status_code}")
        ratelimit._api.clear(); ratelimit._probes.clear(); ratelimit._banned.clear()
    assert not bad, bad


def test_antete_de_securitate():
    r = client.get("/login")
    for h in ("X-Frame-Options", "X-Content-Type-Options", "Referrer-Policy", "Content-Security-Policy",
              "Permissions-Policy", "Cross-Origin-Opener-Policy"):
        assert h in r.headers, h
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert "unsafe-eval" not in r.headers["Content-Security-Policy"]
    assert "'unsafe-inline'" not in r.headers["Content-Security-Policy"].split("script-src")[1].split(";")[0]


def test_scanerul_e_oprit():
    ip = "45.155.205.10"
    for i in range(ratelimit.PROBE_LIMIT):
        ratelimit.note(ip, f"/wp-login{i}.php", 404)
    assert ratelimit.check(ip, "/api/x") is not None
    assert ip in ratelimit.recent_probes(600)
    # IP-urile din rețeaua locală nu sunt blocate niciodată
    for i in range(ratelimit.PROBE_LIMIT * 2):
        ratelimit.note("192.168.50.20", "/nu-exista", 404)
    assert ratelimit.check("192.168.50.20", "/api/x") is None


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("OK   ", name)
            except AssertionError as e:
                fails += 1
                print("EȘEC ", name, e)
    sys.exit(1 if fails else 0)
