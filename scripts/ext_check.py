#!/usr/bin/env python3
"""Browser checks of the Chrome extension (the orb on any page) against a local server (fake Gemini).

Copies the extension, points it at the local API, loads it in Chrome, and serves the sample pages raw (without
our own script) so the extension's content script is what puts the orb there. Checks: the orb mounts quietly;
a tap goes through the real background worker and lights lines on the real page; a private page reads only the
selection and sends nothing; hide for an hour, then the toolbar shows it again; a strict page security policy.

    DEV_CPS=60 python3 scripts/dev_server.py 8765 &
    python3 scripts/ext_check.py            # EXT_CHANNEL=chromium in CI (bundled Chromium loads extensions)
"""
from __future__ import annotations

import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out" / "ext"
API = os.environ.get("EXT_API", "http://127.0.0.1:8765")
PAGES_PORT = 8766
DEV_LOG = Path(os.environ.get("DEV_LOG", "/tmp/dev.log"))
RESULTS: list[dict] = []
SHADOW = "document.querySelector('sutradhar-overlay')"


def check(cid: str, ok: bool, detail: str) -> None:
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + cid + "  " + detail)


class Pages(http.server.SimpleHTTPRequestHandler):
    """Raw sample pages. /csp/<file> adds a strict Content-Security-Policy like many real sites use."""

    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT / "samples"), **k)

    def translate_path(self, path: str) -> str:
        return super().translate_path(path[4:] if path.startswith("/csp/") else path)

    def end_headers(self) -> None:
        if self.path.startswith("/csp/"):
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; media-src 'self'; script-src 'self'")
        super().end_headers()

    def log_message(self, *a) -> None:  # quiet
        pass


