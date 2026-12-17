"""S10: backup-ul păstrează structura, nu include datele panoului și refuză destinații în panou."""
import zipfile

import pytest

from app import backup as B
from app.config import BASE_DIR, CONFIG


def test_backup_si_continut(tmp_path, monkeypatch):
    monkeypatch.setitem(CONFIG, "file_roots", [str(tmp_path), str(BASE_DIR.parent)])
    monkeypatch.setattr(B, "BACKUP_JOBS_FILE", tmp_path / "jobs.json")
    monkeypatch.setattr(B, "BACKUP_HISTORY_FILE", tmp_path / "hist.json")
    src = tmp_path / "src"
    (src / "sub").mkdir(parents=True)
    (src / "a.txt").write_text("A")
    (src / "sub" / "b.txt").write_text("B")
    dst = tmp_path / "dst"
    dst.mkdir()
    with pytest.raises(B.BackupError):
        B.backups.save_job({"name": "x", "source": str(src), "dest": str(BASE_DIR / "app")})
    with pytest.raises(B.BackupError):
        B.backups.save_job({"name": "x", "source": str(BASE_DIR / "data"), "dest": str(dst)})
    job = B.backups.save_job({"name": "test", "source": str(src), "dest": str(dst)})
    B.backups.running[job["id"]] = {"files": 0, "bytes": 0, "started": "now"}
    B.backups._run(job, "manual")
    z = next(dst.glob("test_*.zip"))
    with zipfile.ZipFile(z) as zf:
        assert sorted(zf.namelist()) == ["src/a.txt", "src/sub/b.txt"]
        assert zf.read("src/sub/b.txt") == b"B"
