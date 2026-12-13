"""Anchors: every passage the narrator reads names the element on the page it came from,
so the overlay can light up the real text instead of a copy."""
import pathlib
import re

from conftest import GOLD, FakeGemini

from app.main import list_samples
from app.segmenter import ANCHOR_ATTR, segment_html, tag_blocks

HTML = """<!doctype html><html><body>
<div data-sutradhar-id="a1"><p data-sutradhar-id="a2">First paragraph is long enough to keep.</p>
Loose text that belongs to the outer div.
<p data-sutradhar-id="a3">Second <b>paragraph</b> here.</p></div>
<p data-sutradhar-id="bad id!">Bad ids are ignored.</p>
<p>No id at all.</p>
</body></html>"""


def test_segments_record_the_innermost_block_anchor():
    parts = segment_html(HTML)
    got = {s.text: s.anchor for s in parts.segments}
    assert got["First paragraph is long enough to keep."] == "a2"
    assert got["Loose text that belongs to the outer div."] == "a1"
    assert got["Second paragraph here."] == "a3"
    assert got["Bad ids are ignored."] == ""
    assert got["No id at all."] == ""


def test_tagging_changes_no_text_and_is_idempotent():
    for name, path in list_samples().items():
        raw = path.read_text(encoding="utf-8")
        once = tag_blocks(raw)
        assert tag_blocks(once) == once, name
        before = [(s.id, s.text, s.zone) for s in segment_html(raw).segments]
        after = [(s.id, s.text, s.zone) for s in segment_html(once).segments]
        assert before == after, name


def test_every_sample_segment_points_at_a_tagged_element():
    for name, path in list_samples().items():
        tagged = tag_blocks(path.read_text(encoding="utf-8"))
        ids = set(re.findall(ANCHOR_ATTR + r'="([^"]+)"', tagged))
        for seg in segment_html(tagged).segments:
            assert seg.anchor in ids, (name, seg.id, seg.text[:40])


def test_site_page_and_map_agree(make_client):
    for name, gold in GOLD.items():
        if name.startswith("_"):
            continue
        client, _ = make_client(gemini=FakeGemini(language=gold["language"]))
        page = client.get(f"/site/{name}")
        assert page.status_code == 200
        assert 'src="/overlay/sutradhar.js' in page.text and f'data-sample="{name}"' in page.text
        on_screen = set(re.findall(ANCHOR_ATTR + r'="([^"]+)"', page.text))
        res = client.post("/api/map", json={"source": "sample", "sample": name}).json()
        anchors = [p["anchor"] for b in res["blocks"] for p in b["parts"]]
        assert anchors and all(a in on_screen for a in anchors), name


def test_site_links_stay_inside_the_demo(make_client):
    client, _ = make_client()
    html = client.get("/site/story-1").text
    assert 'href="/site/story-2"' in html
    assert 'href="/samples/sample.css"' in html
    assert 'href="other-' not in html  # unknown sample links go nowhere


def test_unknown_site_is_a_plain_404(make_client):
    client, _ = make_client()
    r = client.get("/site/does-not-exist")
    assert r.status_code == 404
    assert "doesn't exist" in r.text
    assert client.get("/site", follow_redirects=False).headers["location"] == "/site/news-en"


def test_microphone_allowed_on_our_pages_only(make_client):
    client, _ = make_client()
    r = client.get("/site/recipe-en")
    assert "microphone=(self)" in r.headers["permissions-policy"]
    assert "script-src 'self'" in r.headers["content-security-policy"]


def test_root_lands_on_a_sample_site_and_old_links_work(make_client):
    client, _ = make_client()
    assert client.get("/", follow_redirects=False).headers["location"] == "/site/news-en"
    assert client.get("/?sample=recipe-en", follow_redirects=False).headers["location"] == "/site/recipe-en"
    assert client.get("/?sample=../../etc", follow_redirects=False).headers["location"] == "/site/news-en"
    assert "Read your own link" in client.get("/read").text
    assert "The narrator for any page" in client.get("/about").text


def test_pages_are_compressed_but_audio_is_not(make_client):
    client, _ = make_client()
    js = client.get("/overlay/sutradhar.js", headers={"Accept-Encoding": "gzip"})
    assert js.headers.get("content-encoding") == "gzip"
    page = client.post("/api/map", json={"source": "sample", "sample": "news-en"}).json()
    audio = client.post("/api/tts", json={"text": page["blocks"][0]["speak"], "lang": "en"}, headers={"Accept-Encoding": "gzip"})
    assert audio.status_code == 200 and "content-encoding" not in audio.headers


def test_site_skins_keep_the_anchors(make_client):
    client, _ = make_client()
    html = client.get("/site/news-en").text
    assert 'data-site="news"' in html and "/samples/skins.css" in html
    assert 'data-site="story"' in client.get("/site/story-2").text


def test_guide_cues_match_the_overlay_words():
    """Every cue the server may cache is a word the overlay really says (no stale entries)."""
    from app.main import GUIDE_CUES
    src = (pathlib.Path(__file__).resolve().parents[2] / "overlay" / "src" / "overlay.js").read_text(encoding="utf-8")
    words = [c for c in GUIDE_CUES if not c.isdigit()]
    missing = [c for c in words if f'"{c}"' not in src]
    assert not missing, missing


def test_any_unknown_page_gets_a_real_page_but_the_api_keeps_json(make_client):
    """FIX_ROUND_3 QA: a mistyped address showed raw JSON ({"detail":"Not Found"}) to people."""
    client, _ = make_client()
    r = client.get("/no-such-page")
    assert r.status_code == 404
    assert "text/html" in r.headers["content-type"] and "doesn't exist" in r.text and 'href="/read"' in r.text
    api = client.get("/api/no-such-endpoint")
    assert api.status_code == 404 and "application/json" in api.headers["content-type"]
