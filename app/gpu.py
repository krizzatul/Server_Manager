"""Placa video NVIDIA (ex. Tesla T4): starea citită cu nvidia-smi la 5 secunde, procesele care o folosesc,
motivele pentru care își reduce frecvența, istoric pentru grafic și pentru istoricul lung (perflog).

nvidia-smi vine cu driverul NVIDIA; în modul TCC (plăcile de calcul) Task Manager nu arată placa, așa că aceasta
e singura vedere asupra ei din panou.
"""
import ntpath
import os
import re
import shutil
import subprocess
import threading
import time
from collections import deque

from .config import IS_WINDOWS

FIELDS = ["index", "name", "uuid", "driver_version", "pci.bus_id", "vbios_version", "driver_model.current", "pstate",
          "temperature.gpu", "utilization.gpu", "utilization.memory", "memory.total", "memory.used", "power.draw",
          "power.limit", "enforced.power.limit", "clocks.sm", "clocks.max.sm", "clocks.mem", "clocks.max.mem", "fan.speed",
          "ecc.errors.uncorrected.volatile.total", "ecc.errors.corrected.volatile.total",
          "temperature.gpu.tlimit", "clocks_throttle_reasons.active"]
NUM = {"index", "temperature.gpu", "utilization.gpu", "utilization.memory", "memory.total", "memory.used", "power.draw",
       "power.limit", "enforced.power.limit", "clocks.sm", "clocks.max.sm", "clocks.mem", "clocks.max.mem", "fan.speed",
       "ecc.errors.uncorrected.volatile.total", "ecc.errors.corrected.volatile.total", "temperature.gpu.tlimit"}
# biții din „clocks_throttle_reasons.active” (în driverele noi: clocks_event_reasons)
REASONS = [(0x1, "idle", "în repaus (normal când nu lucrează)", False),
           (0x2, "app_clocks", "frecvență fixată de o aplicație", False),
           (0x4, "power_cap", "a atins limita de consum (normal la sarcină maximă)", False),
           (0x8, "hw_slowdown", "încetinire hardware (supraîncălzire sau problemă de alimentare)", True),
           (0x20, "sync_boost", "sincronizare cu alte plăci", False),
           (0x40, "sw_thermal", "încetinită din cauza temperaturii", True),
           (0x80, "hw_thermal", "încetinită hardware din cauza temperaturii", True),
           (0x100, "power_brake", "frână de alimentare (semnal de la sursa serverului)", True),
           (0x200, "display", "setarea ceasului de afișare", False)]

_state = {"available": None, "error": "", "gpus": [], "procs": [], "time": 0, "cuda": "", "smi": ""}
_hist = {}            # index → deque de (t, temp, util, mem_used, power, clock)
_minute = {}          # index → listă de eșantioane din minutul curent (pentru perflog)
_lock = threading.Lock()
_started = False
_fields = list(FIELDS)


def _smi_path() -> str:
    for p in (shutil.which("nvidia-smi"), r"C:\Windows\System32\nvidia-smi.exe",
              r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe"):
        if p and os.path.exists(p):
            return p
    return ""


def _run(args: list, timeout=15) -> str:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run([_state["smi"], *args], capture_output=True, timeout=timeout, creationflags=flags)
    out = (r.stdout or b"").decode("utf-8", "replace")
    if r.returncode != 0:
        raise RuntimeError(((r.stderr or b"").decode("utf-8", "replace") or out).strip()[:300])
    return out


def _num(v: str):
    v = v.strip()
    if not v or v.startswith("[") or v.upper() in ("N/A", "[N/A]"):
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _query() -> list:
    try:
        out = _run(["--query-gpu=" + ",".join(_fields), "--format=csv,noheader,nounits"])
    except RuntimeError as e:
        # un câmp necunoscut pentru driverul instalat: îl scoatem și reîncercăm (câmpurile s-au redenumit între versiuni)
        m = re.search(r'Field "([^"]+)" is not a valid field', str(e))
        if m and m.group(1) in _fields:
            _fields.remove(m.group(1))
            if m.group(1) == "clocks_throttle_reasons.active" and "clocks_event_reasons.active" not in _fields:
                _fields.append("clocks_event_reasons.active")
            return _query()
        raise
    gpus = []
    for line in out.strip().splitlines():
        vals = [x.strip() for x in line.split(",")]
        if len(vals) < len(_fields):
            continue
        g = {}
        for k, v in zip(_fields, vals):
            if k in NUM:
                g[k] = _num(v)
            elif k.endswith("reasons.active"):
                try:
                    g["reasons_mask"] = int(v, 16)
                except ValueError:
                    g["reasons_mask"] = None
            else:
                g[k] = None if v in ("[N/A]", "N/A") else v
        mask = g.get("reasons_mask") or 0
        g["reasons"] = [{"key": k, "text": t, "bad": b} for bit, k, t, b in REASONS if mask & bit]
        g["throttled"] = any(r["bad"] for r in g["reasons"])
        gpus.append(g)
    return gpus


def _procs() -> list:
    try:
        out = _run(["--query-compute-apps=gpu_uuid,pid,process_name,used_memory", "--format=csv,noheader,nounits"])
    except RuntimeError:
        return []
    res = []
    for line in out.strip().splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) >= 4 and p[1].isdigit():
            res.append({"gpu": p[0], "pid": int(p[1]), "name": ntpath.basename(p[2]) or p[2], "path": p[2], "mem": _num(p[3])})
    return res


