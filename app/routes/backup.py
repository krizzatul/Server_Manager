"""Rute: Backup."""
from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool

from .. import reinstall, runtime, safecopy, winops
from ..auth import audit, require_user
from ..backup import BackupError, backups
from ..web import _body, _err, _need_code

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


# ------------------------------------------------ copia criptată a setărilor panoului (AI Hub și eSurvey Dosare: doar restaurarea din copiile vechi)
@router.get("/api/safecopy")
def api_safe(s=Depends(require_user)):
    return safecopy.status()


@router.post("/api/safecopy")
async def api_safe_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    try:
        safecopy.save_cfg(d)
    except safecopy.SafeError as e:
        _err(e)
    audit(s["user"], "copia setărilor: program salvat", safecopy.cfg()["dest"] + (" (parolă nouă)" if d.get("passphrase") else ""),
          s["ip_now"])
    return safecopy.status()


@router.post("/api/safecopy/run")
def api_safe_run(s=Depends(require_user)):
    try:
        r = safecopy.run()
    except safecopy.SafeError as e:
        _err(e)
    audit(s["user"], "copia setărilor: rulare manuală", r["file"] or r["error"], s["ip_now"], ok=r["status"] == "ok")
    if r["status"] != "ok":
        _err(Exception(r["error"]))
    return r


# ------------------------------------------------ reinstalarea Windows-ului: pregătire și pașii rămași după
@router.get("/api/reinstall")
def api_reinstall(s=Depends(require_user)):
    return reinstall.readiness()


@router.post("/api/reinstall/done")
def api_reinstall_done(s=Depends(require_user)):
    reinstall.done()
    audit(s["user"], "reinstalare: lista de pași închisă", "", s["ip_now"])
    return {"ok": True}


@router.post("/api/safecopy/inspect")
async def api_safe_inspect(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        return await run_in_threadpool(safecopy.inspect, str(d.get("name", "")), str(d.get("passphrase") or ""))
    except safecopy.SafeError as e:
        audit(s["user"], "copia setărilor: deschidere", str(e), s["ip_now"], ok=False)
        _err(e)


@router.post("/api/safecopy/restore")
async def api_safe_restore(request: Request, s=Depends(require_user)):
    d = await _body(request)
    _need_code(s, d, critical=True)
    name = str(d.get("name", ""))
    try:
        r = await run_in_threadpool(safecopy.restore, name, str(d.get("passphrase") or ""), d.get("panel") is True, d.get("hub") is True,
                                    d.get("dosare") is True, d.get("ark") is True)
    except (safecopy.SafeError, winops.WinOpsError) as e:
        audit(s["user"], "copia setărilor: restaurare", f"{name}: {e}", s["ip_now"], ok=False)
        _err(e)
    audit(s["user"], "copia setărilor: restaurare", f"{name} (panou: {r['panel']}, AI Hub: {r['hub']}, Dosare: {r['dosare']}, ARK: {r['ark']})", s["ip_now"])
    if r["panel"]:
        runtime.request_restart(1.5, full=True)
    return r
