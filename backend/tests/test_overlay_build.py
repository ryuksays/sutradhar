"""The overlay is built from one token source; these keep the built files honest."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_built_files_are_current_and_contrast_passes():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_overlay.py"), "--check"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_extension_gets_the_same_overlay():
    assert (ROOT / "web" / "overlay" / "sutradhar.js").read_bytes() == (ROOT / "extension" / "sutradhar.js").read_bytes()


def test_overlay_never_builds_html_from_page_text():
    """innerHTML is used only for our own static icons; page text always goes in as text."""
    js = (ROOT / "overlay" / "src" / "overlay.js").read_text(encoding="utf-8")
    for m in re.finditer(r"\bhtml:\s*([^,}\n]+)", js):
        value = m.group(1).strip()
        assert value.startswith(("ICON.", "BEAD(")), f"html: {value}"
    for m in re.finditer(r"\.innerHTML\s*=\s*([^;\n]+)", js):
        value = m.group(1).strip()
        if value == "v" and 'else if (k === "html") n.innerHTML = v;' in js:
            continue  # the h() helper: its html: callers are checked above
        assert re.fullmatch(r"[\w.\s?:()]+", value) and "ICON." in value, f"innerHTML = {value}"
    assert "eval(" not in js and "new Function" not in js


def test_no_hardcoded_colours_in_overlay_css():
    """Constitution §5: every colour comes from a token (the select chevron is an inline SVG image)."""
    css = (ROOT / "overlay" / "src" / "overlay.css").read_text(encoding="utf-8")
    css = re.sub(r'url\("data:image/svg\+xml[^"]*"\)', "", css)
    raw = re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", css)
    assert not raw, raw