def _cuda() -> str:
    try:
        m = re.search(r"CUDA Version:\s*([\d.]+)", _run([]))
        return m.group(1) if m else ""
    except Exception:
        return ""


def _loop():
    n = 0
    while True:
        try:
            if not _state["smi"]:
                _state["smi"] = _smi_path()
            if not _state["smi"]:
                _state.update(available=False, error="nvidia-smi nu e instalat (driverul NVIDIA lipsește sau nu există placă NVIDIA).")
                time.sleep(300)
                continue
            gpus = _query()
            procs = _procs() if n % 2 == 0 else _state["procs"]
            if n % 120 == 0 or not _state["cuda"]:
                _state["cuda"] = _cuda()
            now = time.time()
            with _lock:
                for g in gpus:
                    i = int(g["index"] or 0)
                    _hist.setdefault(i, deque(maxlen=720)).append(
                        (int(now), g.get("temperature.gpu"), g.get("utilization.gpu"), g.get("memory.used"), g.get("power.draw"), g.get("clocks.sm")))
                    _minute.setdefault(i, []).append(g)
                _state.update(available=True, error="", gpus=gpus, procs=procs, time=now)
            n += 1
        except Exception as e:  # noqa: BLE001
            _state.update(available=bool(_state["gpus"]), error=str(e)[:300])
        time.sleep(5)


def start():
    global _started
    if _started or not IS_WINDOWS:
        return
    _started = True
    threading.Thread(target=_loop, daemon=True, name="gpu").start()


def status() -> dict:
    with _lock:
        hist = {i: list(h) for i, h in _hist.items()}
    names = {}
    try:
        import psutil
        for p in _state["procs"]:
            try:
                names[p["pid"]] = psutil.Process(p["pid"]).username()
            except Exception:
                pass
    except Exception:
        pass
    procs = [{**p, "user": names.get(p["pid"], "")} for p in _state["procs"]]
    return {"available": _state["available"], "error": _state["error"], "time": _state["time"], "cuda": _state["cuda"],
            "gpus": _state["gpus"], "procs": procs, "hist": hist, "windows": IS_WINDOWS}


def summary(seconds: int = 180) -> list:
    """Pentru Monitor resurse: starea fiecărei plăci acum și încărcarea din ultimele minute (fără procese)."""
    if not _state["available"]:
        return []
    now = time.time()
    out = []
    with _lock:
        for g in _state["gpus"]:
            i = int(g.get("index") or 0)
            h = [x for x in _hist.get(i, []) if now - x[0] <= seconds]
            tot = g.get("memory.total") or 0
            out.append({"index": i, "name": g.get("name") or "", "util": g.get("utilization.gpu"),
                        "temp": g.get("temperature.gpu"), "power": g.get("power.draw"),
                        "mem_used": g.get("memory.used"), "mem_total": tot,
                        "mem_percent": round(100 * (g.get("memory.used") or 0) / tot, 1) if tot else None,
                        "hist_util": [x[2] for x in h],
                        "hist_mem": [round(100 * (x[3] or 0) / tot, 1) if tot else None for x in h]})
    return out


def hottest() -> tuple:
    """(temperatura celei mai calde plăci, momentul citirii), pentru reglarea ventilatoarelor."""
    with _lock:
        temps = [g["temperature.gpu"] for g in _state["gpus"] if g.get("temperature.gpu") is not None]
        return (max(temps) if temps else None), _state["time"] or 0


def minute_summary() -> dict:
    """Media ultimului minut, pentru istoricul lung (prima placă). Golește bufferul."""
    with _lock:
        s = _minute.get(0) or []
        _minute[0] = []
    if not s:
        return {}
    avg = lambda k: (lambda xs: sum(xs) / len(xs) if xs else None)([g[k] for g in s if g.get(k) is not None])
    mx = lambda k: max((g[k] for g in s if g.get(k) is not None), default=None)
    out = {"gu": avg("utilization.gpu"), "gt": mx("temperature.gpu"), "gw": avg("power.draw"), "gm": mx("memory.used")}
    return {k: v for k, v in out.items() if v is not None}
