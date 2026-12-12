"""Plajele de IP-uri ale marilor furnizori cloud (Amazon, Google Cloud, Microsoft Azure, Oracle, DigitalOcean, Linode).

Vizitele de pe aceste adrese sunt aproape întotdeauna roboți (scanere, crawlere, monitorizări), chiar dacă se prezintă
ca un browser obișnuit, așa că statisticile site-ului le numără separat. Listele publice ale furnizorilor se descarcă
de pe server o dată pe săptămână și se păstrează în data/cloud_ranges.json.
"""
import bisect
import csv
import io
import ipaddress
import json
import re
import threading
import time
import urllib.request

from .config import DATA_DIR, read_json, write_json

FILE = DATA_DIR / "cloud_ranges.json"
MAX_AGE = 7 * 86400
UA = {"User-Agent": "ServerManager/1.0"}

_lock = threading.Lock()
_loaded = None          # {4: (starts, ends, names), 6: (...)}
_refreshing = False
_data_time = None       # momentul descărcării listelor încărcate în memorie


def _get(url: str, timeout=30) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _aws():
    d = json.loads(_get("https://ip-ranges.amazonaws.com/ip-ranges.json"))
    return [p["ip_prefix"] for p in d.get("prefixes", [])] + [p["ipv6_prefix"] for p in d.get("ipv6_prefixes", [])]


def _gcp():
    d = json.loads(_get("https://www.gstatic.com/ipranges/cloud.json"))
    return [p.get("ipv4Prefix") or p.get("ipv6Prefix") for p in d.get("prefixes", [])]


def _azure():
    # adresa fișierului Microsoft se schimbă săptămânal; o luăm din pagina de descărcare
    page = _get("https://www.microsoft.com/en-us/download/details.aspx?id=56519").decode("utf-8", "replace")
    m = re.search(r'https://download\.microsoft\.com/download/[^"\']+ServiceTags_Public_\d+\.json', page)
    if not m:
        return []
    d = json.loads(_get(m.group(0), timeout=60))
    out = []
    for v in d.get("values", []):
        if v.get("name") == "AzureCloud":
            out += v.get("properties", {}).get("addressPrefixes", [])
    return out


def _oracle():
    d = json.loads(_get("https://docs.oracle.com/en-us/iaas/tools/public_ip_ranges.json"))
    return [c["cidr"] for r in d.get("regions", []) for c in r.get("cidrs", [])]


def _csv_first_col(url):
    rows = csv.reader(io.StringIO(_get(url).decode("utf-8", "replace")))
    return [r[0].strip() for r in rows if r and r[0].strip() and not r[0].startswith("#")]


SOURCES = {
    "Amazon AWS": _aws,
    "Google Cloud": _gcp,
    "Microsoft Azure": _azure,
    "Oracle Cloud": _oracle,
    "DigitalOcean": lambda: _csv_first_col("https://digitalocean.com/geo/google.csv"),
    "Linode/Akamai": lambda: _csv_first_col("https://geoip.linode.com/"),
}


def _build(data: dict):
    """Transformă listele de prefixe în intervale sortate, pentru căutare rapidă (bisect)."""
    out = {}
    for ver in (4, 6):
        spans = []
        for name, prefixes in data.get("providers", {}).items():
            for p in prefixes:
                try:
                    n = ipaddress.ip_network(p, strict=False)
                except ValueError:
                    continue
                if n.version == ver:
                    spans.append((int(n.network_address), int(n.broadcast_address), name))
        spans.sort()
        merged = []
        for s, e, nm in spans:
            if merged and s <= merged[-1][1] + 1:
                if e > merged[-1][1]:
                    merged[-1] = (merged[-1][0], e, merged[-1][2])
            else:
                merged.append((s, e, nm))
        out[ver] = ([m[0] for m in merged], [m[1] for m in merged], [m[2] for m in merged])
    return out


def refresh(force=False):
    """Descarcă listele (în fundal). Un furnizor care nu răspunde își păstrează lista veche."""
    global _refreshing, _loaded
    if not force and _data_time is not None and time.time() - _data_time < MAX_AGE:
        return
    with _lock:
        if _refreshing:
            return
        _refreshing = True

    def run():
        global _refreshing, _loaded, _data_time
        try:
            old = read_json(FILE, {})
            if not force and time.time() - old.get("time", 0) < MAX_AGE:
                _data_time = old.get("time", 0)
                return
            providers = dict(old.get("providers", {}))
            errors = {}
            for name, fn in SOURCES.items():
                try:
                    lst = [p for p in fn() if p]
                    if lst:
                        providers[name] = lst
                except Exception as e:
                    errors[name] = str(e)[:200]
            data = {"time": time.time(), "providers": providers, "errors": errors}
            write_json(FILE, data)
            _loaded = _build(data)
            _data_time = data["time"]
        finally:
            _refreshing = False
    threading.Thread(target=run, daemon=True).start()


def _tables():
    global _loaded, _data_time
    if _loaded is None:
        data = read_json(FILE, {})
        _loaded = _build(data)
        _data_time = data.get("time", 0)
    refresh()           # nu face nimic dacă listele au sub 7 zile
    return _loaded


def provider(ip: str) -> str | None:
    """Numele furnizorului cloud căruia îi aparține IP-ul, sau None."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if a.version == 6 and a.ipv4_mapped:
        a = a.ipv4_mapped
    starts, ends, names = _tables()[a.version]
    i = bisect.bisect_right(starts, int(a)) - 1
    if i >= 0 and int(a) <= ends[i]:
        return names[i]
    return None


def info() -> dict:
    data = read_json(FILE, {})
    return {"time": data.get("time"), "counts": {k: len(v) for k, v in data.get("providers", {}).items()},
            "errors": data.get("errors", {})}
