"""Testarea memoriei RAM.

1. Testul rapid (cu serverul pornit) rulează într-un proces separat: ocupă o parte din memoria LIBERĂ, în blocuri de
   256 MB, scrie în ea mai multe modele de biți (zerouri, unu-uri, 0x55/0xAA alternante, un contor, date aleatoare)
   și citește înapoi ca să verifice că s-au păstrat. Lasă întotdeauna liberă o rezervă pentru Windows și ARK, ca să
   nu împingă nimic în fișierul de paginare. Testează doar memoria liberă: cea folosită de Windows și programe nu
   poate fi atinsă cât timp serverul rulează.
2. Erorile corectate de ECC: memoria serverelor corectează singură erorile de un bit, dar Windows le scrie în jurnal
   (WHEA-Logger). Câteva pe lună pot fi normale; dacă cresc, un modul se strică.
3. Testul complet: Windows Memory Diagnostic, la următoarea repornire (fără Windows pornit, testează toată memoria).
   Rezultatul apare în jurnalul de sistem după pornire.
"""
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime

import psutil

from .config import BASE_DIR, DATA_DIR, IS_WINDOWS, read_json, write_json

HISTORY = DATA_DIR / "memtest_history.json"
PROGRESS = DATA_DIR / "memtest_progress.json"
BLOCK = 256 * 1024 * 1024
MIN_RESERVE = 8 * 1024 ** 3        # rămân libere cel puțin 8 GB…
RESERVE_PCT = 0.10                 # …sau 10% din memoria totală, care e mai mult

_lock = threading.Lock()
_proc = {"p": None, "started": None, "gb": 0, "passes": 0, "user": ""}


class MemTestError(Exception):
    pass


