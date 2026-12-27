"""Setările de răcire și de alimentare din iDRAC, citite și schimbate cu racadm, prin SSH.

iDRAC 8 nu le oferă prin Redfish (doar prin importul unui profil întreg de configurare), dar are comanda racadm în
propriul SSH. De aici pleacă doar „racadm getsensorinfo”, plus „racadm get” și „racadm set” pentru obiectele din listele de
mai jos, cu un număr întreg ca valoare. Cheia SSH a iDRAC-ului se confirmă o dată; parola nu pleacă spre altă cheie.
"""
import hashlib
import logging
import re
import socket
import threading
import time

from . import idrac

OBJ = "system.thermalsettings.FanSpeedOffset"
VALUES = {255: "Oprit", 0: "Low", 2: "Medium", 1: "High", 3: "Max"}
_NAMES = {"off": 255, "none": 255, "low": 0, "medium": 2, "high": 1, "max": 3}
GROUPS = ("system.thermalsettings", "system.power", "system.serverpwr")            # doar citire, toată grupa odată
OBJECTS = (OBJ, "system.thermalsettings.ThermalProfile", "system.thermalsettings.AirExhaustTemp",
           "system.thermalsettings.MinimumFanSpeed", "system.power.RedundancyPolicy", "system.power.Hotspare.Enable",
           "system.power.Hotspare.PrimaryPSU", "system.power.PFCEnable", "system.power.PFC.Enable",
           "system.serverpwr.PSRedPolicy",
           "system.power.Cap.Enable", "system.power.Cap.Watts", "system.power.Cap.MinThreshold", "system.power.Cap.MaxThreshold")
PORT = 22
TIMEOUT = 25
_lock = threading.RLock()       # iDRAC are puține sesiuni: o singură discuție odată

logging.getLogger("paramiko").setLevel(logging.CRITICAL)   # erorile ajung oricum în panou, cu text clar


class LoginRefused(idrac.IdracError):
    """Parolă greșită sau fără drepturi: nu reîncercăm des, ca iDRAC să nu blocheze adresa serverului."""


class KeyChanged(idrac.IdracError):
    pass


def _connect(c: dict):
    """Deschide canalul criptat, fără autentificare. Întoarce (transport, amprenta cheii)."""
    import paramiko
    host = idrac._split(c["host"])[0]
    try:
        sock = socket.create_connection((host, PORT), timeout=TIMEOUT)
    except OSError as e:
        raise idrac.IdracError(f"iDRAC ({host}) nu răspunde prin SSH, pe portul {PORT}. Verifică în iDRAC că serviciul SSH "
                               f"e pornit (iDRAC Settings → Network → Services). ({e})")
    t = None
    try:
        t = paramiko.Transport(sock)
        t.banner_timeout = t.auth_timeout = t.channel_timeout = TIMEOUT
        t.start_client(timeout=TIMEOUT)
        return t, hashlib.sha256(t.get_remote_server_key().asbytes()).hexdigest()
    except (paramiko.SSHException, OSError, EOFError) as e:
        (t or sock).close()
        raise idrac.IdracError(f"Nu pot deschide o conexiune SSH sigură cu iDRAC: {e or type(e).__name__}")


def fingerprint(c: dict | None = None) -> str:
    """Amprenta cheii SSH, aflată fără să trimitem utilizatorul sau parola."""
    t, fp = _connect(c or idrac.cfg())
    t.close()
    return fp


def _login(c: dict):
    import paramiko
    if not c.get("ssh_key"):
        raise KeyChanged("Cheia SSH a iDRAC-ului nu a fost confirmată încă.")
    t, fp = _connect(c)
    try:
        if fp != c["ssh_key"]:
            raise KeyChanged("Cheia SSH a iDRAC-ului s-a schimbat față de cea confirmată. Nu am trimis parola. Dacă ai resetat "
                             "sau ai actualizat iDRAC-ul, oprește și pornește din nou controlul ca să confirmi cheia nouă.")
        t.auth_password(c["user"], c["password"])
        if not t.is_authenticated():
            raise LoginRefused("iDRAC a refuzat autentificarea prin SSH.")
        return t
    except paramiko.AuthenticationException:
        t.close()
        raise LoginRefused("iDRAC a refuzat utilizatorul sau parola prin SSH. Contul folosit de panou are nevoie de drept de "
                           "conectare și de configurare (rolul „Operator” sau „Administrator”).")
    except (paramiko.SSHException, OSError, EOFError) as e:
        t.close()
        raise idrac.IdracError(f"Autentificarea SSH la iDRAC nu a mers: {e or type(e).__name__}")
    except BaseException:
        t.close()
        raise


