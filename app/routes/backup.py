"""Rute: Backup."""
from fastapi import APIRouter, Depends, Request

from ..auth import audit, require_user
from ..backup import BackupError, backups
from ..web import _body, _err

router = APIRouter()


@router.get("/api/backup/jobs")
def api_jobs(s=Depends(require_user)):
    return {"jobs": backups.jobs(), "history": backups.history()}


@router.post("/api/backup/job")
async def api_save_job(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        job = backups.save_job(d)
        audit(s["user"], "backup: job salvat", f"{job['name']}: {job['source']} → {job['dest']}", s["ip_now"])
        return job
    except (BackupError, ValueError) as e:
        _err(e)


@router.post("/api/backup/job/{job_id}/delete")
def api_del_job(job_id: str, s=Depends(require_user)):
    backups.delete_job(job_id)
    audit(s["user"], "backup: job șters", job_id, s["ip_now"])
    return {"ok": True}


@router.post("/api/backup/job/{job_id}/run")
def api_run_job(job_id: str, s=Depends(require_user)):
    try:
        backups.run_async(job_id)
        audit(s["user"], "backup: rulare manuală", job_id, s["ip_now"])
        return {"ok": True}
    except BackupError as e:
        _err(e)
