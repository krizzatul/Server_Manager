"""PowerShell în panou: cine îl poate deschide și o consolă adevărată, pe Windows."""
import re
import sys
import time

import pytest

from app import auth, confirm, terminal

PW = "parola-de-test"


class Pty:
    """Consolă inventată: repetă ce primește, ca să verificăm regulile fără Windows."""

    def __init__(self, cols, rows):
        self.size, self.out, self.live, self.pid = (cols, rows), ["PS C:\\> "], True, 0
        self.got = ""

    def read(self, blocking=False):
        return self.out.pop(0) if self.out else ""

    def write(self, s):
        self.got += s
        if s == "exit\r":
            self.live = False
        else:
            self.out.append(s)

    def isalive(self):
        return self.live

    def set_size(self, c, r):
        self.size = (c, r)


@pytest.fixture
def term(login, monkeypatch):
    made = []
    monkeypatch.setattr(terminal, "supported", lambda: True)
    monkeypatch.setattr(terminal, "_spawn", lambda c, r: made.append(Pty(c, r)) or made[-1])
    monkeypatch.setattr(auth, "check_password", lambda u, p: p == PW)
    monkeypatch.setattr("app.routes.terminal.WAIT", 0.4)
    for d in (terminal._terms, confirm._unlocked, confirm._misses, auth._failures, auth._user_failures):
        d.clear()
    login.made = made
    yield login
    for t in list(terminal._terms.values()):
        t.closing = True
    for d in (terminal._terms, confirm._unlocked, auth._failures, auth._user_failures):
        d.clear()


def _unlock(c):
    r = c.post("/api/terminal/unlock", json={"password": PW})
    assert r.status_code == 200 and r.json()["unlocked"]


def _open(c):
    r = c.post("/api/terminal/open", json={"cols": 100, "rows": 30})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _until(c, tid, text, pos=-1, sec=5):
    got, end = "", time.time() + sec
    while time.time() < end:
        r = c.get(f"/api/terminal/{tid}/output?pos={pos}").json()
        got, pos = got + r.get("data", ""), r.get("pos", pos)
        if text in got or not r.get("alive"):
            break
    return got, pos


def test_fara_parola_nu_porneste_nimic(term):
    assert term.get("/api/terminal").json()["unlocked"] is False
    assert term.post("/api/terminal/open", json={"cols": 80, "rows": 24}).status_code == 403
    assert term.post("/api/terminal/unlock", json={"password": "gresita"}).status_code == 400
    assert term.post("/api/terminal/open", json={"cols": 80, "rows": 24}).status_code == 403
    assert not term.made


def test_cinci_parole_gresite_inchid_sesiunea(term):
    for _ in range(5):
        assert term.post("/api/terminal/unlock", json={"password": "x"}).status_code == 400
    assert term.get("/api/terminal").status_code == 401


def test_scrie_si_citeste(term):
    _unlock(term)
    tid = _open(term)
    got, pos = _until(term, tid, "PS C:")
    term.post(f"/api/terminal/{tid}/input", json={"data": "ăîșț\r"})
    got, pos = _until(term, tid, "ăîșț", pos)
    assert got == "ăîșț\r"                                  # doar ce e nou față de poziția cerută
    assert _until(term, tid, "ăîșț")[0].startswith("PS C:")  # la reîncărcarea paginii vine tot textul
    term.post(f"/api/terminal/{tid}/resize", json={"cols": 5000, "rows": 1})
    assert term.made[0].size == (400, 5)
    term.post(f"/api/terminal/{tid}/input", json={"data": "exit\r"})
    time.sleep(.2)
    r = term.get(f"/api/terminal/{tid}/output?pos={pos}").json()
    assert r["alive"] is False and "închis" in r["why"]


def test_alta_sesiune_sau_alta_adresa_nu_ajunge_la_consola(term):
    _unlock(term)
    tid = _open(term)
    tok = next(iter(confirm._unlocked))
    user, ip, until = confirm._unlocked[tok]
    s = {"token": tok, "user": user, "ip_now": ip}
    assert terminal.read(s, tid, -1)["alive"]
    for other in (dict(s, token="alta"), dict(s, ip_now="203.0.113.9"), dict(s, user="altul")):
        for call in (lambda o=other: terminal.read(o, tid, -1), lambda o=other: terminal.write(o, tid, "x"), lambda o=other: terminal.open_(o, 80, 24)):
            with pytest.raises(terminal.Locked):
                call()
    confirm._unlocked["alta"] = ("altul", ip, until)       # alt utilizator, cu parola lui confirmată
    with pytest.raises(terminal.TerminalError, match="nu mai există"):
        terminal.read(dict(s, token="alta", user="altul"), tid, -1)
    confirm._unlocked[tok] = (user, ip, time.time() - 1)   # confirmarea a expirat
    assert term.get(f"/api/terminal/{tid}/output").json() == {"locked": True}
    assert term.post(f"/api/terminal/{tid}/input", json={"data": "x"}).status_code == 403
    assert term.made[0].got == ""


