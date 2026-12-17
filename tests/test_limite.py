"""S08: cererile prea mari sunt refuzate din antet, înainte de a fi citite; memoria limitatorului nu crește la nesfârșit."""
import time

from app import ratelimit


def test_corp_prea_mare(login):
    r = login.post("/api/ai/chat/image", content=b"x", headers={"Content-Length": str(50 * 1024 * 1024)})
    assert r.status_code == 413
    r = login.post("/api/settings/access", content=b"{}", headers={"Content-Length": str(40 * 1024 * 1024)})
    assert r.status_code == 413


def test_limitator_se_curata(monkeypatch):
    ratelimit._api.clear()
    now = time.time()
    for i in range(1000):
        ratelimit._api[f"203.0.113.{i % 250}-{i}"].append(now - 3600)
    ratelimit._last_sweep[0] = 0
    ratelimit.check("198.51.100.1", "/api/x")
    assert len(ratelimit._api) == 1


def test_limita_api_ai():
    ratelimit._ai.clear()
    ip = "198.51.100.7"
    res = [ratelimit.check(ip, "/ai/v1/chat/completions") for _ in range(ratelimit.AI_PER_MIN + 1)]
    assert res[-1] and not any(res[:-1])
    ratelimit._ai.clear()
