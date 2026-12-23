"""Repornirea panoului oprește doar procesele lui, nu și eSurvey AI Hub sau eSurvey Dosare (pornite tot cu „-m app.main”)."""
import os
import subprocess
import time
import venv
from pathlib import Path

import psutil
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "restart.ps1"


def alive(p) -> bool:
    return p.is_running() and p.status() != psutil.STATUS_ZOMBIE


@pytest.mark.skipif(os.name != "nt", reason="doar pe Windows")
def test_celelalte_aplicatii_raman_pornite(tmp_path):
    text = SCRIPT.read_text(encoding="utf-8-sig")
    func = text[text.index("function Stop-Panel {"):text.index("function Wait-Panel {")]
    trees = {}
    for name in ("Panou de proba", "eSurveyAIHub", "Panou de proba 2"):           # al treilea: nume care începe la fel
        d = tmp_path / name
        venv.create(d / ".venv", with_pip=False)
        (d / "app").mkdir()
        (d / "app" / "__init__.py").write_text("")
        (d / "app" / "main.py").write_text("import time\ntime.sleep(120)\n")
        (d / "app" / "supervisor.py").write_text("import subprocess, sys\nsubprocess.run([sys.executable, '-m', 'app.main'])\n")
        p = subprocess.Popen([str(d / ".venv" / "Scripts" / "python.exe"), "-m", "app.supervisor" if name.startswith("Panou") else "app.main"],
                             cwd=d, creationflags=subprocess.CREATE_NO_WINDOW)
        trees[name] = psutil.Process(p.pid)
    time.sleep(6)
    trees = {n: [p, *p.children(recursive=True)] for n, p in trees.items()}
    try:
        assert all(len(t) >= 2 for t in trees.values()), {n: [q.cmdline() for q in t] for n, t in trees.items()}
        ps1 = tmp_path / "proba.ps1"
        ps1.write_text(f"$dir = '{tmp_path / 'Panou de proba'}'\n" + func.replace('"ServerManager"', '"SarcinaCareNuExista"') + "\nStop-Panel\n", encoding="utf-8-sig")
        r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)], capture_output=True, text=True, timeout=120)
        assert r.returncode == 0 and not r.stderr.strip(), r.stderr
        assert not any(alive(q) for q in trees["Panou de proba"]), "panoul nu s-a oprit complet"
        for other in ("eSurveyAIHub", "Panou de proba 2"):
            assert all(alive(q) for q in trees[other]), f"{other} a fost oprit"
    finally:
        for t in trees.values():
            for q in t:
                try:
                    q.kill()
                except psutil.Error:
                    pass


def test_scriptul_cauta_dosarul_panoului():
    """Pe orice sistem: oprirea se face după dosarul panoului, nu doar după „-m app.main”."""
    assert "$dir.TrimEnd" in SCRIPT.read_text(encoding="utf-8-sig")
