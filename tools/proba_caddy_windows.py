"""Probă pe un Windows de unică folosință: serverul web vechi (2.8.4) se instalează ca pe server, apoi panoul îl actualizează.

Verifică ce nu se poate vedea pe Linux: sarcina Windows, schimbarea programului, canalul de administrare închis altor conturi și
cheia dintre Caddy și panou. Rulează ca administrator: python -X utf8 -u tools/proba_caddy_windows.py
"""
import http.server
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import accessguard, auth, hardening, runtime, website  # noqa: E402
from app.config import CONFIG, DATA_DIR  # noqa: E402

VECHI = ("2.8.4", "2631fbe1c4f6fb08783ed6dc6ac238d6655b4c923abe2bce1433dbd7fd079630")
NOU = (website.CADDY_VERSION, website.CADDY_SHA256)
primite = []


class Panou(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        primite.append({k.lower(): v for k, v in self.headers.items()})
        self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


def cere():
    primite.clear()
    end = time.time() + 30
    while True:
        try:
            ctx = __import__("ssl")._create_unverified_context()
            r = urllib.request.Request("https://127.0.0.1:8443/", headers={"X-Forwarded-For": "9.9.9.9", "X-SM-Proxy": "fals"})
            urllib.request.urlopen(r, timeout=5, context=ctx).read()
            return primite[-1]
        except OSError:
            if time.time() > end:
                print((website.caddy_dir() / "Caddyfile").read_text(encoding="utf-8"))
                for f in (website.caddy_dir() / "logs").glob("caddy*.log"):
                    print(f.read_text(encoding="utf-8", errors="replace")[-3000:])
                print("rulează:", website.is_running(), subprocess.run(["schtasks", "/query", "/tn", "ServerManager-Web", "/v", "/fo", "list"], capture_output=True, text=True).stdout[:1500])
                try:
                    p = subprocess.run([str(website.caddy_exe()), "run", "--config", "Caddyfile", "--adapter", "caddyfile"], cwd=website.caddy_dir(), capture_output=True, text=True, timeout=8)
                    print(p.returncode, p.stdout[-1500:], p.stderr[-1500:])
                except subprocess.TimeoutExpired as e:
                    print("pornit de mână, merge:", (e.stderr or b"")[-1500:])
                raise
            time.sleep(1)


def deschis(port):
    try:
        socket.create_connection(("127.0.0.1", port), 2).close()
        return True
    except OSError:
        return False


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8444), Panou)
threading.Thread(target=srv.serve_forever, daemon=True).start()
subprocess.run(["net", "stop", "http", "/y"], capture_output=True)      # pe mașinile de probă, portul 80 e ocupat de IIS
hardening.ensure()
time.sleep(5)
CONFIG.update(host="127.0.0.1", port=8444, tls=False)
CONFIG["public"] = {"active": True, "domain": "panou.proba.invalid", "port": 8443, "allowed": None, "lan_ips": ["127.0.0.1"]}

website.CADDY_VERSION, website.CADDY_SHA256 = VECHI
website.install_caddy(wait=True)
website.control("start")
h = cere()
assert website.caddy_version() == "2.8.4" and "x-sm-proxy" not in {k for k, v in h.items() if v != "fals"} and deschis(2019)
print("✔ 2.8.4 instalat și pornit; canalul de administrare e pe portul 2019")

website.CADDY_VERSION, website.CADDY_SHA256 = NOU
assert website.caddy_update()["update"]
website.upgrade_caddy("proba", wait=True)
h = cere()
assert website.caddy_version() == NOU[0], website.caddy_version()
assert h["x-sm-proxy"] == auth.proxy_key() and h["x-forwarded-for"] == "127.0.0.1" and h["host"] == "127.0.0.1:8443", h
assert not deschis(2019)
print(f"✔ actualizat la {NOU[0]}: cheia ajunge la panou, adresa falsă nu, portul 2019 e închis")

website.reload()
website.control("restart")                                      # oprire forțată: fișierul canalului rămâne pe disc
cere()
website.reload()
print("✔ repornire forțată și reîncărcare prin canalul nou")

