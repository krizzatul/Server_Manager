import subprocess, sys, os, traceback, shutil
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import arksetup as a
W = Path(os.environ["SystemRoot"])
print("cont", subprocess.run("whoami", capture_output=True, text=True).stdout.strip(), "TEMP", os.environ.get("TEMP"))
print("inainte", {f: (a.SYS32 / f).exists() for f in a.FILES["directx"]})
for l in (W / "Logs" / "DirectX.log", W / "Logs" / "DXError.log", W / "DirectX.log", W / "DXError.log"):
    if l.exists(): l.unlink()
try:
    a.install_directx(); print("INSTALAT")
except Exception:
    traceback.print_exc(file=sys.stdout)
print("dupa", {f: (a.SYS32 / f).exists() for f in a.FILES["directx"]})
for l in (W / "Logs" / "DXError.log", W / "Logs" / "DirectX.log", W / "DXError.log", W / "DirectX.log"):
    if l.exists():
        t = l.read_text(encoding="utf-8", errors="replace").splitlines(); print("=====", l, len(t)); print("\n".join(t[-60:]))
out = a.WORK / "directx"
for c in sorted(out.glob("*x64.cab")):
    if any(k in c.name.lower() for k in ("xinput", "x3daudio", "xaudio")):
        print(c.name, subprocess.run([str(a.SYS32 / "expand.exe"), "-D", str(c)], capture_output=True, text=True).stdout.split("\n")[3:9])
from app.winops import ps
print(ps("@(Get-ChildItem $env:SM_D -Filter *.cab | Where-Object Name -match 'x64' | Where-Object Name -match 'xinput|audio' | ForEach-Object { $s = Get-AuthenticodeSignature $_.FullName; \"$($_.Name) $($s.Status) $($s.SignerCertificate.Subject)\" }) | ConvertTo-Json", {"D": str(out)}))
