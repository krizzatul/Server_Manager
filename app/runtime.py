"""Starea procesului: serverul web curent și cererea de repornire (folosite de aplicația Setări)."""
import threading

server = None
restart_requested = False


def request_restart(delay: float = 1.0):
    """Oprește serverul web după `delay` secunde; bucla din main.run() îl pornește din nou cu configurația nouă."""
    global restart_requested
    restart_requested = True

    def stop():
        if server is not None:
            server.should_exit = True
    threading.Timer(delay, stop).start()
