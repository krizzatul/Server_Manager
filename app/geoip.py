"""Țara unei adrese IP, din baza de date gratuită DB-IP „IP to Country Lite” (licență CC BY 4.0, https://db-ip.com).

Baza se descarcă de pe server (≈ 5 MB comprimat) în data/geoip/ și se actualizează lunar. Se încarcă în memorie doar
când e folosită (blocare pe țări, țara conexiunilor), sub formă de intervale sortate, ca o căutare să fie instantanee.
"""
import bisect
import csv
import gzip
import io
import ipaddress
import threading
import time
import urllib.request
from array import array
from datetime import date

from .config import DATA_DIR, read_json, write_json

DIR = DATA_DIR / "geoip"
FILE = DIR / "dbip-country-lite.csv.gz"
META = DIR / "meta.json"
URL = "https://download.db-ip.com/free/dbip-country-lite-{month}.csv.gz"
ATTRIBUTION = "IP Geolocation by DB-IP (https://db-ip.com), licență CC BY 4.0"
MAX_AGE_DAYS = 35

_lock = threading.Lock()
_db = None          # {"v4": (starts, ends, cc_idx), "v6": (...), "codes": [...], "month": ...}
_busy = {"downloading": False, "error": None}


class GeoError(Exception):
    pass


def _months():
    t = date.today()
    cur = f"{t.year}-{t.month:02d}"
    py, pm = (t.year, t.month - 1) if t.month > 1 else (t.year - 1, 12)
    return [cur, f"{py}-{pm:02d}"]


def download() -> dict:
    """Descarcă baza lunii curente (sau a lunii trecute, dacă cea nouă nu e încă publicată)."""
    with _lock:
        if _busy["downloading"]:
            raise GeoError("Descărcarea rulează deja.")
        _busy["downloading"] = True
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        last = None
        for month in _months():
            try:
                req = urllib.request.Request(URL.format(month=month), headers={"User-Agent": "ServerManager"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = r.read()
                if len(data) < 500_000:
                    raise GeoError("fișier prea mic")
                with gzip.GzipFile(fileobj=io.BytesIO(data)) as g:   # verifică arhiva și formatul
                    first = g.readline().decode("utf-8", "replace")
                if first.count(",") < 2:
                    raise GeoError("format necunoscut")
                tmp = FILE.with_suffix(".tmp")
                tmp.write_bytes(data)
                tmp.replace(FILE)
                write_json(META, {"month": month, "downloaded": time.time(), "size": len(data)})
                _load(force=True)
                _busy["error"] = None
                return info()
            except Exception as e:
                last = e
        _busy["error"] = f"Nu am putut descărca baza de țări: {last}"
        raise GeoError(_busy["error"])
    finally:
        _busy["downloading"] = False


def _load(force=False):
    global _db
    with _lock:
        if _db is not None and not force:
            return _db
        if not FILE.exists():
            return None
        codes, idx = [], {}
        v4s, v4e, v4c = array("I"), array("I"), array("H")
        v6s, v6e, v6c = [], [], array("H")
        with gzip.open(FILE, "rt", encoding="utf-8", newline="") as f:
            for row in csv.reader(f):
                if len(row) < 3:
                    continue
                cc = row[2].strip().upper()
                if cc not in idx:
                    idx[cc] = len(codes)
                    codes.append(cc)
                try:
                    a, b = ipaddress.ip_address(row[0]), ipaddress.ip_address(row[1])
                except ValueError:
                    continue
                if a.version == 4:
                    v4s.append(int(a)); v4e.append(int(b)); v4c.append(idx[cc])
                else:
                    v6s.append(int(a)); v6e.append(int(b)); v6c.append(idx[cc])
        _db = {"v4": (v4s, v4e, v4c), "v6": (v6s, v6e, v6c), "codes": codes, "month": read_json(META, {}).get("month")}
        return _db


def available() -> bool:
    return FILE.exists()


def country(ip: str) -> str | None:
    db = _load()
    if not db:
        return None
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if a.version == 6 and a.ipv4_mapped:
        a = a.ipv4_mapped
    if a.is_private or a.is_loopback or a.is_link_local:
        return None
    s, e, c = db["v4" if a.version == 4 else "v6"]
    n = int(a)
    i = bisect.bisect_right(s, n) - 1
    if i >= 0 and n <= e[i]:
        cc = db["codes"][c[i]]
        return None if cc == "ZZ" else cc
    return None


def ranges(codes: set[str], version: int) -> list[tuple[int, int]]:
    """Intervalele (început, sfârșit) ale țărilor date, unite unde se ating."""
    db = _load()
    if not db:
        raise GeoError("Baza de țări nu e descărcată.")
    want = {i for i, cc in enumerate(db["codes"]) if cc in codes}
    s, e, c = db["v4" if version == 4 else "v6"]
    out = []
    for i in range(len(s)):
        if c[i] in want:
            if out and s[i] <= out[-1][1] + 1:
                out[-1] = (out[-1][0], max(out[-1][1], e[i]))
            else:
                out.append((s[i], e[i]))
    return out


def countries() -> dict[str, int]:
    db = _load()
    if not db:
        return {}
    cnt = {}
    for key in ("v4", "v6"):
        for ci in db[key][2]:
            cc = db["codes"][ci]
            cnt[cc] = cnt.get(cc, 0) + 1
    cnt.pop("ZZ", None)
    return cnt


def info() -> dict:
    m = read_json(META, {})
    age = (time.time() - m["downloaded"]) / 86400 if m.get("downloaded") else None
    return {"available": FILE.exists(), "month": m.get("month"), "age_days": round(age, 1) if age is not None else None,
            "downloading": _busy["downloading"], "error": _busy["error"], "attribution": ATTRIBUTION}


def needs_refresh() -> bool:
    m = read_json(META, {})
    return not FILE.exists() or time.time() - m.get("downloaded", 0) > MAX_AGE_DAYS * 86400
