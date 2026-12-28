"""Confirmarea cu parola panoului: acțiunile care pot da control asupra serverului o cer din nou, chiar dacă ești autentificat.

O sesiune rămasă deschisă (sau furată) nu e de ajuns ca să creezi conturi, să instalezi actualizări sau să deschizi PowerShell.
Confirmarea ține 30 de minute, numai pentru sesiunea și adresa IP care au dat-o; o tastă în consola PowerShell o prelungește.
Cinci parole greșite închid sesiunea, iar greșelile se adună la blocarea contului și a adresei, ca la autentificare.
"""
import threading
import time

from . import auth

UNLOCK = 1800

_lock = threading.RLock()
_unlocked: dict = {}                # sesiune → (utilizator, ip, până când)
_misses: dict = {}


class ConfirmError(Exception):
    pass


def ok(s: dict) -> bool:
    with _lock:
        u = _unlocked.get(s["token"])
        return bool(u and u[0] == s["user"] and u[1] == s["ip_now"] and u[2] > time.time())


def extend(s: dict):
    with _lock:
        now = time.time()
        for k in [k for k, u in _unlocked.items() if u[2] <= now]:
            del _unlocked[k]
        _unlocked[s["token"]] = (s["user"], s["ip_now"], now + UNLOCK)


def unlock(s: dict, password: str, what: str = "confirmarea unei acțiuni"):
    ip, user = s["ip_now"], s["user"]
    # adresa sesiunii e una de pe care s-a intrat deja cu parolă și cod, deci blocarea contului de la alții nu o privește
    if auth.is_locked(ip) or (ip not in auth.session_ips() and auth.account_locked(user, ip)):
        raise ConfirmError("Prea multe încercări greșite. Încearcă mai târziu.")
    if password:
        auth.register_failure(ip)            # înainte de verificare, ca la autentificare
        auth.register_user_failure(user)
    if not password or not auth.check_password(user, password):
        auth.audit(user, "confirmare cu parola", f"parolă greșită la {what}", ip, ok=False)
        with _lock:
            n = _misses[s["token"]] = _misses.get(s["token"], 0) + 1
            if n >= 5:
                _misses.pop(s["token"], None)
        if n >= 5:
            auth.destroy_session(s["token"])
            auth.audit(user, "sesiune închisă", f"5 parole greșite la {what}", ip, ok=False)
        raise ConfirmError("Parolă greșită.")
    with _lock:
        _misses.pop(s["token"], None)
    auth.attempt_ok(user, ip)
    auth.allow_ip(s["token"], ip)
    extend(s)
