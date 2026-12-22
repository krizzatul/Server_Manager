"""Supraveghetorul panoului: pornește `python -m app.main` și îl repornește dacă procesul cade.

Sarcina Windows „ServerManager” rulează acest modul. Dacă panoul se oprește neașteptat (de exemplu o eroare
gravă într-o bibliotecă), e pornit din nou în câteva secunde, iar ultimele mesaje se păstrează în data\\crash.log.
"""
import os
import subprocess
import sys
import time
from collections import deque
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LOG = BASE / "data" / "crash.log"


def log(text: str):
    LOG.parent.mkdir(exist_ok=True)
    if LOG.exists() and LOG.stat().st_size > 2_000_000:
        LOG.replace(LOG.with_suffix(".log.1"))
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(text if text.endswith("\n") else text + "\n")


def _kill_with_me(proc):
    """Windows: legăm panoul de supraveghetor printr-un Job Object, ca la oprirea sarcinii să se oprească și el
    (altfel ar rămâne un proces orfan care ține portul ocupat)."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

    class BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class EXTENDED(ctypes.Structure):
        _fields_ = [("Basic", BASIC), ("Io", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.OpenProcess.restype = wintypes.HANDLE
    job = k32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = EXTENDED()
    info.Basic.LimitFlags = 0x2000   # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))   # 9 = ExtendedLimitInformation
    h = k32.OpenProcess(0x0001 | 0x0100, False, proc.pid)   # PROCESS_TERMINATE | PROCESS_SET_QUOTA
    if h:
        k32.AssignProcessToJobObject(job, h)
        k32.CloseHandle(h)
    return job   # ținem handle-ul deschis cât trăiește supraveghetorul


def main():
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    fast_crashes = deque(maxlen=5)
    jobs = []
    while True:
        started = time.time()
        env = dict(os.environ, SM_SUPERVISED="1")
        p = subprocess.Popen([sys.executable, "-m", "app.main"], cwd=str(BASE), stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, creationflags=flags, env=env)
        try:
            jobs.append(_kill_with_me(p))     # referința rămâne cât trăiește procesul
        except Exception:
            pass
        tail = deque(maxlen=60)
        for raw in p.stdout:
            tail.append(raw.decode("utf-8", "replace").rstrip())
        code = p.wait()
        jobs.clear()
        if code == 0:
            return   # oprire normală
        if code == 3:
            time.sleep(1)
            continue  # repornire cerută de panou (ex: schimbarea adresei publice), nu e o cădere
        ran = time.time() - started
        log(f"===== {datetime.now():%Y-%m-%d %H:%M:%S} — panoul s-a oprit neașteptat (cod {code}) după {ran:.0f} s; îl repornesc =====")
        log("\n".join(tail))
        fast_crashes.append(time.time())
        # dacă pică imediat de mai multe ori la rând, așteptăm mai mult (să nu ardem procesorul)
        wait = 60 if len(fast_crashes) == 5 and fast_crashes[-1] - fast_crashes[0] < 120 else 3
        time.sleep(wait)


if __name__ == "__main__":
    main()
