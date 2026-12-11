"""Starea procesului: serverul web curent și cererea de repornire (folosite de Setări și de adresa publică)."""
import os
import threading

server = None
restart_requested = False
full_restart = False
# pornit de app.supervisor? atunci o repornire „completă” = ieșire cu codul 3, iar supraveghetorul pornește un proces nou
def _detect_supervised() -> bool:
    if os.environ.get("SM_SUPERVISED") == "1":
        return True
    try:   # supraveghetor mai vechi (fără variabila de mediu): ne uităm la procesul părinte
        import psutil
        par = psutil.Process().parent()
        for _ in range(2):          # pe Windows, între ele poate fi lansatorul python.exe din .venv
            if par is None:
                break
            if "app.supervisor" in " ".join(par.cmdline()):
                return True
            par = par.parent()
    except Exception:
        pass
    return False


supervised = _detect_supervised()


def _dump_threads(title: str):
    """Scrie în data/crash.log unde e blocat fiecare fir, ca să putem afla cauza."""
    try:
        import faulthandler
        from datetime import datetime
        from pathlib import Path
        log = Path(__file__).resolve().parent.parent / "data" / "crash.log"
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"===== {datetime.now():%Y-%m-%d %H:%M:%S} — {title} =====\n")
            f.flush()
            faulthandler.dump_traceback(file=f, all_threads=True)
    except Exception:
        pass


def request_restart(delay: float = 1.0, full: bool = False):
    """Oprește serverul web după `delay` secunde. Cu full=True (și sub supraveghetor) procesul e înlocuit cu unul nou;
    altfel bucla din main.run() pornește din nou serverul web în același proces, cu configurația nouă."""
    global restart_requested, full_restart
    restart_requested = True
    full_restart = full and supervised

    def stop():
        if server is not None:
            server.should_exit = True
        # Oprirea „politicoasă” a uvicorn poate aștepta la nesfârșit o conexiune rămasă deschisă (ex: o conexiune
        # TLS începută și abandonată). Panoul ar rămâne atunci fără niciun port deschis. De aceea forțăm:
        _later(5, force)

    def force():
        if restart_requested and server is not None:
            server.force_exit = True
            _later(5, hard)

    def hard():
        if not restart_requested:
            return   # s-a oprit între timp și a pornit din nou
        _dump_threads("repornirea panoului s-a blocat" + ("; ies forțat, supraveghetorul îl repornește" if supervised else ""))
        if supervised:
            # ieșim direct, supraveghetorul pornește imediat un proces nou cu configurația salvată
            os._exit(3)

    _later(delay, stop)


def _later(sec, fn):
    t = threading.Timer(sec, fn)
    t.daemon = True
    t.start()
