"""Ce folosesc toate rutele: citirea corpului JSON, erorile afișabile, confirmarea cu codul 2FA și țara unui IP."""
from fastapi import HTTPException, Request

from . import auth, confirm, geoip, winops, winupdate
from .auth import audit
from .config import CONFIG


def _err(e: Exception, status=400):
    raise HTTPException(status_code=status, detail=str(e))


async def _body(request: Request) -> dict:
    """Corpul JSON al cererii, doar ca obiect; altfel 400 (nu 500)."""
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Cerere invalidă: corpul trebuie să fie JSON.")
    if not isinstance(d, dict):
        raise HTTPException(400, "Cerere invalidă: se aștepta un obiect JSON.")
    return d


def step_up_on() -> bool:
    """Dacă e oprit (implicit), codul 2FA se cere doar la autentificare, nu și la operațiile sensibile."""
    return bool(CONFIG.get("security", {}).get("step_up_2fa", False))


def _code_ok(s, d) -> bool:
    return (not step_up_on()) or auth.verify_code(s["user"], str(d.get("code", "")))


_code_misses: dict = {}


def _need_code(s, d, critical: bool = False):
    """Codul 2FA la operațiile sensibile se cere doar dacă e pornită setarea „cere codul și la operațiile sensibile”
    (implicit oprită: 2FA doar la autentificare). critical marchează acțiunile care pot da control asupra serverului
    (conturi, actualizare, acces/expunere, restaurări, chei API): fără cod, ele cer parola panoului."""
    if critical and not step_up_on():
        return _need_password(s)
    ok = _code_ok(s, d)
    if not ok:
        audit(s["user"], "setări", "cod 2FA greșit la confirmare", s["ip_now"], ok=False)
        n = _code_misses[s["token"]] = _code_misses.get(s["token"], 0) + 1
        if n >= 5:   # o sesiune care ghicește coduri e închisă
            _code_misses.pop(s["token"], None)
            auth.destroy_session(s["token"])
            audit(s["user"], "sesiune închisă", "5 coduri 2FA greșite la confirmare", s["ip_now"], ok=False)
            raise HTTPException(401, "Prea multe coduri greșite. Sesiunea a fost închisă; autentifică-te din nou.")
        raise HTTPException(403, "Cod 2FA greșit sau deja folosit. Așteaptă codul următor.")


def _need_password(s):
    """428: pagina cere parola, o trimite la /api/confirm și repetă singură cererea (static/js/nucleu.js)."""
    if not confirm.ok(s):
        raise HTTPException(428, "Confirmă cu parola panoului.")


def _wa(fn, *a):
    try:
        return fn(*a)
    except winops.WinOpsError as e:
        _err(e)


def _wu(fn, *a, **k):
    try:
        return fn(*a, **k)
    except winupdate.WUError as e:
        _err(e)


def _cc(ip: str) -> str:
    try:
        return (geoip.country(ip) or "") if geoip.available() else ""
    except Exception:
        return ""
