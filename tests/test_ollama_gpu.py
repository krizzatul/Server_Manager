"""Ollama pornit pe procesor deși placa și driverul sunt bune: repornit automat de cel mult 2 ori."""
import pytest

from app import ai


class Stop(Exception):
    pass


def test_repornire_automata(monkeypatch):
    log = ['time=2026-12-17T09:24:11 level=INFO msg="Listening on 127.0.0.1:11434"']
    restarts = []
    ticks = iter(range(6))

    def sleep(s):
        if s == 60 and next(ticks, None) is None:
            raise Stop
    monkeypatch.setattr(ai.time, "sleep", sleep)
    monkeypatch.setattr(ai, "running", lambda: True)
    monkeypatch.setattr(ai, "driver_ok", lambda: True)
    monkeypatch.setattr(ai, "compute_info", lambda: {"compute_gpu": False})
    monkeypatch.setattr(ai, "log_tail", lambda n=0: "\n".join(log))
    monkeypatch.setattr(ai, "stop_service", lambda: None)

    def start():
        restarts.append(1)
        log.append(f'time=2026-12-17T09:3{len(restarts)}:00 level=INFO msg="Listening on 127.0.0.1:11434"')
    monkeypatch.setattr(ai, "start_service", start)
    ai._watch.update(seen="", tries=0, last="")
    with pytest.raises(Stop):
        ai._watch_loop()
    assert len(restarts) == 2


def test_driver_ok(monkeypatch):
    monkeypatch.setattr(ai, "driver_version", lambda: "580.88")
    assert ai.driver_ok() is True
    monkeypatch.setattr(ai, "driver_version", lambda: "539.72")
    assert ai.driver_ok() is False


def test_istoric_taiat_sa_incapa():
    msgs = [{"role": "system", "content": "x" * 9000}] + [{"role": r, "content": "y" * 6000} for r in ("user", "assistant") * 5] \
        + [{"role": "user", "content": "întrebarea nouă"}]
    out, dropped = ai.fit_history(msgs, 16384, 6000)
    assert out[0]["role"] == "system" and out[-1]["content"] == "întrebarea nouă"
    assert dropped > 0 and sum(len(m["content"]) for m in out) <= (16384 - 6000) * 3
