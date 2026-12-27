"""Rute: PowerShell în panou."""
import asyncio
import time

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from .. import terminal
from ..auth import require_user
from ..web import _body, _err

router = APIRouter()
WAIT = 20                           # secunde cât o cerere așteaptă un rezultat nou


async def _do(fn, *a):
    try:
        return await run_in_threadpool(fn, *a)
    except terminal.Locked as e:
        _err(e, 403)
    except terminal.TerminalError as e:
        _err(e)


@router.get("/api/terminal")
def api_terminal(s=Depends(require_user)):
    return terminal.listing(s)


@router.post("/api/terminal/unlock")
async def api_terminal_unlock(request: Request, s=Depends(require_user)):
    d = await _body(request)
    await _do(terminal.unlock, s, str(d.get("password") or ""))
    return terminal.listing(s)


@router.post("/api/terminal/open")
async def api_terminal_open(request: Request, s=Depends(require_user)):
    d = await _body(request)
    return await _do(terminal.open_, s, d.get("cols"), d.get("rows"))


@router.post("/api/terminal/{tid}/input")
async def api_terminal_input(tid: str, request: Request, s=Depends(require_user)):
    d = await _body(request)
    await _do(terminal.write, s, tid, d.get("data"))
    return {"ok": True}


@router.post("/api/terminal/{tid}/resize")
async def api_terminal_resize(tid: str, request: Request, s=Depends(require_user)):
    d = await _body(request)
    await _do(terminal.resize, s, tid, d.get("cols"), d.get("rows"))
    return {"ok": True}


@router.post("/api/terminal/{tid}/close")
async def api_terminal_close(tid: str, s=Depends(require_user)):
    await _do(terminal.close, s, tid)
    return {"ok": True}


@router.get("/api/terminal/{tid}/output")
async def api_terminal_output(tid: str, request: Request, pos: int = -1, s=Depends(require_user)):
    """Așteaptă puțin, până apare ceva nou: rezultatul ajunge imediat în fereastră, fără cereri dese."""
    end = time.monotonic() + WAIT
    while True:
        try:
            r = terminal.read(s, tid, pos)
        except terminal.Locked:
            return {"locked": True}
        except terminal.TerminalError as e:
            return {"data": "", "pos": 0, "alive": False, "why": str(e)}
        if r["data"] or not r["alive"] or time.monotonic() > end or await request.is_disconnected():
            return r
        await asyncio.sleep(0.02)
