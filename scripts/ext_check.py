#!/usr/bin/env python3
"""Browser check of the Chrome extension against a local server (fake Gemini).
Copies the extension, points it at the local server, loads it in Chrome, captures a sample page
through the real background code, and drives the side panel: confirm -> read -> next page.

    python3 scripts/ext_check.py http://127.0.0.1:8765
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out" / "ext"


def main(base: str) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    ext = tmp / "ext"
    shutil.copytree(ROOT / "extension", ext)
    js = (ext / "sidepanel.js").read_text().replace("https://sutradhar-r4hz5pd4ra-el.a.run.app", base)
    (ext / "sidepanel.js").write_text(js)
    man = json.loads((ext / "manifest.json").read_text())
    man["host_permissions"] = [base + "/*"]
    (ext / "manifest.json").write_text(json.dumps(man))
    problems: list[str] = []
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(str(tmp / "profile"), executable_path="/usr/bin/google-chrome",
                                                    headless=True, args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}",
                                                                         "--headless=new", "--autoplay-policy=no-user-gesture-required"])
        sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=15000)
        ext_id = sw.url.split("/")[2]
        site = ctx.new_page()
        site.goto(base + "/samples/story-1.html", wait_until="load")
        panel = ctx.new_page()
        panel.set_viewport_size({"width": 400, "height": 800})
        errors: list[str] = []
        panel.on("pageerror", lambda e: errors.append(str(e)))
        panel.goto(f"chrome-extension://{ext_id}/sidepanel.html")
        # Run the background's own capture on the site tab and hand it to the panel, as a toolbar click would.
        sw.evaluate("""async (url) => {
            const [tab] = await chrome.tabs.query({ url: url + '*' });
            const [res] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: capturePage });
            const p = res.result;
            if (p.html.includes('hunter2') || p.html.includes('<script')) throw new Error('capture leaked');
            await chrome.storage.session.set({ request: { body: { source: 'html', html: p.html, page_url: p.url }, tabId: tab.id, at: Date.now() } });
        }""", base + "/samples/story-1.html")
        panel.wait_for_selector("#confirm:not([hidden])", timeout=15000)
        panel.screenshot(path=str(OUT / "1-confirm.png"))
        panel.click("#yes")
        panel.wait_for_selector("#player:not([hidden])", timeout=10000)
        panel.wait_for_timeout(800)
        panel.screenshot(path=str(OUT / "2-reading.png"))
        # fake audio is short; the panel should turn the real tab to page 2 by itself
        site.wait_for_url("**/story-2.html", timeout=30000)
        panel.wait_for_selector("#player:not([hidden])", timeout=15000)
        panel.wait_for_timeout(800)
        panel.screenshot(path=str(OUT / "3-page2.png"))
        if "Part" not in panel.inner_text("#part") and "Finished" not in panel.inner_text("#part"):
            problems.append("panel not reading after page turn")
        problems += [f"console: {e}" for e in errors]
        ctx.close()
    print("EXTENSION CHECK:", "PASS" if not problems else "FAIL")
    for p in problems:
        print(" -", p)
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"))
