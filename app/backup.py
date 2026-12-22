"""Backup programat: arhivează un dosar în .zip la o oră fixă și păstrează ultimele N copii."""
import os
import re
import secrets
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

from .config import IS_WINDOWS, BACKUP_HISTORY_FILE, BACKUP_JOBS_FILE, read_json, update_json



class BackupError(Exception):
    pass


class BackupManager:
    def __init__(self):
        self.running: dict[str, dict] = {}
        self._lock = threading.Lock()

    # ---------- joburi ----------
    def jobs(self) -> list[dict]:
        jobs = read_json(BACKUP_JOBS_FILE, [])
        with self._lock:
            for j in jobs:
                j["running"] = self.running.get(j["id"])
        return jobs

    def save_job(self, d: dict) -> dict:
        name = (d.get("name") or "").strip()
        src = (d.get("source") or "").strip()
        dst = (d.get("dest") or "").strip()
        at = (d.get("time") or "02:00").strip()
        days = [int(x) for x in d.get("days", list(range(7))) if 0 <= int(x) <= 6]
        keep = int(d.get("keep") or 7)
        if not name or not src or not dst:
            raise BackupError("Completează numele, sursa și destinația.")
        if not Path(src).exists():
            raise BackupError("Dosarul sursă nu există.")
        from . import files
        try:   # sursa și destinația doar în locațiile permise; datele panoului nu se arhivează, iar destinația nu e în panou
            src = str(files.safe_path(src))
            dp = files.safe_path(dst)
            files.guard_write(dp)
            dst = str(dp)
        except files.FileError as e:
            raise BackupError(str(e))
        if Path(os.path.realpath(dst)).is_relative_to(Path(os.path.realpath(src))):
            raise BackupError("Destinația nu poate fi în interiorul sursei.")
        try:
            hh, mm = map(int, at.split(":"))
            assert 0 <= hh < 24 and 0 <= mm < 60
        except Exception:
            raise BackupError("Ora trebuie în format HH:MM.")
        if not days:
            raise BackupError("Alege cel puțin o zi.")
        keep = max(1, min(keep, 365))
        out = {}

        def change(jobs):
            job_id = d.get("id")
            job = next((j for j in jobs if j["id"] == job_id), None) if job_id else None
            if job is None:
                job = {"id": secrets.token_hex(4), "last_run": None, "last_status": None}
                jobs.append(job)
            job.update({"name": name, "source": src, "dest": dst, "time": f"{hh:02d}:{mm:02d}", "days": days,
                        "keep": keep, "enabled": bool(d.get("enabled", True)),
                        "changed": datetime.now().isoformat(timespec="seconds")})
            out.update(job)
            return [{k: v for k, v in j.items() if k != "running"} for j in jobs]
        update_json(BACKUP_JOBS_FILE, [], change)
        return out

    def delete_job(self, job_id: str):
        update_json(BACKUP_JOBS_FILE, [], lambda jobs: [j for j in jobs if j["id"] != job_id])

    def history(self) -> list[dict]:
        return read_json(BACKUP_HISTORY_FILE, [])[:200]

    # ---------- rulare ----------
    def run_async(self, job_id: str, trigger="manual"):
        job = next((j for j in read_json(BACKUP_JOBS_FILE, []) if j["id"] == job_id), None)
        if not job:
            raise BackupError("Job inexistent.")
        with self._lock:
            if job_id in self.running:
                raise BackupError("Backup-ul rulează deja.")
            self.running[job_id] = {"files": 0, "bytes": 0, "started": datetime.now().isoformat(timespec="seconds")}
        threading.Thread(target=self._run, args=(job, trigger), daemon=True).start()

    def _run(self, job: dict, trigger: str):
        start = time.time()
        src = Path(job["source"])
        dest = Path(job["dest"])
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in job["name"])
        target = dest / f"{safe_name}_{stamp}.zip"
        tmp = target.with_suffix(".zip.partial")
        skipped = 0
        status, error = "ok", ""
        prog = self.running[job["id"]]
        try:
            from . import files
            try:   # și pentru lucrările create înainte de verificări
                files.guard_read(Path(os.path.realpath(src)))
                files.guard_write(Path(os.path.realpath(dest)))
            except files.FileError as e:
                raise BackupError(str(e))
            dest.mkdir(parents=True, exist_ok=True)
            # pe Windows citim dintr-o copie de umbră (VSS) a volumului: fișierele deschise (baze de date, jurnale,
            # documente în lucru) intră în arhivă așa cum erau toate în același moment, nu pe jumătate scrise
            from contextlib import ExitStack
            stack = ExitStack()
            read_src, snap_note = src, ""
            if IS_WINDOWS and job.get("vss", True) and len(src.anchor) == 3 and src.anchor[1] == ":":
                try:
                    from .winadmin import vss_temp
                    dev = stack.enter_context(vss_temp(src.anchor[0]))
                    read_src = Path(dev + "\\" + str(src)[3:])
                except Exception as e:  # noqa: BLE001
                    snap_note = f"Fără copie de umbră ({e}); fișierele în uz pot fi inconsistente. "
            with stack, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
                if src.is_file():
                    z.write(read_src, src.name)
                    prog["files"] += 1
                else:
                    from .config import DATA_DIR
                    data = Path(os.path.realpath(DATA_DIR))
                    # datele Server Manager și ale eSurvey AI Hub (parole, secrete, conversații) nu intră în arhivă
                    from .files import _hub_dirs
                    secret_dirs = [data] + [h / "data" for h in _hub_dirs()]
                    real_src = Path(os.path.realpath(src))
                    secret_rel = set()
                    for sd in secret_dirs:
                        try:
                            secret_rel.add(sd.relative_to(real_src))
                        except ValueError:
                            pass
                    for root, dirs, names in os.walk(read_src):
                        rel_root = Path(root).relative_to(read_src)
                        dirs[:] = [x for x in dirs if rel_root / x not in secret_rel
                                   and Path(os.path.realpath(Path(root) / x)) not in secret_dirs]
                        for fn in names:
                            fp = Path(root) / fn
                            try:
                                z.write(fp, Path(src.name) / fp.relative_to(read_src))
                                prog["files"] += 1
                                prog["bytes"] += fp.stat().st_size
                            except (PermissionError, OSError):
                                skipped += 1  # fișiere blocate/în uz
            os.replace(tmp, target)
            self._apply_retention(dest, safe_name, job["keep"])
            if skipped or snap_note:
                status = "warning"
                error = snap_note + (f"{skipped} fișiere nu au putut fi citite (blocate sau fără acces)." if skipped else "")
        except Exception as e:
            status, error = "error", str(e)
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        finally:
            entry = {
                "job": job["id"], "name": job["name"], "trigger": trigger, "status": status, "error": error,
                "file": str(target) if status != "error" else "", "files": prog["files"],
                "size": target.stat().st_size if status != "error" and target.exists() else 0,
                "started": prog["started"], "duration": round(time.time() - start, 1),
            }
            update_json(BACKUP_HISTORY_FILE, [], lambda h: ([entry] + h)[:500])

            def mark(jobs):
                for j in jobs:
                    if j["id"] == job["id"]:
                        j["last_run"] = prog["started"]
                        j["last_status"] = status
            update_json(BACKUP_JOBS_FILE, [], mark)
            with self._lock:
                self.running.pop(job["id"], None)

    @staticmethod
    def _apply_retention(dest: Path, prefix: str, keep: int):
        # numele exact + data: „Site” nu are voie să atingă arhivele lucrării „Site_vechi” din același dosar
        mine = re.compile(re.escape(prefix) + r"_\d{4}-\d\d-\d\d_\d{6}\.zip")
        archives = sorted(
            [p for p in dest.iterdir() if mine.fullmatch(p.name) and p.is_file()],
            key=lambda p: p.stat().st_mtime, reverse=True,
        )
        for old in archives[keep:]:
            try:
                old.unlink()
            except OSError:
                pass

    # ---------- planificator ----------
    def start_scheduler(self):
        threading.Thread(target=self._scheduler, daemon=True, name="backup-scheduler").start()

    def _scheduler(self):
        last_fired: dict[str, str] = {}
        while True:
            try:
                now = datetime.now()
                key_now = now.strftime("%Y-%m-%d %H:%M")
                for j in read_json(BACKUP_JOBS_FILE, []):
                    if not j.get("enabled") or now.weekday() not in j.get("days", []):
                        continue
                    if now.strftime("%H:%M") == j["time"] and last_fired.get(j["id"]) != key_now:
                        last_fired[j["id"]] = key_now
                        try:
                            self.run_async(j["id"], trigger="programat")
                        except BackupError:
                            pass
            except Exception as e:
                print("scheduler error:", e)
            time.sleep(20)


backups = BackupManager()
