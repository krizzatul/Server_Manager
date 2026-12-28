"""Drepturi Windows pe dosarul panoului (constatarea S05 din audit).

Codul panoului rulează ca SYSTEM, deci nimeni în afară de SYSTEM și Administratori nu trebuie să-l poată modifica,
iar datele (parole, secrete 2FA, chei, certificate, jurnale) nu trebuie să poată fi nici citite de alte conturi.
Implicit, un dosar creat în C:\\ moștenește „Modify” pentru Authenticated Users, ceea ce ar permite unui cont
Windows obișnuit să schimbe codul rulat ca SYSTEM.
"""
import logging
import subprocess
import threading

from .config import BASE_DIR, CONFIG, DATA_DIR, IS_WINDOWS, save_config, sysexe

ACL_VERSION = 1
log = logging.getLogger("servermanager")
_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SYSTEM, ADMINS, USERS = "*S-1-5-18", "*S-1-5-32-544", "*S-1-5-32-545"
STRANGERS = ["*S-1-1-0", "*S-1-5-11", "*S-1-3-0", "*S-1-5-32-545", "*S-1-5-4", "*S-1-5-32-547"]


def _icacls(*args) -> str:
    r = subprocess.run([sysexe("icacls.exe"), *args], capture_output=True, text=True, timeout=1800, creationflags=_FLAGS)
    if r.returncode != 0:
        raise RuntimeError((r.stdout + r.stderr).strip()[-400:])
    return r.stdout


def plan() -> list:
    """Comenzile aplicate (și pentru teste)."""
    base, data = str(BASE_DIR), str(DATA_DIR)
    return [
        # dosarul panoului: doar SYSTEM și Administratori scriu; Users doar citesc (ex. fișierele site-ului)
        [base, "/inheritance:r", "/grant:r", f"{SYSTEM}:(OI)(CI)F", f"{ADMINS}:(OI)(CI)F", f"{USERS}:(OI)(CI)RX", "/C", "/Q"],
        [base, "/remove:g", *[x for x in STRANGERS if x != USERS], "/C", "/Q"],
        # datele: doar SYSTEM și Administratori, nici măcar citire pentru alții
        [data, "/inheritance:r", "/grant:r", f"{SYSTEM}:(OI)(CI)F", f"{ADMINS}:(OI)(CI)F", "/C", "/Q"],
        [data, "/remove:g", *STRANGERS, "/C", "/Q"],
        # copiii primesc din nou moștenirea de la părinții reparați
        [base + "\\*", "/reset", "/T", "/C", "/Q"],
    ]


def apply() -> None:
    for cmd in plan():
        _icacls(*cmd)
    # /reset pe copii a pus și data\ pe moștenire din base (cu Users: RX) — îl blocăm din nou
    _icacls(str(DATA_DIR), "/inheritance:r", "/grant:r", f"{SYSTEM}:(OI)(CI)F", f"{ADMINS}:(OI)(CI)F", "/C", "/Q")
    _icacls(str(DATA_DIR), "/remove:g", *STRANGERS, "/C", "/Q")


def ensure():
    """O dată pe versiune de reguli, în fundal, la pornire."""
    if not IS_WINDOWS or CONFIG.get("acl_version") == ACL_VERSION:
        return

    def run():
        try:
            apply()
            CONFIG["acl_version"] = ACL_VERSION
            save_config(CONFIG)
            log.info("drepturile pe dosarul panoului au fost restrânse")
        except Exception as e:  # noqa: BLE001
            log.warning("nu am putut restrânge drepturile pe dosarul panoului: %s", e)
    threading.Thread(target=run, daemon=True, name="acl").start()


def status() -> dict:
    if not IS_WINDOWS:
        return {"applicable": False}
    try:
        out = _icacls(str(DATA_DIR))
    except Exception as e:  # noqa: BLE001
        return {"applicable": True, "ok": False, "error": str(e)}
    low = out.lower()
    bad = [n for n in ("everyone", "authenticated users", "builtin\\users", "creator owner") if n in low]
    return {"applicable": True, "ok": not bad and CONFIG.get("acl_version") == ACL_VERSION, "exposed_to": bad}