# un cont obișnuit de pe server nu poate citi cheia și nu poate comanda serverul web
pw = "Pr!" + os.urandom(5).hex() + "Z"          # cel mult 14 caractere, altfel „net user” întreabă
subprocess.run(["net", "user", "proba_sm", pw, "/add"], check=True, capture_output=True)
exe, sock = website.caddy_exe(), DATA_DIR / "caddy.sock"
pub = Path(r"C:\Users\Public")
(pub / "p.py").write_text(f"""
import socket, subprocess
out = []
try: open(r'{auth.PROXY_KEY_FILE}').read(); out.append('CHEIE CITITA')
except OSError as e: out.append('cheie: ' + type(e).__name__)
r = subprocess.run([r'{exe}', 'stop', '--address', 'unix/{sock.as_posix()}'], capture_output=True)
out.append('oprire: ' + str(r.returncode))
open(r'C:\\Users\\Public\\p.txt', 'w').write(' | '.join(out))
""", encoding="utf-8")
subprocess.run(["icacls", str(pub), "/grant", "proba_sm:(OI)(CI)M", "/Q"], check=True, capture_output=True)
subprocess.run(["schtasks", "/create", "/tn", "ProbaSM", "/tr", f'"{sys.base_prefix}\\python.exe" C:\\Users\\Public\\p.py', "/sc", "once", "/st", "23:59",
                "/ru", "proba_sm", "/rp", pw, "/f"], check=True, capture_output=True)
subprocess.run(["powershell", "-NoProfile", "-Command",
                "$s=(Get-LocalUser proba_sm).SID.Value; secedit /export /cfg $env:TEMP\\s.inf /areas USER_RIGHTS | Out-Null; "
                "(Get-Content $env:TEMP\\s.inf) -replace '^(SeBatchLogonRight = .*)$', \"`$1,*$s\" | Set-Content $env:TEMP\\s.inf -Encoding Unicode; "
                "secedit /configure /db $env:TEMP\\s.sdb /cfg $env:TEMP\\s.inf /areas USER_RIGHTS | Out-Null"], check=True, capture_output=True)
subprocess.run(["schtasks", "/run", "/tn", "ProbaSM"], check=True, capture_output=True)
for _ in range(40):
    if (pub / "p.txt").exists():
        break
    time.sleep(1)
r = (pub / "p.txt").read_text()
print("cont obișnuit →", r)
assert "PermissionError" in r and "oprire: 0" not in r and website.is_running()
cere()
print("✔ un cont obișnuit nu citește cheia și nu poate opri serverul web")

# serverul web oprit cu forța: paza îl ridică singură
def omoara():
    subprocess.run(["taskkill", "/f", "/im", "caddy.exe"], capture_output=True)
    for _ in range(20):
        if not website.is_running():
            return
        time.sleep(0.5)
    raise SystemExit("Caddy nu s-a oprit")


omoara()
t0 = time.time()
while time.time() - t0 < 100 and not website.is_running():
    time.sleep(2)
print("Windows singur:", f"repornit după {time.time() - t0:.0f} s" if website.is_running() else "nu l-a repornit în 100 s")
if website.is_running():
    omoara()
ceas = time.monotonic()


def paza(pasi):
    """Pașii pazei, cu ceasul dat înainte; între ei, cât îi trebuie lui Caddy ca să pornească."""
    global ceas
    facut = []
    for _ in range(pasi):
        ceas += accessguard.EVERY
        facut.append(accessguard.step(ceas))
        time.sleep(3 if facut[-1] else 0)
    return [x for x in facut if x]


assert paza(2) == [] and paza(1) == ["repornire"]
cere()
assert paza(20) == [] and accessguard._st["tries"] == 0
print("✔ oprit cu forța, serverul web e repornit de pază, apoi lăsat în pace")

# o versiune care nu pornește: revine singură la cea de dinainte
website.control("stop")
time.sleep(2)
website._run = (lambda real: lambda a, timeout=60: "v2.11.0" if a[1:] == ["version"] else real(a, timeout))(website._run)
website._ver["key"] = None
website.control("start")
cere()
real = website._unpack
website._unpack = lambda d, to: Path(to).write_bytes(Path(os.environ["SystemRoot"], "System32", "where.exe").read_bytes())
website._run = (lambda prev: lambda a, timeout=60: "" if "validate" in a else prev(a, timeout))(website._run)
try:
    website.upgrade_caddy("proba", wait=True)
    raise SystemExit("o versiune stricată nu a fost observată")
except website.SiteError as e:
    print("versiune stricată →", e)
    assert "Am revenit" in str(e)
cere()
print("✔ versiunea stricată a fost dată la o parte și serverul web merge")

# nu mai pornește deloc: panoul renunță la adresa publică și revine pe portul lui, ca să poți intra
omoara()
website.caddy_exe().write_bytes(Path(os.environ["SystemRoot"], "System32", "where.exe").read_bytes())
repornit = []
runtime.request_restart = lambda *a, **k: repornit.append(k)
f = paza(120)
print(f)
assert f == ["repornire"] * accessguard.GIVE_UP + ["revenire"] and repornit == [{"full": True}]
assert "public" not in CONFIG and CONFIG["host"] == "0.0.0.0" and CONFIG["port"] == 8443 and not deschis(8443)
print("✔ serverul web stricat: panoul revine pe portul 8443, liber pentru el")