def _exec(t, cmd: str, done) -> str:
    """Rulează o comandă și citește răspunsul până la capăt sau până apare rezultatul (unele iDRAC-uri nu închid canalul)."""
    ch = t.open_session(timeout=TIMEOUT)
    try:
        ch.set_combine_stderr(True)
        ch.exec_command(cmd)
        ch.settimeout(2)
        out, end = b"", time.monotonic() + TIMEOUT
        while time.monotonic() < end and len(out) < 20000:
            try:
                part = ch.recv(4096)
            except (socket.timeout, TimeoutError):
                if done(out.decode("utf-8", "replace")):
                    break
                continue
            if not part:
                break
            out += part
        return out.decode("utf-8", "replace")
    finally:
        ch.close()


def _parse(out: str) -> int:
    m = re.search(r"FanSpeedOffset\s*=\s*([^\r\n]+)", out)
    v = m.group(1).strip().lower() if m else ""
    if v.isdigit() and int(v) in VALUES:
        return int(v)
    for name, n in _NAMES.items():
        if v.startswith(name):
            return n
    raise _error(out)


def _error(out: str) -> idrac.IdracError:
    # tot răspunsul, nu doar prima linie: racadm scrie motivul pe rândurile următoare
    line = " ".join(x.strip() for x in out.splitlines() if x.strip() and not x.strip().startswith("[Key"))[:400]
    if re.search(r"privilege|permission|denied|not authorized", out, re.I):
        return LoginRefused("Contul iDRAC folosit de panou nu are dreptul să schimbe această setare. Dă-i în iDRAC rolul „Operator” "
                            f"sau „Administrator”. (iDRAC: {line[:200]})")
    return idrac.IdracError(f"iDRAC nu a acceptat comanda: {line or 'nu a răspuns nimic'}")


class Session:
    """O conexiune la racadm. Dacă iDRAC o închide după prima comandă, următoarea merge pe una nouă."""

    def __init__(self, c: dict | None = None):
        self.c, self.t, self.used = c or idrac.cfg(), None, False

    def __enter__(self):
        _lock.acquire()
        try:
            self.t = _login(self.c)
        except BaseException:
            _lock.release()
            raise
        return self

    def __exit__(self, *a):
        try:
            self.t.close()
        finally:
            _lock.release()

    def _run(self, cmd: str, done) -> str:
        import paramiko
        broken = (paramiko.SSHException, OSError, EOFError)
        try:
            try:
                return _exec(self.t, cmd, done)
            except broken:
                if not self.used:
                    raise
                self.t.close()
                self.t = _login(self.c)
                return _exec(self.t, cmd, done)
        except broken as e:
            raise idrac.IdracError(f"Conexiunea SSH cu iDRAC s-a întrerupt: {e or type(e).__name__}")
        finally:
            self.used = True

    def get(self, name: str) -> str:
        if name not in OBJECTS and name not in GROUPS:
            raise idrac.IdracError("Setare iDRAC necunoscută.")
        return self._run(f"racadm get {name}", lambda s: re.search(r"^(?!\s*\[)[^\r\n]*\S[^\r\n]*[\r\n]|ERROR", s, re.M))

    def sensors(self) -> str:
        """Toți senzorii; de aici aflăm curentul fiecărei surse, pe care iDRAC 8 nu îl dă prin Redfish."""
        return self._run("racadm getsensorinfo", lambda s: re.search(r"\d\s*Amps|ERROR", s))

    def set(self, name: str, value: int):
        if name not in OBJECTS or type(value) is not int or not 0 <= value <= 5000:
            raise idrac.IdracError("Setare iDRAC invalidă.")
        out = self._run(f"racadm set {name} {value}", lambda s: re.search(r"modified successfully|ERROR", s, re.I))
        if not re.search(r"success", out, re.I) or re.search(r"\bERROR\b", out):
            raise _error(out)


def read(c: dict | None = None) -> int:
    with Session(c) as s:
        return _parse(s.get(OBJ))


def write(value: int, c: dict | None = None) -> int:
    """Schimbă setarea și o citește înapoi; întoarce valoarea confirmată de iDRAC."""
    if type(value) is not int or value not in VALUES:
        raise idrac.IdracError("Treaptă de ventilatoare invalidă.")
    with Session(c) as s:
        s.set(OBJ, value)
        now = _parse(s.get(OBJ))
    if now != value:
        raise idrac.IdracError(f"iDRAC a primit treapta {VALUES[value]}, dar arată în continuare {VALUES[now]}.")
    return now
