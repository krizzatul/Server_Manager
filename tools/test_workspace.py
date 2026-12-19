"""Test UI izolată: browser Chromium + date simulate, fără pornirea serverului.

Utilizare: pip install playwright; python -m playwright install chromium;
python tools/test_workspace.py (opțional CHROMIUM_EXECUTABLE și SM_UI_SCREENSHOT).
"""
import json
import mimetypes
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright, expect

STATIC = Path(__file__).resolve().parents[1] / "static"
BASE = "http://workspace.test"
OVERVIEW = {
    "hostname": "BLADE-DEMO", "cpu": 24.0, "ram_percent": 48.0,
    "cpu_count": 24, "ram_total": 192 * 1024**3, "ram_used": 92 * 1024**3,
    "boot": "2026-12-17T06:00:00", "uptime": 182400, "process_count": 148, "rx": 1458100, "tx": 82000,
    "disks": [{"mount": "C:\\", "total": 10**12, "used": 430 * 10**9, "percent": 43},
              {"mount": "D:\\", "total": 4 * 10**12, "used": 2 * 10**12, "percent": 50}],
    "gpu": [{"name": "NVIDIA T4 (demo)", "util": 36, "mem_percent": 58.0,
             "mem_used": 9500, "mem_total": 16384, "temp": 55, "power": 37, "hist_util": [28, 36], "hist_mem": [54, 58]}],
}


def test_workspace(browser):
    state = {"group_icons": True, "widgets": True, "fail": False}
    errors = []
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))

    def route(r):
        url = urlparse(r.request.url)
        path = url.path
        if url.netloc != "workspace.test" or r.request.method != "GET":
            r.abort()
            return
        if path == "/" or path.startswith("/static/"):
            file = STATIC / ("index.html" if path == "/" else path[len("/static/"):])
            if file.is_file():
                r.fulfill(body=file.read_bytes(), content_type=mimetypes.guess_type(file)[0])
            else:
                r.fulfill(status=404, body="")
            return
        data = {
            "/api/me": {"user": "demo", "windows": False},
            "/api/settings/ui": {"wallpaper": "albastru", "display_title": "Server Manager",
                                 "group_icons": state["group_icons"], "widgets": state["widgets"]},
            "/api/overview": OVERVIEW,
            "/api/system-errors": [],
            "/api/history": {"cpu": [22, 24], "ram": [47, 48], "disk_r": [0, 1000], "disk_w": [0, 400], "rx": [100, 300, 180, 400, 200, 320, 520, 400],
                             "tx": [30, 50, 40, 100, 80, 90, 50, 110]},
            "/api/site/overview": {"domain": "demo.local", "installed": True, "running": True,
                                   "today": {"visitors": 12, "views": 36}, "offers_new": 3},
            "/api/update/status": {"update": True},
        }
        if state["fail"] and path == "/api/overview":
            r.fulfill(status=503, content_type="application/json", body='{"detail":"Demo offline"}')
        else:
            r.fulfill(content_type="application/json", body=json.dumps(data.get(path, {})))

    context.route("**/*", route)
    page.goto(BASE)
    expect(page.locator("#workspace-sync")).to_have_attribute("data-state", "ok")
    expect(page.locator("#workspace-product")).to_contain_text("BLADE-DEMO")
    expect(page.locator("#icons .workspace-tile")).to_have_count(6)
    expect(page.locator("#quick-apps .workspace-tile")).to_have_count(4)
    expect(page.locator("#icons [data-badge='g:web']")).to_have_text("3")
    expect(page.locator("#icons [data-badge='setari']")).to_have_text("1")
    if os.getenv("SM_UI_SCREENSHOT"):
        page.screenshot(path=os.environ["SM_UI_SCREENSHOT"])
    search = page.locator("#workspace-search")
    search.fill("retea")
    expect(page.locator("#icons [data-open='retea']")).to_be_visible()
    search.fill("xxx-no-match")
    expect(page.locator("#icons")).to_contain_text("Nicio aplicație")
    search.press("Escape")
    expect(page.locator("#icons .workspace-tile")).to_have_count(6)
    page.locator("#workspace-filters [data-filter='sistem']").click()
    expect(page.locator("#icons .workspace-tile")).to_have_count(9)
    expect(page.locator("#workspace-quick")).to_be_hidden()
    page.locator("#workspace-filters [data-filter='']").click()
    page.locator("#icons [data-group='sistem']").press("Enter")
    expect(page.locator(".group-pop [data-open='gpu']")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".group-pop")).to_have_count(0)
    page.locator("#menuBtn").click()
    expect(page.locator(".menu [data-open='ark']")).to_be_visible()
    page.keyboard.press("Escape")
    page.locator("#quick-apps [data-open='monitor']").press("Enter")
    expect(page.locator(".win .wtitle")).to_contain_text("Monitor resurse")
    expect(page.locator(".win #cards")).to_contain_text("Procesor")
    page.locator(".win [data-w='close']").click()
    expect(page.locator(".win")).to_have_count(0)
    state["fail"] = True
    expect(page.locator("#workspace-sync")).to_have_attribute("data-state", "stale", timeout=7000)
    state["fail"] = False
    expect(page.locator("#workspace-sync")).to_have_attribute("data-state", "ok", timeout=7000)
    state.update(group_icons=False, widgets=False)
    page.reload()
    expect(page.locator("#icons .workspace-tile")).to_have_count(24)
    expect(page.locator("#workspace-insights")).to_be_hidden()
    state.update(group_icons=True, widgets=True)
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    expect(page.locator("#workspace-sync")).to_have_attribute("data-state", "ok")
    assert page.locator(".workspace").evaluate("(e) => e.scrollWidth === e.clientWidth")
    page.locator("#workspace-insights").scroll_into_view_if_needed()
    expect(page.locator("#w_health")).to_be_visible()
    page.locator("#workspace-insights .widget-link").first.press("Enter")
    expect(page.locator(".win .wtitle")).to_contain_text("Monitor resurse")
    expect(page.locator(".win #cards")).to_contain_text("Procesor")
    assert not errors, errors
    context.close()
    print("OK: grupare, căutare, filtre, badge-uri, tastatură, ferestre, stare resurse, setări, mobil.")


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_EXECUTABLE") or None)
        try:
            test_workspace(browser)
        finally:
            browser.close()
