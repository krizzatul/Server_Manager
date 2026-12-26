"""Comenzi Windows din panou: o listă fixă de comenzi care doar citesc informații.

Panoul rulează ca SYSTEM și e accesibil din internet, deci nu primește comenzi scrise liber: browserul trimite doar numele
unei comenzi din listă și, la testele de rețea, o adresă verificată. Fiecare rulare intră în jurnalul de audit.
Nu adăuga aici comenzi care schimbă ceva sau care pot afișa parole (linii de comandă ale proceselor, variabile de mediu).
"""
import os
import re
import subprocess
import threading
import time

from .config import IS_WINDOWS

MAX_OUT = 400_000
_TARGET = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.:-]{0,251}[A-Za-z0-9])?")      # nume sau IP; nu poate începe cu „-” sau „/”
_slots = threading.BoundedSemaphore(3)


class CommandError(Exception):
    pass


# id: (grup, comanda, ce arată, secunde). „{adresa}” se completează de utilizator.
LIST = {
    "plan": ("Energie", "powercfg /getactivescheme", "Planul de alimentare folosit acum", 20),
    "planuri": ("Energie", "powercfg /list", "Toate planurile de alimentare", 20),
    "treaz": ("Energie", "powercfg /requests", "Programele care țin serverul treaz", 20),
    "stari": ("Energie", "powercfg /availablesleepstates", "Stările de repaus pe care le știe serverul", 20),
    "sistem": ("Sistem", "systeminfo", "Versiunea Windows, ultima pornire, memoria, actualizările", 90),
    "sesiuni": ("Sistem", "quser", "Cine e conectat acum la Windows", 20),
    "ora": ("Sistem", "w32tm /query /status", "Sincronizarea ceasului", 20),
    "drivere": ("Sistem", "driverquery", "Driverele instalate", 60),
    "servicii": ("Sistem", "tasklist /svc", "Procesele și serviciile din fiecare", 60),
    "imagine": ("Sistem", "dism /online /cleanup-image /checkhealth /english", "Dacă fișierele Windows sunt marcate ca deteriorate", 180),
    "pornire": ("Sistem", "bcdedit /enum", "Configurația de pornire a Windows", 20),
    "trim": ("Discuri", "fsutil behavior query DisableDeleteNotify", "TRIM pentru SSD-uri (0 = pornit)", 20),
    "volume": ("Discuri", "mountvol", "Volumele și literele lor", 20),
    "umbre": ("Discuri", "vssadmin list shadowstorage", "Spațiul folosit de copiile de umbră", 60),
    "fisiere": ("Discuri", "openfiles /query", "Fișierele deschise prin rețea", 60),
    "ip": ("Rețea", "ipconfig /all", "Adresele IP, DNS și plăcile de rețea", 30),
    "conexiuni": ("Rețea", "netstat -ano", "Conexiunile și porturile deschise", 60),
    "rute": ("Rețea", "route print", "Tabela de rute", 20),
    "arp": ("Rețea", "arp -a", "Dispozitivele văzute în rețeaua locală", 20),
    "dnscache": ("Rețea", "ipconfig /displaydns", "Numele DNS ținute minte", 30),
    "ping": ("Rețea", "ping -n 4 {adresa}", "Răspunde o adresă?", 40),
    "nslookup": ("Rețea", "nslookup {adresa}", "Ce IP are un nume", 30),
    "tracert": ("Rețea", "tracert -d -w 1000 -h 20 {adresa}", "Drumul până la o adresă (poate dura un minut)", 90),
    "gpu": ("Placă video", "nvidia-smi", "Starea plăcii video", 30),
    "gpu_detalii": ("Placă video", "nvidia-smi -q -d TEMPERATURE,POWER,CLOCK,PERFORMANCE", "Temperaturi, consum, frecvențe, limitări", 30),
}


def listing() -> list:
    return [{"id": k, "group": g, "cmd": c, "about": a, "target": "{adresa}" in c} for k, (g, c, a, _t) in LIST.items()]


def _argv(cid: str, target: str) -> tuple[list, str]:
    """Comanda ca listă de argumente, cu calea completă a programului: nu trece prin cmd.exe și nu depinde de PATH."""
    cmd = LIST[cid][1]
    if "{adresa}" in cmd:
        target = target.strip()
        if not _TARGET.fullmatch(target):
            raise CommandError("Scrie un nume sau o adresă IP (ex: www.esurvey.ro sau 192.168.50.1).")
        cmd = cmd.replace("{adresa}", target)
    exe, *args = cmd.split(" ")
    if exe == "nvidia-smi":
        from . import gpu
        path = gpu._smi_path()
        if not path:
            raise CommandError("nvidia-smi nu e instalat pe server.")
    else:
        path = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", exe + ".exe")
    return [path, *args], cmd


def run(cid: str, target: str = "") -> dict:
    if cid not in LIST:
        raise CommandError("Comanda nu e în listă.")
    argv, shown = _argv(cid, target)
    if not IS_WINDOWS:
        raise CommandError("Comenzile sunt disponibile doar pe Windows.")
    if not _slots.acquire(blocking=False):
        raise CommandError("Rulează deja trei comenzi. Așteaptă să se termine una.")
    t = time.time()
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=LIST[cid][3],
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out, code = r.stdout, r.returncode
    except subprocess.TimeoutExpired as e:
        out, code = (e.stdout or b""), None
    except OSError as e:
        raise CommandError(f"Comanda nu a pornit: {e}") from None
    finally:
        _slots.release()
    text = out.decode("oem", errors="replace").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    cut = len(text) > MAX_OUT
    return {"cmd": shown, "out": text[:MAX_OUT], "cut": cut, "code": code, "sec": round(time.time() - t, 1)}