def limits() -> dict:
    vm = psutil.virtual_memory()
    reserve = max(MIN_RESERVE, int(vm.total * RESERVE_PCT))
    max_bytes = max(0, vm.available - reserve)
    return {"total": vm.total, "available": vm.available, "reserve": reserve, "max_gb": int(max_bytes // 1024 ** 3)}


# ----------------------------------------------------------------- test rapid
def start(gb: int, passes: int, user: str) -> dict:
    with _lock:
        if _proc["p"] and _proc["p"].poll() is None:
            raise MemTestError("Un test rulează deja.")
        lim = limits()
        gb, passes = int(gb), max(1, min(int(passes), 10))
        if gb < 1:
            raise MemTestError("Alege cel puțin 1 GB.")
        if gb > lim["max_gb"]:
            raise MemTestError(f"Poți testa cel mult {lim['max_gb']} GB acum (memoria liberă minus rezerva de {lim['reserve'] // 1024 ** 3} GB pentru Windows și programe).")
        write_json(PROGRESS, {"state": "pornire", "gb": gb, "passes": passes})
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        _proc.update(p=subprocess.Popen([sys.executable, "-m", "app.memtest", str(gb), str(passes), str(PROGRESS)],
                                        cwd=str(BASE_DIR), creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
                     started=time.time(), gb=gb, passes=passes, user=user)
    threading.Thread(target=_watch, daemon=True).start()
    from .auth import audit
    audit(user, "test memorie pornit", f"{gb} GB, {passes} treceri")
    return status()


def _watch():
    p = _proc["p"]
    p.wait()
    prog = read_json(PROGRESS, {})
    res = {"time": datetime.now().isoformat(timespec="seconds"), "kind": "rapid", "gb": _proc["gb"], "passes": _proc["passes"],
           "duration": round(time.time() - (_proc["started"] or time.time())), "errors": prog.get("errors", 0),
           "first_errors": prog.get("first_errors", [])[:10], "user": _proc["user"],
           "result": "", "detail": prog.get("detail", "")}
    st = prog.get("state")
    res["result"] = ("probleme" if prog.get("errors") else "ok") if st == "gata" else "eroare" if st == "eroare" else "oprit"
    h = read_json(HISTORY, [])
    h.insert(0, res)
    write_json(HISTORY, h[:50])
    if res["result"] == "probleme":
        try:
            from . import alerts
            alerts.notify("idrac_health", f"Testul de memorie a găsit {res['errors']} erori",
                          "Rulează testul complet la repornire și verifică modulele în Hardware (iDRAC).", "crit")
        except Exception:
            pass


def stop(user: str):
    with _lock:
        p = _proc["p"]
        if not p or p.poll() is not None:
            raise MemTestError("Nu rulează niciun test.")
        prog = read_json(PROGRESS, {})
        prog["state"] = "oprit"
        write_json(PROGRESS, prog)
        p.terminate()
    from .auth import audit
    audit(user, "test memorie oprit", "")


def status() -> dict:
    running = bool(_proc["p"] and _proc["p"].poll() is None)
    return {"running": running, "progress": read_json(PROGRESS, {}) if running else None, "limits": limits(),
            "history": read_json(HISTORY, [])[:20]}


# ----------------------------------------------------------------- erori ECC și testul complet
_EV_SCRIPT = r"""
$since = (Get-Date).AddDays(-[int]$env:SM_DAYS)
$whea = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-WHEA-Logger'; StartTime = $since } -ErrorAction SilentlyContinue |
  Select-Object -First 300 | ForEach-Object { [pscustomobject]@{ time = $_.TimeCreated.ToString('s'); id = $_.Id; level = $_.LevelDisplayName; msg = ((($_.Message -split "`n") | Select-Object -First 6 | ForEach-Object { $_.Trim() }) -join ' ') } })
$md = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-MemoryDiagnostics-Results' } -MaxEvents 10 -ErrorAction SilentlyContinue |
  ForEach-Object { [pscustomobject]@{ time = $_.TimeCreated.ToString('s'); id = $_.Id; msg = ($_.Message -split "`n")[0] } })
$bs = (bcdedit /enum '{bootmgr}' 2>$null | Select-String 'bootsequence') -join ' '
[pscustomobject]@{ whea = $whea; diag = $md; scheduled = [bool]($bs -match 'memdiag|b2721d73') } | ConvertTo-Json -Depth 4 -Compress
"""


def ecc_and_diag(days: int = 30) -> dict:
    if not IS_WINDOWS:
        return {"whea": [], "diag": [], "scheduled": False, "dimms": [], "windows": False}
    from .winops import _as_list, ps
    d = ps(_EV_SCRIPT, {"DAYS": max(1, min(int(days), 365))}, timeout=120) or {}
    whea = _as_list(d.get("whea"))
    mem = [w for w in whea if w.get("id") in (19, 47, 46, 18, 20) and ("mem" in (w.get("msg") or "").lower() or w.get("id") == 47)]
    out = {"whea": whea, "memory_events": mem, "diag": _as_list(d.get("diag")), "scheduled": bool(d.get("scheduled")),
           "windows": True, "dimms": []}
    # starea fiecărui modul, din iDRAC (dacă e configurat)
    try:
        from . import idrac
        if idrac.cfg()["enabled"]:
            out["dimms"] = idrac.memory()
    except Exception as e:
        out["dimms_error"] = str(e)
    return out


def schedule_full(user: str):
    """Windows Memory Diagnostic pornește la următoarea repornire (o singură dată)."""
    if not IS_WINDOWS:
        raise MemTestError("Funcționează doar pe Windows.")
    from .winops import ps
    ps("bcdedit /bootsequence '{memdiag}' /addfirst | Out-Null; if ($LASTEXITCODE -ne 0) { throw 'bcdedit a eșuat' }", timeout=60)
    from .auth import audit
    audit(user, "test complet de memorie programat", "la următoarea repornire")


def cancel_full(user: str):
    if not IS_WINDOWS:
        raise MemTestError("Funcționează doar pe Windows.")
    from .winops import ps
    ps("bcdedit /deletevalue '{bootmgr}' bootsequence | Out-Null", timeout=60)
    from .auth import audit
    audit(user, "test complet de memorie anulat", "")


# ----------------------------------------------------------------- procesul de test (python -m app.memtest GB TRECERI FIȘIER)
def _worker(gb: int, passes: int, progress_path: str):
    from pathlib import Path
    prog_file = Path(progress_path)
    errors, first = 0, []
    t0 = time.time()

    def save(**kw):
        cur = {}
        try:
            cur = json.loads(prog_file.read_text(encoding="utf-8"))
        except Exception:
            pass
        if cur.get("state") == "oprit":
            raise SystemExit(0)
        cur.update(kw, errors=errors, first_errors=first, elapsed=round(time.time() - t0))
        tmp = prog_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(cur), encoding="utf-8")
        os.replace(tmp, prog_file)

    MB = 1024 * 1024
    counter = b"".join(i.to_bytes(4, "little") for i in range(MB // 4))       # 1 MB: 0,1,2,3… pe 32 de biți
    rnd = os.urandom(MB)
    patterns = [("zerouri", b"\x00" * MB), ("unu-uri", b"\xff" * MB), ("0x55", b"\x55" * MB), ("0xAA", b"\xaa" * MB),
                ("contor", counter), ("aleator", rnd)]
    nblocks = max(1, (gb * 1024 ** 3) // BLOCK)
    try:
        save(state="alocare", step=f"Ocup {gb} GB de memorie…", pct=0)
        blocks = []
        for i in range(nblocks):
            blocks.append(bytearray(BLOCK))
            if i % 8 == 0:
                save(step=f"Ocup memoria: {(i + 1) * BLOCK // 1024 ** 3} din {gb} GB", pct=0)
        total_steps = passes * len(patterns) * nblocks * 2
        done = 0
        reps = BLOCK // MB
        for ps_ in range(1, passes + 1):
            for name, pat in patterns:
                full = pat * reps
                for bi, b in enumerate(blocks):            # scriere
                    b[:] = full
                    done += 1
                    if bi % 16 == 0:
                        save(state="test", step=f"Trecerea {ps_}/{passes} · model {name} · scriere", pct=round(done * 100 / total_steps, 1))
                for bi, b in enumerate(blocks):            # citire și verificare
                    if b != full:
                        mv = memoryview(b)
                        for off in range(0, BLOCK, MB):
                            if mv[off:off + MB] != pat:
                                errors += 1
                                if len(first) < 20:
                                    first.append({"pass": ps_, "pattern": name, "block": bi, "offset_mb": off // MB})
                    done += 1
                    if bi % 16 == 0:
                        save(state="test", step=f"Trecerea {ps_}/{passes} · model {name} · verificare", pct=round(done * 100 / total_steps, 1))
        save(state="gata", step="Gata.", pct=100)
    except MemoryError:
        save(state="eroare", detail="Windows nu a putut aloca memoria cerută (a fost folosită între timp de alte programe). Încearcă cu mai puțini GB.")
    except SystemExit:
        raise
    except Exception as e:
        save(state="eroare", detail=str(e)[:300])


if __name__ == "__main__":
    _worker(int(sys.argv[1]), int(sys.argv[2]), sys.argv[3])
