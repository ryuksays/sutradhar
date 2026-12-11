#!/usr/bin/env python3
"""Browser check of the web demo: phone and desktop, full flow, console errors, layout.
Saves screenshots to out/ui/. Needs: pip install playwright (uses installed Chrome).

    python3 scripts/ui_check.py http://127.0.0.1:8765
"""
from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / "out" / "ui"


def recipe_flow(page, base: str, tag: str) -> list[str]:
    """Recipe: confirm extras, summary, section chip, focus, cook-along with a timer."""
    out: list[str] = []
    page.goto(base + "/?sample=recipe-en", wait_until="networkidle")
    page.wait_for_selector("#confirm:not([hidden])", timeout=15000)
    if page.is_hidden("#c-cook"):
        out.append(f"{tag}: recipe has no Cook along button")
    chips = page.locator("#c-sections button").all_inner_texts()
    page.screenshot(path=str(OUT / f"{tag}-6-recipe-confirm.png"), full_page=True)
    page.click("#c-sum")
    page.wait_for_selector("#summary:not([hidden])", timeout=15000)
    page.screenshot(path=str(OUT / f"{tag}-7-summary.png"))
    page.click("#s-back")
    if chips:
        page.click("#c-sections button >> nth=1")
        page.wait_for_selector("#player:not([hidden])", timeout=10000)
        page.wait_for_selector("#r-all:not([hidden])", timeout=5000)
        page.screenshot(path=str(OUT / f"{tag}-8-section.png"))
    else:
        out.append(f"{tag}: no section chips on the recipe")
    page.goto(base + "/?sample=recipe-en", wait_until="networkidle")
    page.wait_for_selector("#confirm:not([hidden])", timeout=15000)
    page.fill("#c-ask", "mustard seeds")
    page.click("#c-focus button")
    page.wait_for_selector("#r-focus:not([hidden])", timeout=15000)
    page.screenshot(path=str(OUT / f"{tag}-9-focus.png"))
    page.goto(base + "/?sample=recipe-en", wait_until="networkidle")
    page.wait_for_selector("#confirm:not([hidden])", timeout=15000)
    page.click("#c-cook")
    page.wait_for_selector("#cook:not([hidden])", timeout=10000)
    page.wait_for_timeout(1500)
    page.click("#k-next")  # step 1: rinse for 30 seconds -> timer starts after it is read
    page.wait_for_selector("#k-timer:not([hidden])", timeout=15000)
    page.wait_for_timeout(1200)
    page.screenshot(path=str(OUT / f"{tag}-10-cook.png"), full_page=True)
    t = page.inner_text("#k-time")
    if not t.startswith("0:2"):
        out.append(f"{tag}: cook timer shows {t!r}, expected about 0:2x")
    page.click("#k-exit")
    return out


def run(base: str) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    problems: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--autoplay-policy=no-user-gesture-required"])
        for name, vp in (("phone", {"width": 390, "height": 844}), ("desktop", {"width": 1280, "height": 820})):
            for scheme in ("light", "dark"):
                ctx = browser.new_context(viewport=vp, color_scheme=scheme, device_scale_factor=2 if name == "phone" else 1)
                page = ctx.new_page()
                errors: list[str] = []
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: errors.append(str(e)))
                tag = f"{name}-{scheme}"
                page.goto(base + "/", wait_until="networkidle")
                page.screenshot(path=str(OUT / f"{tag}-1-home.png"), full_page=True)
                page.click("[data-sample=story-1]")
                page.wait_for_selector("#confirm:not([hidden])", timeout=15000)
                page.screenshot(path=str(OUT / f"{tag}-2-confirm.png"), full_page=False)
                page.click("#c-yes")
                page.wait_for_selector("#player:not([hidden])", timeout=10000)
                page.wait_for_timeout(700)
                page.screenshot(path=str(OUT / f"{tag}-3-reading.png"), full_page=False)
                # fake audio is 0.5 s per part, so the story turns to page 2 on its own
                page.wait_for_url("**/?sample=story-2", timeout=20000)
                page.wait_for_selector(".block.now", timeout=10000)
                page.screenshot(path=str(OUT / f"{tag}-4-page2.png"), full_page=False)
                overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                if overflow > 0:
                    problems.append(f"{tag}: horizontal overflow {overflow}px")
                # last block must be reachable above the fixed player
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                page.wait_for_timeout(300)
                gap = page.evaluate("""() => { const b=[...document.querySelectorAll('.block')].pop();
                    const p=document.getElementById('player'); return p.getBoundingClientRect().top - b.getBoundingClientRect().bottom; }""")
                if gap < 0:
                    problems.append(f"{tag}: player covers the last block by {-gap}px")
                page.click("#r-new")
                page.click("#tab-link")
                page.fill("#url", "http://169.254.169.254/x")
                page.click("#panel-link button[type=submit]")
                page.wait_for_selector("#banner:not([hidden])", timeout=10000)
                msg = page.inner_text("#banner-text")
                page.screenshot(path=str(OUT / f"{tag}-5-error.png"), full_page=False)
                if "can't be opened" not in msg:
                    problems.append(f"{tag}: unexpected error text {msg!r}")
                if name == "phone" and scheme == "light":
                    problems += recipe_flow(page, base, tag)
                problems += [f"{tag}: console: {e}" for e in errors if "favicon" not in e and "400 (Bad Request)" not in e]  # the 400 is the blocked-address test above
                ctx.close()
        browser.close()
    print("UI CHECK:", "PASS" if not problems else "FAIL")
    for p in problems:
        print(" -", p)
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(run(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"))
