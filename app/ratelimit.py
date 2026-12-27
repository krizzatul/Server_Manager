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
_ai: dict[str, deque] = defaultdict(deque)
_term: dict[str, deque] = defaultdict(deque)
_stats = {"limited": 0, "banned_total": 0}
AI_PER_MIN = 120          # API-ul AI din rețea (/ai/...): fiecare cerere poate ține placa video ocupată
TERM_PER_MIN = 3000      # consola PowerShell: fiecare tastă și fiecare rezultat e o cerere; se numără separat
MAX_TRACKED = 50000       # câte IP-uri ținem minte cel mult (împotriva umplerii memoriei cu IP-uri false)
_last_sweep = [0.0]


def _sweep(now: float):
    """Curăță periodic IP-urile fără activitate recentă; peste MAX_TRACKED le scoate pe cele mai vechi."""
    if now - _last_sweep[0] < 30:
        return
    _last_sweep[0] = now
    for d, win in ((_api, 60), (_ai, 60), (_term, 60), (_probes, PROBE_WINDOW)):
        for ip in [ip for ip, q in d.items() if not q or now - q[-1] > win]:
            d.pop(ip, None)
        if len(d) > MAX_TRACKED:
            for ip, _ in sorted(d.items(), key=lambda kv: kv[1][-1] if kv[1] else 0)[:len(d) - MAX_TRACKED]:
                d.pop(ip, None)
    for ip in [ip for ip, t in _banned.items() if t <= now]:
        _banned.pop(ip, None)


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
        _sweep(now)
        for prefix, d, limit in (("/api/terminal/", _term, TERM_PER_MIN), ("/api/", _api, API_PER_MIN), ("/ai/", _ai, AI_PER_MIN)):
            if path.startswith(prefix):
                q = d[ip]
                while q and now - q[0] > 60:
                    q.popleft()
                if len(q) >= limit:
                    _stats["limited"] += 1
                    return int(60 - (now - q[0])) + 1
                q.append(now)
                break           # consola se numără doar la limita ei, nu și la cea generală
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
