"""S11: la prima conectare parola iDRAC pleacă doar către certificatul verificat."""
import pytest

from app import idrac


def test_parola_nu_pleaca_la_amprenta_gresita(monkeypatch):
    sent = []

    def fake(c, path, timeout=20, pin=True):
        sent.append((path, c.get("password"), pin, c.get("fingerprint")))
        return {}, "ab" * 32
    monkeypatch.setattr(idrac, "_request", fake)
    monkeypatch.setattr(idrac, "save_config", lambda c: None)
    monkeypatch.setitem(idrac.CONFIG, "idrac", {})
    with pytest.raises(idrac.IdracError):
        idrac.save({"host": "192.168.50.100", "user": "ro", "password": "secret", "expected_fingerprint": "cd" * 32}, "t")
    assert all(p != "secret" for _, p, _, _ in sent)
    sent.clear()
    idrac.save({"host": "192.168.50.100", "user": "ro", "password": "secret", "expected_fingerprint": "AB:" * 31 + "AB"}, "t")
    assert sent[0][1] == "" and sent[1] == ("/redfish/v1/Systems", "secret", True, "ab" * 32)