def prepared_extension(tmp: Path) -> Path:
    ext = tmp / "ext"
    shutil.copytree(ROOT / "extension", ext)
    bg = (ext / "background.js").read_text(encoding="utf-8")
    assert "https://sutradhar-r4hz5pd4ra-el.a.run.app" in bg, "background.js API address changed; update this check"
    (ext / "background.js").write_text(bg.replace("https://sutradhar-r4hz5pd4ra-el.a.run.app", API), encoding="utf-8")
    host = (ext / "host.js").read_text(encoding="utf-8")
    assert "/*TEST-PRIVATE*/" in host, "host.js lost its test marker"
    (ext / "host.js").write_text(host.replace("/*TEST-PRIVATE*/", "/^localhost$/,"), encoding="utf-8")
    man = json.loads((ext / "manifest.json").read_text(encoding="utf-8"))
    man["host_permissions"] = man["host_permissions"] + ["http://127.0.0.1/*", "http://localhost/*"]
    (ext / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    return ext


def api_hits() -> int:
    try:
        return DEV_LOG.read_text(encoding="utf-8", errors="replace").count("/api/")
    except OSError:
        return -1


def phase(page) -> str:
    return page.evaluate(f"() => {{ const h = {SHADOW}; return h && h.shadowRoot ? (h.shadowRoot.querySelector('.bar').dataset.phase || '') : ''; }}")


def wait_until(page, fn, timeout: float = 15) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            if fn():
                return True
        except Exception:  # noqa: BLE001 - page navigating
            pass
        page.wait_for_timeout(150)
    return False


def orb(page):
    return page.locator("sutradhar-overlay .orb-btn")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="sd-ext-"))
    ext = prepared_extension(tmp)
    server = http.server.ThreadingHTTPServer(("", PAGES_PORT), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{PAGES_PORT}"
    errors: list[str] = []
    try:
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                str(tmp / "profile"), channel=os.environ.get("EXT_CHANNEL", "chrome"), headless=True,
                viewport={"width": 1280, "height": 800},
                args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}", "--autoplay-policy=no-user-gesture-required"])
            sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=20000)
            check("E-loaded", bool(sw), "extension service worker running")

            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.goto(f"{base}/news-en.html", wait_until="networkidle")
            mounted = wait_until(page, lambda: page.evaluate(f"() => !!{SHADOW}"), 10)
            before = api_hits()
            page.wait_for_timeout(800)
            check("E-quiet", mounted and api_hits() == before, f"orb on the page: {mounted}; nothing sent before a tap: {api_hits() == before}")

            orb(page).click()
            asked = wait_until(page, lambda: phase(page) == "asking", 25)
            tagged = page.evaluate("() => document.querySelectorAll('[data-sutradhar-id]').length")
            page.screenshot(path=str(OUT / "ext-01-asking.png"))
            check("E-understand", asked and tagged > 10, f"confirm card through the background worker; {tagged} blocks tagged on the real page")
            page.locator("sutradhar-overlay .card button", has_text="Read it").first.click()
            lit = wait_until(page, lambda: page.evaluate("() => !!document.querySelector('[data-sutradhar-now]')"), 15)
            page.screenshot(path=str(OUT / "ext-02-reading.png"))
            check("E-lit", lit and phase(page) == "reading", "reading, with the current line lit on the real page")
            page.evaluate(f"() => {SHADOW}.shadowRoot.querySelector('.controls .ib.primary').click()")

            # Hide for an hour, reload: no orb. Toolbar button: back.
            page.evaluate("() => window.scrollTo(0, 0)")
            page.goto(f"{base}/news-en.html", wait_until="networkidle")
            wait_until(page, lambda: page.evaluate(f"() => !!{SHADOW}"), 10)
            orb(page).click(button="right")
            page.locator("sutradhar-overlay .menu button", has_text="Hide for an hour").first.click()
            gone = wait_until(page, lambda: page.evaluate(f"() => {SHADOW}.hidden"), 5)
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(1200)
            still_gone = page.evaluate(f"() => !{SHADOW}")
            shown = sw.evaluate(f"""async () => {{
                const tabs = await chrome.tabs.query({{}});
                const t = tabs.find((x) => (x.url || '').startsWith('{base}/news-en'));
                return t ? await show(t, false) : 'no tab';
            }}""")
            back = wait_until(page, lambda: page.evaluate(f"() => !!{SHADOW} && !{SHADOW}.hidden"), 8)
            check("E-hide", gone and still_gone and back and shown is True, f"hidden: {gone}; stays hidden after reload: {still_gone}; toolbar shows it again: {back} ({shown})")

            # Private page: reads only the selection with the device voice; nothing sent.
            priv = ctx.new_page()
            priv.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            priv.goto(f"http://localhost:{PAGES_PORT}/news-en.html", wait_until="networkidle")
            wait_until(priv, lambda: priv.evaluate(f"() => !!{SHADOW}"), 10)
            before = api_hits()
            orb(priv).click()
            told = wait_until(priv, lambda: "private page" in (priv.evaluate(f"() => ({SHADOW}.shadowRoot.querySelector('.toast') || {{}}).textContent || ''").lower()), 5)
            priv.evaluate("""() => { const p = document.querySelector('article p') || document.querySelector('p');
                const r = document.createRange(); r.selectNodeContents(p); getSelection().removeAllRanges(); getSelection().addRange(r); }""")
            priv.wait_for_timeout(200)
            orb(priv).click()
            reading = wait_until(priv, lambda: phase(priv) == "reading", 6)
            cap = priv.evaluate(f"() => {SHADOW}.shadowRoot.querySelector('.caption').textContent")
            priv.screenshot(path=str(OUT / "ext-03-private.png"))
            priv.wait_for_timeout(1500)
            sent = api_hits() - before
            check("E-private", told and reading and sent == 0,
                  f"no selection: told how it works: {told}; with a selection: reading {reading}; requests sent: {sent}; caption: {cap[:70]}")
            priv.close()

            # A strict page security policy (no inline styles, media only from the page's own site).
            csp = ctx.new_page()
            console: list[str] = []
            csp.on("console", lambda m: console.append(m.text) if m.type == "error" else None)
            csp.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            csp.goto(f"{base}/csp/news-en.html", wait_until="networkidle")
            wait_until(csp, lambda: csp.evaluate(f"() => !!{SHADOW}"), 10)
            orb(csp).click()
            asked = wait_until(csp, lambda: phase(csp) == "asking", 25)
            styled = csp.evaluate(f"() => {{ const c = {SHADOW}.shadowRoot.querySelector('.card'); return c ? getComputedStyle(c).borderRadius : ''; }}")
            csp.locator("sutradhar-overlay .card button", has_text="Read it").first.click()
            reading = wait_until(csp, lambda: phase(csp) == "reading", 10)
            csp.wait_for_timeout(2500)
            cap = csp.evaluate(f"() => {SHADOW}.shadowRoot.querySelector('.caption').textContent")
            csp.screenshot(path=str(OUT / "ext-04-strict-page.png"))
            blocked = [c for c in console if "Refused" in c]
            check("E-strict", asked and styled not in ("", "0px") and reading,
                  f"styled card: {styled}; reading: {reading}; voice: {'browser fallback' if 'Browser voice' in cap else 'server voice'}; page refusals: {len(blocked)}")
            check("E-console", not errors, "; ".join(errors[:3]) or "no script errors")
            ctx.close()
    finally:
        server.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    failed = [r for r in RESULTS if not r["ok"]]
    lines = [f"# Extension checks\n\nResult: {len(RESULTS) - len(failed)} of {len(RESULTS)} passed\n", "| Check | Result | Detail |", "|---|---|---|"]
    lines += [f"| {r['id']} | {'PASS' if r['ok'] else 'FAIL'} | {r['detail']} |" for r in RESULTS]
    (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n{len(RESULTS) - len(failed)} of {len(RESULTS)} extension checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
