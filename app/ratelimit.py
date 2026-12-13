"""Limitarea cererilor spre panou și depistarea scanerelor.

- Fiecare IP poate face cel mult API_PER_MIN cereri pe minut la /api/ (interfața face câteva pe secundă, deci limita
  nu se simte la folosire normală). Peste ea primește 429.
- Cererile „suspecte” (adrese inexistente, cereri fără autentificare, CSRF respins) se numără pe IP. Un IP care strânge
  PROBE_LIMIT în PROBE_WINDOW e tratat ca scaner: primește 429 la orice timp de BAN_MIN minute și e trimis blocării
  automate din firewall (dacă e activă), la fel ca un IP care încearcă parole.
IP-urile din rețeaua locală nu sunt blocate niciodată (doar limitate), ca să nu te poți încuia singur pe dinafară.
"""
import ipaddress
import threading
import time
from collections import defaultdict, deque

API_PER_MIN = 900
PROBE_LIMIT = 40
PROBE_WINDOW = 600
BAN_MIN = 15

_lock = threading.Lock()
_api: dict[str, deque] = defaultdict(deque)
_probes: dict[str, deque] = defaultdict(deque)
_banned: dict[str, float] = {}
_stats = {"limited": 0, "banned_total": 0}


def _private(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private or a.is_loopback or a.is_link_local
    except ValueError:
        return False


def check(ip: str, path: str) -> int | None:
    """Întoarce un număr de secunde de așteptare (429) sau None dacă cererea poate trece."""
    now = time.time()
    with _lock:
        until = _banned.get(ip)
        if until:
            if until > now:
                return int(until - now) + 1
            _banned.pop(ip, None)
        if path.startswith("/api/"):
            q = _api[ip]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= API_PER_MIN:
                _stats["limited"] += 1
                return int(60 - (now - q[0])) + 1
            q.append(now)
    return None


def note(ip: str, path: str, status: int):
    """Numără răspunsurile care arată a scanare: 404 (adresă inexistentă), 401 (fără sesiune), 403, 405."""
    if status not in (401, 403, 404, 405) or path in ("/favicon.ico", "/api/session", "/api/me"):
        return
    now = time.time()
    with _lock:
        q = _probes[ip]
        q.append(now)
        while q and now - q[0] > PROBE_WINDOW:
            q.popleft()
        if len(q) >= PROBE_LIMIT and not _private(ip) and ip not in _banned:
            _banned[ip] = now + BAN_MIN * 60
            _stats["banned_total"] += 1


def recent_probes(window_s: int) -> dict[str, int]:
    """Pentru blocarea automată din firewall: câte cereri suspecte a făcut fiecare IP public recent."""
    now = time.time()
    out = {}
    with _lock:
        for ip, q in list(_probes.items()):
            n = sum(1 for t in q if now - t < window_s)
            if n >= PROBE_LIMIT and not _private(ip):
                out[ip] = n
            if not q:
                _probes.pop(ip, None)
    return out


def status() -> dict:
    now = time.time()
    with _lock:
        return {"banned": [{"ip": ip, "seconds": int(t - now)} for ip, t in _banned.items() if t > now],
                "limited_total": _stats["limited"], "banned_total": _stats["banned_total"],
                "api_per_min": API_PER_MIN, "probe_limit": PROBE_LIMIT, "probe_window_min": PROBE_WINDOW // 60}
