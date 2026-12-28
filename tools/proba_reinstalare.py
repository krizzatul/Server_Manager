"""Proba „Windows reinstalat”, cu date inventate, pe două calculatoare Windows din GitHub Actions (tools/proba_reinstalare.ps1):

    cont    înainte de instalare: un cont cu 2FA
    vechi   setări, secrete, site, ARK Manager, apoi copia și kitul, puse în C:\\proba
    iar     după a doua rulare a lui instalare.ps1, totul a rămas
    nou     pe al doilea calculator, după REINSTALARE.cmd: conturi, 2FA, secrete, site, ARK, pașii rămași
Rulează cu panoul instalat în C:\\ServerManager și vorbește cu el prin HTTPS.
"""
import http.cookiejar
import json
import os
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

if os.environ.get("GITHUB_ACTIONS") != "true" or sys.platform != "win32":
    sys.exit("Doar în GitHub Actions, pe Windows.")
SM = Path("C:\\ServerManager")
sys.path.insert(0, str(SM))
os.chdir(SM)
import pyotp  # noqa: E402

PASS, COPII, SECRET = "Parola-Test-12345", os.environ["SM_PAROLA_COPIEI"], "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
DEST, ARK = Path("C:\\Copii Ștefan"), Path("C:\\ESRV ARK\\Manager")
ctx = ssl.create_default_context()
ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE


def ok(cond, text):
    print(("✔ " if cond else "✘ ") + text, flush=True)
    if not cond:
        raise SystemExit(1)


class Client:
    def __init__(self):
        self.o = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def __call__(self, path, body=None):
        r = urllib.request.Request("https://127.0.0.1:8443" + path, None if body is None else json.dumps(body).encode(), {"X-SM-Request": "1", "Content-Type": "application/json"})
        try:
            with self.o.open(r, timeout=300) as x:
                return json.loads(x.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{path}: {e.code} {e.read().decode()}") from None


def login():
    time.sleep(31 - time.time() % 30)                    # un cod 2FA nu poate fi folosit de două ori
    c = Client()
    c("/api/login", {"username": "igm", "password": PASS, "code": pyotp.TOTP(SECRET).now()})
    c("/api/confirm", {"password": PASS})                # acțiunile critice cer parola încă o dată
    return c


def disk(name):
    return (SM / "data" / name).read_text(encoding="utf-8-sig")


def cont():
    from app.auth import set_user
    from app.config import CONFIG, save_config
    CONFIG["ui"] = {"title": "Serverul Ștefan Țăranu", "wallpaper": "albastru", "widgets": True}
    CONFIG["hub"] = {"token": "ghp_TOKENPROBA"}
    save_config(CONFIG)
    set_user("igm", PASS, SECRET)


def vechi():
    c = login()
    for n, t in {"src/index.js": "// manager", "package.json": "{}", "service.bat": "rem", "data/config.json": json.dumps({"panel": {"port": 65000}, "servers": [{"id": "a1", "name": "Insula"}]})}.items():
        (ARK / n).parent.mkdir(parents=True, exist_ok=True)
        (ARK / n).write_text(t, encoding="utf-8")
    c("/api/ark/dir", {"dir": str(ARK)})
    (SM / "site" / "www" / "index.html").write_text("<h1>Pagina modificată pe server</h1>", encoding="utf-8")
    code = pyotp.TOTP(SECRET)
    time.sleep(31 - time.time() % 30)
    c("/api/safecopy", {"dest": str(DEST), "passphrase": COPII, "enabled": True, "keep": 5, "code": code.now()})
    r = c("/api/safecopy/run", {})
    print(json.dumps(r, ensure_ascii=False))
    ok(r["status"] == "ok" and r["ark"] and r["site"] and not r["note"], "copia cu site, ARK și inventarul Windows, plus kitul")
    info = c("/api/safecopy/inspect", {"name": r["file"]})["windows"]
    ms = info.pop("ms")
    print("milisecunde:", ms, "roluri:", info["features"])
    ok(sum(ms.values()) < 45000 and info["features"], "inventarul se citește repede, cu tot cu roluri")
    print(json.dumps({k: v if not isinstance(v, list) else [len(v), v[:3]] for k, v in info.items()}, ensure_ascii=False, indent=1))
    ok(info["computer"] and info["machine"] and info["net"] and info["users"] and info["programs"] and info["tasks"] and info["volumes"], "inventarul e plin")
    ok(any(s["name"] == "ProbaLucrari" and s["access"] for s in info["shares"]), "partajările")
    ok(any(x["name"] == "Proba Plotter" and "9100" in x["port"] for x in info["rules"]), "regulile de firewall, cu portul")
    acl = subprocess.run(["icacls", str(DEST / "Reinstalare")], capture_output=True, text=True).stdout
    ok("BUILTIN\\Users" not in acl and "Authenticated" not in acl, "kitul e închis pentru conturile obișnuite")
    print((DEST / "Reinstalare" / "CITESTE-MA.txt").read_text(encoding="utf-8-sig"))
    rows = c("/api/reinstall")["rows"]
    print(json.dumps(rows, ensure_ascii=False, indent=1))
    lv = {x["key"]: x["level"] for x in rows}
    ok(lv["kit"] == lv["ark"] == lv["site"] == "ok" and lv["panou"] == "bad", "verificarea vede kitul și că aici copiile sunt pe discul Windows-ului")
    ok("ghp_TOKENPROBA" not in disk("config.json") and SECRET not in disk("users.json"), "secretele sunt criptate pe disc")
    shutil.copytree(DEST, "C:\\proba")


def iar():
    c = login()
    ok(json.loads(disk("config.json"))["ui"]["title"] == "Serverul Ștefan Țăranu", "diacriticele din setări")
    ok(c("/api/safecopy")["has_passphrase"], "parola copiilor")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-NetFirewallRule -Name ServerManager-Panel | Get-NetFirewallAddressFilter).RemoteAddress -join ','"], capture_output=True, text=True).stdout
    ok("203.0.113.9" in r and "LocalSubnet" in r, "adresele permise: " + r.strip())


