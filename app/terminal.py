"""PowerShell în panou: o consolă Windows adevărată (ConPTY), cu Tab, istoric, culori și programe interactive.

Panoul rulează ca SYSTEM, deci consola are drepturi depline pe server. De aceea:
- se deschide doar după ce sesiunea confirmă încă o dată parola; confirmarea ține 30 de minute de la ultima tastă, numai
  pentru sesiunea și adresa IP care au dat-o. O sesiune furată nu ajunge la consolă;
- cinci parole greșite închid sesiunea, iar greșelile se adună la blocarea contului și a adresei, ca la autentificare;
- deschiderea, închiderea și refuzurile intră în jurnal; o consolă uitată se închide singură.
Ce se scrie în consolă nu se păstrează în jurnal, pentru că poate conține parole.
"""
import os
import secrets
import sys
import threading
import time

from . import auth
from .config import IS_WINDOWS

UNLOCK = 1800                       # secunde de la ultima tastă
IDLE = 1800                         # fără nicio tastă și niciun rezultat
ALONE = 7200                        # nicio fereastră nu o mai urmărește
MAX_TERMS = 3
KEEP, TRIM = 600_000, 400_000       # caractere păstrate pentru reîncărcarea paginii
MAX_INPUT = 100_000

_lock = threading.RLock()
_terms: dict = {}
_unlocked: dict = {}                # sesiune → (utilizator, ip, până când)
_misses: dict = {}


class TerminalError(Exception):
    pass


class Locked(TerminalError):
    pass


def _spawn(cols: int, rows: int):
    """Pornește powershell.exe într-o consolă invizibilă. Programul se ia cu calea completă, nu din PATH."""
    from winpty import PTY, Backend
    root = os.environ.get("SystemRoot", r"C:\Windows")
    exe = os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    env = "".join(f"{k}={v}\0" for k, v in os.environ.items() if not k.startswith("SM_"))
    pty = PTY(cols, rows, backend=Backend.ConPTY)
    if not pty.spawn(exe, cmdline=" -NoLogo", cwd=os.path.splitdrive(root)[0] + "\\", env=env):
        raise TerminalError("PowerShell nu a pornit.")
    return pty


class Term:
    def __init__(self, user: str, ip: str, cols: int, rows: int):
        self.id, self.user, self.ip = secrets.token_hex(8), user, ip
        self.pty = _spawn(cols, rows)
        self.text, self.base = "", 0            # textul păstrat și poziția primului lui caracter
        self.alive, self.closing, self.why = True, False, ""
        self.started = self.last_in = self.last_out = self.last_seen = time.time()
        threading.Thread(target=self._loop, daemon=True, name="terminal").start()

    def _add(self, s: str):
        with _lock:
            self.text += s
            self.last_out = time.time()
            if len(self.text) > KEEP:
                self.base += len(self.text) - TRIM
                self.text = self.text[-TRIM:]

    def _loop(self):
        pause = 0.005
        try:
            while not self.closing:
                s = self.pty.read(blocking=False)
                if s:
                    self._add(s)
                    pause = 0.005
                    continue
                if not self.pty.isalive():
                    self.why = self.why or "PowerShell s-a închis."
                    break
                now = time.time()
                if now - max(self.last_in, self.last_out) > IDLE or now - self.last_seen > ALONE:
                    self.why = "Consola s-a închis singură, pentru că nu a mai fost folosită."
                    break
                time.sleep(pause)
                pause = min(pause * 1.3, 0.03)
        except Exception as e:  # noqa: BLE001 — la închidere, citirea se termină cu o eroare a consolei
            self.why = self.why or f"Consola s-a închis ({type(e).__name__})."
        self._end()

    def _end(self):
        with _lock:
            pty, self.pty, self.alive = self.pty, None, False
        try:
            import psutil
            if pty is not None and pty.pid and pty.isalive():
                psutil.Process(pty.pid).kill()      # ce a pornit în aceeași consolă se închide odată cu ea
        except Exception:  # noqa: BLE001 — procesul s-a închis între timp
            pass
        del pty
        auth.audit(self.user, "powershell", "consolă închisă" + (f": {self.why}" if self.why else ""), self.ip)


# ----------------------------------------------------------------- parola
def _is_unlocked(s: dict) -> bool:
    with _lock:
        u = _unlocked.get(s["token"])
        return bool(u and u[0] == s["user"] and u[1] == s["ip_now"] and u[2] > time.time())


