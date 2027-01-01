"""Gravitatea alertelor: fiecare nivel are culoarea și semnul lui pe Discord, în email și în istoric (issue #50)."""
import ast
import json
from pathlib import Path

import pytest

from app import alerts, alerts_services

APP = Path(alerts.__file__).parent


@pytest.fixture
def sent(tmp_path, monkeypatch):
    out = []
    monkeypatch.setattr(alerts, "STATE_FILE", tmp_path / "st.json")
    monkeypatch.setattr(alerts, "notify", lambda ev, title, text, sev="warn", fields=None: out.append((ev, sev)))
    return out


def test_niveluri_distincte():
    assert list(alerts.SEV) == ["crit", "warn", "notice", "info", "ok", "routine"]
    for i in range(3):
        assert len({x[i] for x in alerts.SEV.values()}) == 6


def test_conectari_si_blocari(sent):
    alerts.on_login("igm", "1.1.1.1")           # prima conectare a contului
    alerts.on_login("igm", "1.1.1.1")           # IP cunoscut
    alerts.on_login("igm", "2.2.2.2")           # IP nou
    alerts.on_block("3.3.3.3", "scanare")
    assert sent == [("login", "info"), ("login", "routine"), ("login_new_ip", "warn"), ("attack_block", "notice")]


def test_aplicatiile_oprite_sunt_critice(monkeypatch):
    from app import hub
    from app.dosare import APP as D
    got = {}

    def cond(st, key, active, event, title, text, sev="warn", fields=None, **k):
        got[key] = (active, sev)
    for a in (hub, D):
        monkeypatch.setattr(a, "busy", lambda: False)
        monkeypatch.setattr(a, "overview", lambda: {"found": True, "running": False, "dir": "C:\\x"})
    st = {}
    for _ in range(6):
        alerts_services.ai_hub(st, cond); alerts_services.dosare_app(st, cond)
    assert got == {"hub": (True, "crit"), "dosare": (True, "crit")}


@pytest.mark.parametrize("sev", [*alerts.SEV, "necunoscut"])
def test_discord_email_si_istoric(sev, tmp_path, monkeypatch):
    color, sign, label = alerts.SEV.get(sev, alerts.SEV["info"])
    seen = {}

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, *a): return b""

    def urlopen(req, *a, **k):
        seen["discord"] = json.loads(req.data)["embeds"][0]
        return Resp()

    class SMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def send_message(self, m): seen["email"] = m["Subject"]
    monkeypatch.setattr(alerts.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(alerts.smtplib, "SMTP", SMTP)
    monkeypatch.setattr(alerts, "HISTORY_FILE", tmp_path / "h.json")
    c = {"discord": {"webhook": "https://discord.com/api/webhooks/1/x"},
         "email": {"from": "a@b.ro", "to": "c@d.ro", "user": "", "host": "x", "port": 25, "security": "none"}}
    alerts._discord(c, "Titlu", "text", sev)
    alerts._email(c, "Titlu", "text", sev)
    assert seen["discord"]["color"] == color and seen["discord"]["title"] == f"{sign} Titlu"
    assert seen["email"].startswith(sign + " [") and seen["email"].endswith("] Titlu")
    alerts._log({"event": "x", "title": "Titlu", "text": "t", "sev": sev}, {"discord": "ok"})
    h = alerts.history()[0]
    assert (h["sign"], h["label"]) == (sign, label)


def test_istoric_vechi_fara_nivel(tmp_path, monkeypatch):
    (tmp_path / "h.json").write_text('[{"time": "2026-12-01T10:00:00", "title": "x", "text": "y", "result": {}}]', encoding="utf-8")
    monkeypatch.setattr(alerts, "HISTORY_FILE", tmp_path / "h.json")
    assert alerts.history()[0]["sign"] == "🔵"


def test_toate_alertele_folosesc_niveluri_existente():
    """Un nivel scris greșit ar trimite o alertă critică pe albastru."""
    pos = {"notify": 3, "_cond": 6, "cond": 6}
    checked = 0
    for f in APP.rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Call):
                continue
            name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
            if name not in pos:
                continue
            arg = next((k.value for k in n.keywords if k.arg == "sev"), n.args[pos[name]] if len(n.args) > pos[name] else None)
            for v in ([arg] if isinstance(arg, ast.Constant) else [arg.body, arg.orelse] if isinstance(arg, ast.IfExp) else []):
                if isinstance(v, ast.Constant):
                    checked += 1
                    assert v.value in alerts.SEV, f"{f.name}:{n.lineno} {v.value!r}"
    assert checked > 15