def nou():
    from app import secretbox
    c = login()
    ok(True, "autentificarea cu parola și codul 2FA de pe serverul vechi")
    conf = json.loads(disk("config.json"))
    ok(conf["ui"]["title"] == "Serverul Ștefan Țăranu" and secretbox.reveal(conf["hub"]["token"]) == "ghp_TOKENPROBA", "setările și tokenul GitHub, criptat cu cheia de aici")
    ok("modificată" in (SM / "site" / "www" / "index.html").read_text(encoding="utf-8"), "site-ul firmei")
    a = c("/api/reinstall")["after"]
    print(json.dumps(a, ensure_ascii=False, indent=1))
    ok(a and "ark" in {x["key"] for x in a["rows"]}, "lista pașilor rămași")
    miss = {g["title"]: [i["name"] for i in g["items"]] for g in a["missing"]}
    ok("ProbaLucrari" in miss["Partajări"] and "Proba Plotter" in miss["Reguli de firewall"], "ce era pe Windows-ul vechi și lipsește aici")
    ok(not ARK.exists(), "ARK Manager nu există încă")
    src = next(Path("C:\\Backup Server Manager").glob("setari_*.smsafe"))
    DEST.mkdir(exist_ok=True)
    shutil.copy(src, DEST)
    time.sleep(31 - time.time() % 30)
    r = c("/api/safecopy/restore", {"name": src.name, "ark": True, "code": pyotp.TOTP(SECRET).now()})
    ok(r["ark"] and (ARK / "src" / "index.js").exists() and not (ARK / "data").exists(), "programul ARK Manager, pus la loc din copia panoului")
    from arkbak_proba import PW, arkbak
    bak = Path("C:\\Copii ARK")
    bak.mkdir()
    (bak / "ark-manager_1.arkbak").write_bytes(arkbak({"config.json": json.dumps({"panel": {"port": 65000}, "servers": [{"id": "a1", "name": "Insula"}]}).encode()}))
    ok(c("/api/ark/setup?force=1")["nodata"], "fereastra ARK cere copia .arkbak")
    (ARK / "data").mkdir()                     # dosarul a rămas pe alt disc, dar parolele sunt criptate de Windows-ul vechi
    (ARK / "data" / "config.json").write_text(json.dumps({"panel": {"port": 65000}, "servers": [], "secretKeys": {"0a1b2c3d": "dpapi:" + "QUJD" * 60}}), encoding="utf-8")
    r = c("/api/ark/setup?force=1")
    ok(r["nodata"] and "altui Windows" in r["error"], "datele criptate de alt Windows sunt recunoscute")
    time.sleep(31 - time.time() % 30)
    r = c("/api/ark/restore", {"dir": str(bak), "name": "ark-manager_1.arkbak", "password": PW, "code": pyotp.TOTP(SECRET).now()})
    ok(r["servers"] == 1 and not c("/api/ark/setup?force=1").get("nodata"), "conturile și setările ARK, din copia .arkbak")
    acl = subprocess.run(["icacls", str(ARK / "data")], capture_output=True, text=True).stdout
    ok("BUILTIN\\Users" not in acl, "datele ARK sunt închise pentru conturile obișnuite")
    r = c("/api/safecopy/run", {})
    ok(r["status"] == "ok", "copiile merg mai departe pe Windows-ul nou")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    {"cont": cont, "vechi": vechi, "iar": iar, "nou": nou}[sys.argv[1]]()