def _extend(s: dict):
    with _lock:
        now = time.time()
        for k in [k for k, u in _unlocked.items() if u[2] <= now]:
            del _unlocked[k]
        _unlocked[s["token"]] = (s["user"], s["ip_now"], now + UNLOCK)


def unlock(s: dict, password: str):
    ip, user = s["ip_now"], s["user"]
    if auth.is_locked(ip) or auth.account_locked(user):
        raise TerminalError("Prea multe încercări greșite. Încearcă mai târziu.")
    if not password or not auth.check_password(user, password):
        auth.register_failure(ip)
        auth.register_user_failure(user)
        auth.audit(user, "powershell", "parolă greșită la deschiderea consolei", ip, ok=False)
        with _lock:
            n = _misses[s["token"]] = _misses.get(s["token"], 0) + 1
            if n >= 5:
                _misses.pop(s["token"], None)
        if n >= 5:
            auth.destroy_session(s["token"])
            auth.audit(user, "sesiune închisă", "5 parole greșite la PowerShell", ip, ok=False)
        raise TerminalError("Parolă greșită.")
    with _lock:
        _misses.pop(s["token"], None)
    _extend(s)


def _need(s: dict):
    if not _is_unlocked(s):
        raise Locked("Confirmă parola ca să folosești PowerShell.")


def _get(s: dict, tid: str) -> Term:
    _need(s)
    with _lock:
        t = _terms.get(tid)
    if t is None or t.user != s["user"]:
        raise TerminalError("Consola nu mai există.")
    return t


# ----------------------------------------------------------------- operații
def _size(cols, rows) -> tuple:
    if type(cols) is not int or type(rows) is not int:
        raise TerminalError("Dimensiuni invalide.")
    return max(20, min(400, cols)), max(5, min(200, rows))


def supported() -> bool:
    return IS_WINDOWS


def listing(s: dict) -> dict:
    ok = _is_unlocked(s)
    with _lock:
        terms = [{"id": t.id, "started": t.started} for t in _terms.values() if t.alive and t.user == s["user"]] if ok else []
    return {"supported": supported(), "unlocked": ok, "terms": terms,
            "build": sys.getwindowsversion().build if IS_WINDOWS else 0}


def open_(s: dict, cols, rows) -> dict:
    _need(s)
    if not supported():
        raise TerminalError("PowerShell merge doar când panoul rulează pe Windows.")
    cols, rows = _size(cols, rows)
    with _lock:
        for k in [k for k, t in _terms.items() if not t.alive]:
            del _terms[k]
        if len(_terms) >= MAX_TERMS:
            raise TerminalError(f"Sunt deja {MAX_TERMS} console deschise. Închide una dintre ele.")
        try:
            t = Term(s["user"], s["ip_now"], cols, rows)
        except TerminalError:
            raise
        except Exception as e:  # noqa: BLE001 — erori ale consolei Windows, arătate în panou
            raise TerminalError(f"PowerShell nu a pornit: {e}")
        _terms[t.id] = t
    auth.audit(s["user"], "powershell", "consolă deschisă", s["ip_now"])
    return {"id": t.id}


def write(s: dict, tid: str, data):
    t = _get(s, tid)
    if not isinstance(data, str) or len(data) > MAX_INPUT:
        raise TerminalError("Text prea lung pentru o singură lipire.")
    _extend(s)
    t.last_in = time.time()
    pty = t.pty
    if pty is None:
        raise TerminalError("Consola s-a închis.")
    try:
        for i in range(0, len(data), 2000):
            pty.write(data[i:i + 2000])
    except Exception as e:  # noqa: BLE001
        raise TerminalError(f"Consola nu a primit textul ({type(e).__name__}).")


def resize(s: dict, tid: str, cols, rows):
    t, (cols, rows) = _get(s, tid), _size(cols, rows)
    pty = t.pty
    if pty is not None:
        try:
            pty.set_size(cols, rows)
        except Exception:  # noqa: BLE001 — consola tocmai se închide
            pass


def read(s: dict, tid: str, pos: int) -> dict:
    """Ce s-a scris de la poziția `pos`. `skipped`: textul mai vechi nu se mai păstrează."""
    t = _get(s, tid)
    with _lock:
        t.last_seen = time.time()
        end = t.base + len(t.text)
        start = max(t.base, min(pos, end)) if pos >= 0 else t.base
        return {"data": t.text[start - t.base:], "pos": end, "alive": t.alive, "why": t.why}


def close(s: dict, tid: str):
    t = _get(s, tid)
    t.closing = True
    with _lock:
        _terms.pop(tid, None)
