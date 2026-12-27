"""Consumul pe zile și pe luni, din istoricul de un minut."""
import json
from datetime import date, datetime, timedelta

import pytest

from app import energy, idrac, perflog


@pytest.fixture
def perf(tmp_path, monkeypatch):
    d = tmp_path / "perf"
    d.mkdir()
    monkeypatch.setattr(perflog, "DIR", d)
    monkeypatch.setattr(energy, "FILE", tmp_path / "energy.json")
    monkeypatch.setattr(energy, "save_config", lambda c: None)
    monkeypatch.setitem(energy.CONFIG, "energy", {})
    monkeypatch.setattr(energy, "_today", {"at": 0.0, "day": "", "value": None})
    monkeypatch.setattr(idrac, "status", lambda: {"summary": None, "error": None})

    def write(ago, points, extra=""):
        day = date.today() - timedelta(days=ago)
        t0 = int(datetime(day.year, day.month, day.day).timestamp())
        (d / f"{day.isoformat()}.jsonl").write_text(
            "".join(json.dumps({"t": t0 + 60 * i, **p}) + "\n" for i, p in enumerate(points)) + extra, encoding="utf-8")
        return day.isoformat()
    return write


def test_zi_intreaga(perf):
    k = perf(1, [{"w": 120, "gw": 10}] * 1296 + [{"w": 300, "gw": 70}] * 144)
    v = energy.update()[k]
    assert v["kwh"] == pytest.approx(120 * 21.6 / 1000 + 300 * 2.4 / 1000, abs=.001)
    assert v["gpu"] == pytest.approx(10 * 21.6 / 1000 + 70 * 2.4 / 1000, abs=.001)
    assert (v["min"], v["idle"], v["max"], v["avg"]) == (1440, 120, 300, 138)


def test_minutele_lipsa_si_liniile_stricate_nu_inventeaza_consum(perf):
    k = perf(1, [{"w": 100}] * 60 + [{"c": 5}] * 60, '{"t": 1\nnull\n{"t":"x","w":5}\n')
    f = perflog.DIR / f"{k}.jsonl"
    f.write_text(f.read_text() + f.read_text().splitlines()[0] + "\n" + json.dumps({"t": int(datetime.now().timestamp()), "w": -4}) + "\n")
    v = energy.update()[k]
    assert (v["kwh"], v["min"], v["gpu"]) == (0.1, 60, None)


def test_zilele_raman_dupa_stergerea_minutelor(perf):
    k = perf(95, [{"w": 200}] * 600)
    perflog._cleanup()
    assert not (perflog.DIR / f"{k}.jsonl").exists()
    assert energy.update()[k]["kwh"] == 2.0
    assert any(m["m"] == k[:7] and m["kwh"] == 2.0 for m in energy.status()["months"])


def test_ziua_de_azi_nu_se_ingheata(perf):
    k = perf(0, [{"w": 100}] * 30)
    assert energy.status()["days"][-1]["min"] == 30
    assert k not in energy._stored()
    perf(0, [{"w": 100}] * 60)
    energy._today["at"] = 0
    assert energy.status()["days"][-1]["min"] == 60


def test_ritmul_lunar_si_pretul(perf):
    perf(1, [{"w": 100}] * 1440)
    assert energy.status()["pace"] == {"avg": 100, "kwh": 73.0}
    assert energy.set_price(1.3, "t")["price"] == 1.3
    for bad in (0, -1, 21, True, "1", float("nan"), float("inf")):
        with pytest.raises(ValueError):
            energy.set_price(bad, "t")
    assert energy.price() == 1.3 and energy.set_price(None, "t")["price"] is None


def test_putine_masuratori_nu_dau_estimare(perf):
    perf(0, [{"w": 100}] * 100)
    assert energy.status()["pace"] is None


@pytest.mark.parametrize("junk", ["[]", "{", '{"2026-12-01": 5, "x": {}, "2026-12-02": {"kwh": "1"}}'])
def test_fisier_stricat(perf, junk):
    energy.FILE.write_text(junk, encoding="utf-8")
    assert energy.status()["days"] == []
