"""Rute: Comenzi Windows care doar citesc informații."""
from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool

from .. import commands
from ..auth import audit, require_user
from ..web import _body, _err

router = APIRouter()


@router.get("/api/commands")
def api_commands(s=Depends(require_user)):
    return commands.listing()


@router.post("/api/commands/run")
async def api_commands_run(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        r = await run_in_threadpool(commands.run, str(d.get("id") or ""), str(d.get("target") or ""))
    except commands.CommandError as e:
        _err(e)
    audit(s["user"], "comandă", r["cmd"], s["ip_now"])
    return r
