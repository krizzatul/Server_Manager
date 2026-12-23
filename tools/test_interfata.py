"""Deschide în Chromium fiecare fereastră a panoului și fiecare secțiune din ea și pică la orice eroare JavaScript.

Interfața prinde excepțiile și le afișează ca mesaj, deci „pageerror” nu le vede. De aceea ascultăm depanatorul
Chromium, care se oprește la orice excepție, și reținem erorile de programare (ReferenceError, TypeError…).

Rulează o copie temporară a panoului, cu date goale: nu citește și nu modifică dosarul data al instalării.
Utilizare: pip install playwright && python -m playwright install chromium && python tools/test_interfata.py
(opțional CHROMIUM_EXECUTABLE = calea unui browser deja instalat)
"""
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def start(tmp: Path):
    for d in ("app", "static", "tools"):
        shutil.copytree(ROOT / d, tmp / d, ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("VERSION", "CHANGELOG.md", "requirements.txt"):
        shutil.copy2(ROOT / f, tmp / f)
    (tmp / "data").mkdir()
    sys.path.insert(0, str(tmp))
    os.chdir(tmp)
    import uvicorn
    from app import auth, main
    from app.config import CONFIG
    assert Path(main.__file__).is_relative_to(tmp), "s-a încărcat alt panou decât copia temporară"
    CONFIG["secure_cookies"] = False
    auth.set_user("test", "O-Parola-De-Proba-1", "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP")
    token = auth.create_session("test", "127.0.0.1", "test")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.1)
    return f"http://127.0.0.1:{port}", auth.SESSION_COOKIE, token


def run(base, cookie, token) -> list:
    from playwright.sync_api import sync_playwright
    errors, where = [], ["pornire"]
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_cookies([{"name": cookie, "value": token, "url": base}])
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(f"[{where[0]}] {e}"))
        cdp = ctx.new_cdp_session(pg)
        scripts = {}
        cdp.on("Debugger.scriptParsed", lambda ev: scripts.__setitem__(ev["scriptId"], ev["url"].rsplit("/", 1)[-1]))

        def paused(ev):
            d = ev.get("data") or {}
            if d.get("className") in ("ReferenceError", "TypeError", "SyntaxError", "RangeError"):
                f = ev["callFrames"][0]
                msg = d.get("description", "").split("\n")[0]
                errors.append(f"[{where[0]}] {msg} ({scripts.get(f['location']['scriptId'], '?')}:{f['location']['lineNumber'] + 1})")
            cdp.send("Debugger.resume")

        cdp.on("Debugger.paused", paused)
        cdp.send("Debugger.enable")
        cdp.send("Debugger.setPauseOnExceptions", {"state": "all"})
        pg.on("response", lambda r: r.status >= 400 and "/static/" in r.url and errors.append(f"[{where[0]}] {r.status} {r.url}"))
        pg.on("dialog", lambda d: d.dismiss())
        pg.goto(base + "/")
        pg.wait_for_selector("#icons .dicon")
        ids = pg.evaluate("Object.keys(apps)")
        assert len(ids) >= 24, f"doar {len(ids)} aplicații înregistrate: {ids}"
        in_menu = set(pg.evaluate("GROUPS.flatMap((g) => g.apps)"))
        assert in_menu <= set(ids), f"în meniu, dar fără cod: {in_menu - set(ids)}"
        for i in ids:
            where[0] = i
            pg.evaluate("(i) => openApp(i)", i)
            pg.wait_for_function("(i) => WM.wins[i]", arg=i)
            pg.wait_for_timeout(500)
            tabs = pg.evaluate("(i) => [...WM.wins[i].el.querySelectorAll('.side a[data-tab]')].map((a) => a.dataset.tab)", i)
            for t in tabs:
                where[0] = f"{i} → {t}"
                pg.evaluate("([i, t]) => WM.wins[i]?.el.querySelector(`.side a[data-tab=\"${t}\"]`)?.click()", [i, t])
                pg.wait_for_timeout(250)
            print(f"  {i}: {len(tabs)} secțiuni")
            pg.evaluate("(i) => closeWin(i)", i)
        # orice pictogramă din grupul Aplicații deschide fereastra ei în panou, nu un tab nou
        for i in pg.evaluate("GROUPS.find((g) => g.id === 'aplicatii').apps"):
            where[0] = f"pictograma {i}"
            pg.click('#icons [data-group="aplicatii"]')
            pg.click(f'.group-pop [data-open="{i}"]')
            pg.wait_for_timeout(400)
            if not pg.evaluate("(i) => !!WM.wins[i]", i) or len(ctx.pages) != 1:
                errors.append(f"[{where[0]}] nu deschide fereastra aplicației în panou")
                continue
            pg.evaluate("(i) => closeWin(i)", i)
        for sel in ("#menuBtn", "#setBtn"):
            where[0] = sel
            pg.click(sel)
            pg.wait_for_timeout(300)
            pg.keyboard.press("Escape")
        b.close()
    return errors


if __name__ == "__main__":
    tmp = Path(tempfile.mkdtemp(prefix="sm-ui-"))
    try:
        errs = run(*start(tmp))
    finally:
        os.chdir(ROOT)
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n".join(dict.fromkeys(errs)) if errs else "OK: toate ferestrele s-au deschis fără erori JavaScript.")
    sys.stdout.flush()
    os._exit(1 if errs else 0)