def test_limite(term):
    _unlock(term)
    ids = [_open(term) for _ in range(terminal.MAX_TERMS)]
    assert term.post("/api/terminal/open", json={"cols": 80, "rows": 24}).status_code == 400
    assert term.post(f"/api/terminal/{ids[0]}/close").status_code == 200
    _open(term)
    for bad in (None, 5, ["x"], "x" * (terminal.MAX_INPUT + 1)):
        assert term.post(f"/api/terminal/{ids[1]}/input", json={"data": bad}).status_code == 400
    assert term.post("/api/terminal/open", json={"cols": "80", "rows": 24}).status_code == 400
    assert term.post("/api/terminal/open", json={"cols": 80, "rows": 24}, headers={"X-SM-Request": "0"}).status_code == 403


def test_textul_vechi_se_taie(term):
    _unlock(term)
    tid = _open(term)
    _until(term, tid, "PS C:")                              # altfel promptul s-ar putea adăuga după textul de probă
    t = terminal._terms[tid]
    t._add("a" * terminal.KEEP)
    t._add("sfarsit")
    r = term.get(f"/api/terminal/{tid}/output?pos=3").json()
    assert len(r["data"]) <= terminal.KEEP and r["data"].endswith("sfarsit") and r["pos"] == t.base + len(t.text)


def test_consola_nu_consuma_limita_panoului(term, monkeypatch):
    from app import ratelimit
    monkeypatch.setattr(ratelimit, "API_PER_MIN", 5)
    ratelimit._api.clear()
    ratelimit._term.clear()
    ratelimit._banned.clear()
    assert all(ratelimit.check("198.51.100.4", "/api/terminal/x/input") is None for _ in range(50))
    assert ratelimit.check("198.51.100.4", "/api/overview") is None
    monkeypatch.setattr(ratelimit, "TERM_PER_MIN", 50)
    assert ratelimit.check("198.51.100.4", "/api/terminal/x/input")
    ratelimit._api.clear()
    ratelimit._term.clear()


def test_consola_uitata_se_inchide(term, monkeypatch):
    _unlock(term)
    tid = _open(term)
    monkeypatch.setattr(terminal, "IDLE", 0.1)
    time.sleep(.5)
    assert "nu a mai fost folosită" in term.get(f"/api/terminal/{tid}/output?pos=0").json()["why"]


def test_ce_se_scrie_nu_ajunge_in_jurnal(term):
    _unlock(term)
    tid = _open(term)
    term.post(f"/api/terminal/{tid}/input", json={"data": "secret-inventat-91"})
    term.post(f"/api/terminal/{tid}/close")
    time.sleep(.2)
    log = str(auth.read_audit())
    assert "consolă deschisă" in log and "consolă închisă" in log and "secret-inventat-91" not in log and PW not in log


@pytest.mark.skipif(sys.platform != "win32", reason="consola Windows")
def test_powershell_adevarat(term, monkeypatch):
    monkeypatch.undo()
    monkeypatch.setattr(auth, "check_password", lambda u, p: p == PW)
    monkeypatch.setenv("SM_SECRET_TEST", "nu-trebuie-vazut")
    _unlock(term)
    tid = _open(term)

    def run(cmd, want, pos, sec=60):
        term.post(f"/api/terminal/{tid}/input", json={"data": cmd + "\r"})
        got, pos = _until(term, tid, want, pos, sec)
        return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07", "", got), pos

    got, pos = _until(term, tid, "PS C:\\>", -1, 90)
    # xterm.js răspunde singur la întrebările consolei; aici răspundem noi, dacă întreabă
    if "\x1b[6n" in got:
        term.post(f"/api/terminal/{tid}/input", json={"data": "\x1b[1;1R"})
        got2, pos = _until(term, tid, "PS C:\\>", pos, 90)
        got += got2
    assert "PS C:\\>" in got, repr(got[-500:])
    got, pos = run("$x = 40; 'rez' + ($x + 2)", "rez42", pos)
    assert "rez42" in got, repr(got[-500:])
    got, pos = run("'pastrat' + $x", "pastrat40", pos)          # variabilele rămân între comenzi
    assert "pastrat40" in got
    got, pos = run("'env[' + $env:SM_SECRET_TEST + ']'", "env[]", pos)
    assert "env[]" in got
    got, pos = run("[char]0x0219 + 'i' + [char]0x0103", "șiă", pos)
    assert "șiă" in got
    got, pos = run("$n = Read-Host 'Nume'; 'salut ' + $n", "Nume:", pos)
    got, pos = run("Ion", "salut Ion", pos)                     # programele care pun întrebări merg
    assert "salut Ion" in got
    term.post(f"/api/terminal/{tid}/input", json={"data": "ping -t 127.0.0.1\r"})
    got, pos = _until(term, tid, "TTL=", pos, 60)
    assert "TTL=" in got
    term.post(f"/api/terminal/{tid}/input", json={"data": "\x03"})     # Ctrl+C oprește comanda, nu consola
    got, pos = _until(term, tid, "Control-C", pos, 30)
    assert "Control-C" in got
    time.sleep(2)                                               # Windows golește tastele scrise în timpul opririi
    pid = terminal._terms[tid].pty.pid
    got, pos = run("'dupa' + 1", "dupa1", pos)
    assert "dupa1" in got
    import psutil
    assert psutil.pid_exists(pid)
    assert term.post(f"/api/terminal/{tid}/close").status_code == 200
    end = time.time() + 15
    while psutil.pid_exists(pid) and time.time() < end:
        time.sleep(.2)
    assert not psutil.pid_exists(pid)
