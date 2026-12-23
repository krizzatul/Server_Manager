"""Probă reală, pe un Windows de unică folosință (GitHub Actions), a pregătirii pentru managerul ARK: descarcă și instalează
componentele, schimbă drepturile, creează regulile și sarcina, pornește un manager de probă și verifică totul.

Modifică Windows-ul pe care rulează: refuză să pornească în altă parte decât în GitHub Actions."""
import ctypes
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

if os.environ.get("GITHUB_ACTIONS") != "true" or sys.platform != "win32":
    sys.exit("Doar în GitHub Actions, pe Windows.")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import ark, arksetup as a  # noqa: E402
from app.winops import ps  # noqa: E402

D = Path(r"D:\ESRV ARK proba\Manager") if Path("D:\\").exists() else Path(r"C:\ESRV ARK proba\Manager")
GAME = D.parent / "Servere" / "island"


def sh(*x):
    return subprocess.run(x, capture_output=True, text=True).stdout


(D / "src").mkdir(parents=True)
(D / "data" / "logs").mkdir(parents=True)
(GAME / "ShooterGame" / "Binaries" / "Win64").mkdir(parents=True)
(GAME / "ShooterGame" / "Binaries" / "Win64" / "ArkAscendedServer.exe").write_text("x")
(D / "package.json").write_text("{}")
(D / "src" / "index.js").write_text(
    "require('http').createServer((q,r)=>r.end(JSON.stringify({user:require('child_process').execSync('whoami /user /fo csv /nh').toString(),node:process.version,service:process.argv.includes('--service')}))).listen(3737)")
(D / "service.bat").write_text('@echo off\r\ncd /d "%~dp0"\r\nif not "%~1"=="" set "PATH=%~1;%PATH%"\r\nnode src\\index.js --service >> data\\logs\\manager.log 2>&1\r\n')
(D / "data" / "config.json").write_text(json.dumps({"panel": {"port": 3737}, "steamcmdDir": str(D.parent / "steamcmd"),
    "servers": [{"id": "a1b2", "name": "The Island", "port": 7801, "installDir": str(GAME), "schedule": {"autoStart": True}}]}))
subprocess.run(["icacls", str(D.parent), "/grant", "*S-1-5-11:(OI)(CI)M", "/Q"], check=True)
ark.find_dir = lambda: str(D)
ps(f"Get-Item Cert:\\LocalMachine\\Root\\{a.AMAZON_SHA1} -ErrorAction SilentlyContinue | Remove-Item")

print("înainte:", json.dumps(a.check(True), ensure_ascii=False, indent=1))
assert {i["id"] for i in a.check(True)["items"] if not i["ok"]} >= {"acl", "task", "cert"}
print("node", a.install_node(), a.node())
for k in ("vc14", "vc12"):
    a.install_vc(k)
    print(k, a._present(k))
# întâi ca pe un server unde DXSETUP refuză (BLADE, codul -9): fișierele, scoase direct din pachet, trebuie să se încarce
if not a._present("directx"):
    real = a._exec
    a._exec = lambda args, what, *t: (_ for _ in ()).throw(a.SetupError("DirectX: probă")) if str(args[0]).endswith("DXSETUP.exe") else real(args, what, *t)
    print("directx fără DXSETUP:", a.install_directx())
    a._exec = real
    assert a._present("directx")
    for names in a.DX_CABS.values():
        for n in names:
            ctypes.WinDLL(str(a.SYS32 / n))
            who = ps("[string](Get-AuthenticodeSignature $env:SM_F).Status", {"F": str(a.SYS32 / n)})
            print(n, "se încarcă; semnătura:", who)
print("directx", repr(a.install_directx()), a._present("directx"))
a._state["running"] = True
a._run(D, "proba", True)
print(json.dumps(a.state(), ensure_ascii=False, indent=1))
c = a.check(True)
print("după:", json.dumps(c, ensure_ascii=False, indent=1))
assert a.state()["done"] and not a.state()["error"]
assert c["ready"] and c["listening"] and c["panel_rule"] and not c["closed"], "ceva a rămas nefăcut"
r = json.loads(urllib.request.urlopen("http://127.0.0.1:3737/", timeout=10).read())
print(r)
assert "S-1-5-18" in r["user"] and r["service"]
print(sh("icacls", str(D)), sh("icacls", str(D / "data")), sh("icacls", str(D / "data" / "config.json")), sh("icacls", str(GAME)))
rule = ps("$r = Get-NetFirewallRule -Name ArkManager-Panel; @{ a = [string]($r | Get-NetFirewallAddressFilter).RemoteAddress } | ConvertTo-Json -Compress")
assert rule["a"] == "LocalSubnet", rule
assert not a.WORK.exists()
a._state["running"] = True
a._run(D, "proba", False)                                 # a doua rulare nu mai are nimic de făcut
assert a.state()["done"], a.state()
print("OK")
