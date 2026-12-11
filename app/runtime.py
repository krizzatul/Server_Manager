"""Starea procesului: serverul web curent și cererea de repornire (folosite de Setări și de adresa publică)."""
import os
import threading

server = None
restart_requested = False
full_restart = False
# pornit de app.supervisor? atunci o repornire „completă” = ieșire cu codul 3, iar supraveghetorul pornește un proces nou
supervised = os.environ.get("SM_SUPERVISED") == "1"


def request_restart(delay: float = 1.0, full: bool = False):
    """Oprește serverul web după `delay` secunde. Cu full=True (și sub supraveghetor) procesul e înlocuit cu unul nou;
    altfel bucla din main.run() pornește din nou serverul web în același proces, cu configurația nouă."""
    global restart_requested, full_restart
    restart_requested = True
    full_restart = full and supervised

    def stop():
        if server is not None:
            server.should_exit = True
    threading.Timer(delay, stop).start()
