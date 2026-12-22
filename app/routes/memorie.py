"""Rute: Testul de memorie."""
from fastapi import APIRouter, Depends, Request

from .. import memtest, winops
from ..auth import require_user
from ..web import _body, _err, _need_code

router = APIRouter()


@router.get("/api/memtest")
def api_memtest(s=Depends(require_user)):
    return memtest.status()


@router.get("/api/memtest/ecc")
def api_memtest_ecc(days: int = 30, s=Depends(require_user)):
    try:
        return memtest.ecc_and_diag(days)
    except winops.WinOpsError as e:
        _err(e)


@router.post("/api/memtest")
async def api_memtest_action(request: Request, s=Depends(require_user)):
    d = await _body(request)
    a = d.get("action")
    try:
        if a == "start":
            return memtest.start(int(d.get("gb", 0)), int(d.get("passes", 1)), s["user"])
        if a == "stop":
            memtest.stop(s["user"])
        elif a == "schedule_full":
            _need_code(s, d)
            memtest.schedule_full(s["user"])
        elif a == "cancel_full":
            memtest.cancel_full(s["user"])
        else:
            _err(Exception("Acțiune necunoscută."))
    except (memtest.MemTestError, winops.WinOpsError) as e:
        _err(e)
    return memtest.status()
