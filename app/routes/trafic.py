"""Rute: Trafic, acces și istoricul resurselor."""
from fastapi import APIRouter, Depends

from .. import geoip, perflog, security, trafficlog, winops
from ..auth import read_audit, require_user
from ..monitor import connections, monitor
from ..web import _cc, _err

router = APIRouter()


def _top_cc(ips) -> list:
    from collections import Counter
    c = Counter()
    for ip, n in ips:
        c[_cc(ip) or "?"] += n
    return [{"cc": k, "count": v} for k, v in c.most_common(10)]


@router.get("/api/network")
def api_network(s=Depends(require_user)):
    d = {"nics": monitor.get_nics(), **connections()}
    for r in d.get("established", []):
        r["cc"] = _cc(r.get("remote_ip", "")) if r.get("external") else ""
    d["geo"] = geoip.available()
    return d


@router.get("/api/perf/history")
def api_perf_history(days: int = 1, s=Depends(require_user)):
    return perflog.history(days)


@router.get("/api/traffic/daily")
def api_traffic_daily(days: int = 30, s=Depends(require_user)):
    return {"days": trafficlog.daily(max(1, min(days, 120)))}


@router.get("/api/access/logons")
def api_logons(hours: int = 24, s=Depends(require_user)):
    try:
        d = dict(winops.logon_events(hours))
    except winops.WinOpsError as e:
        _err(e)
    d["top_failed_ips"] = [dict(x, cc=_cc(x.get("ip", ""))) for x in d.get("top_failed_ips", [])]
    d["failed_countries"] = _top_cc((x["ip"], x["count"]) for x in d["top_failed_ips"])
    d["events"] = [dict(e, cc=_cc(e.get("ip", "") or "")) for e in d.get("events", [])]
    return d


@router.get("/api/access/blocked")
def api_blocked(s=Depends(require_user)):
    try:
        d = dict(winops.firewall_blocked())
    except winops.WinOpsError as e:
        _err(e)
    d["top_ips"] = [dict(x, cc=_cc(x["ip"])) for x in d.get("top_ips", [])]
    d["recent"] = [dict(x, cc=_cc(x.get("src", ""))) for x in d.get("recent", [])]
    from collections import Counter
    d["countries"] = [{"cc": k, "count": v} for k, v in Counter((x["cc"] or "?") for x in d["recent"] if x.get("dir") == "RECEIVE").most_common(10)]
    return d


@router.get("/api/security/attacks")
def api_attacks(days: int = 30, s=Depends(require_user)):
    return security.attack_stats(max(1, min(days, 365)))


@router.get("/api/audit")
def api_audit(s=Depends(require_user)):
    return read_audit()
