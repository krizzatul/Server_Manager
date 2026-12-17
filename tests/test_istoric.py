"""S07: istoricul suportă linii stricate, fără oră sau cu valori de alt tip."""
import json
import time
from datetime import date

from app import perflog


def test_istoric_cu_linii_stricate(tmp_path, monkeypatch):
    monkeypatch.setattr(perflog, "DIR", tmp_path)
    now = int(time.time())
    lines = [json.dumps({"t": now - 120, "c": 10, "r": 50}), '{"t": 12', json.dumps({"c": 99}), json.dumps({"t": "ieri", "c": 1}),
             json.dumps({"t": now - 60, "c": "mult", "r": None, "gu": 5}), json.dumps([1, 2]), json.dumps({"t": True}), ""]
    (tmp_path / f"{date.today().isoformat()}.jsonl").write_text("\n".join(lines) + "\n")
    h = perflog.history(1)
    assert h["summary"]["points"] == 2
    assert 10 in [v for v in h["cpu"] if v is not None]
