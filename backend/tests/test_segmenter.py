from pathlib import Path

from app.segmenter import segment_html, segment_text, split_long

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def test_password_form_and_input_values_never_collected():
    parts = segment_html((SAMPLES / "news-en.html").read_text(encoding="utf-8"), "https://x.test/a")
    blob = " ".join(s.text for s in parts.segments)
    assert "hunter2" not in blob
    assert "reader@example.com" not in blob
    assert "Password" not in blob  # the whole login form is dropped


def test_scripts_styles_hidden_skipped():
    html = """<html><body><script>alert('x')</script><style>p{}</style>
    <p hidden>secret one</p><p style="display:none">secret two</p><div aria-hidden="true">secret three</div>
    <p>Visible paragraph with enough letters.</p></body></html>"""
    parts = segment_html(html, "https://x.test/")
    texts = [s.text for s in parts.segments]
    assert texts == ["Visible paragraph with enough letters."]


def test_zones_and_links_and_rel_next():
    parts = segment_html((SAMPLES / "story-1.html").read_text(encoding="utf-8"),
                         "https://sample.sutradhar/samples/story-1.html")
    zones = {s.zone for s in parts.segments}
    assert {"nav", "comments", "aside", "footer", "ad"} <= zones
    rel_next = [link for link in parts.links if link.rel == "next"]
    assert rel_next and rel_next[0].url == "https://sample.sutradhar/samples/story-2.html"
    assert all(link.url.startswith("https://") for link in parts.links)


def test_devanagari_preserved_and_ids_sequential():
    parts = segment_html((SAMPLES / "article-mr.html").read_text(encoding="utf-8"), "https://x.test/")
    assert any("सह्याद्री" in s.text for s in parts.segments)
    assert [s.id for s in parts.segments] == [f"s{i}" for i in range(1, len(parts.segments) + 1)]
    assert parts.lang_attr == "mr"


def test_inline_text_in_divs_becomes_segments():
    html = "<html><body><div>First line of a div story that has <b>bold</b> words.<br>Second line.</div></body></html>"
    parts = segment_html(html, "")
    assert parts.segments[0].text == "First line of a div story that has bold words. Second line."


def test_split_long_respects_limit_and_danda():
    text = ("यह एक वाक्य है। " * 200).strip()
    pieces = split_long(text, 300)
    assert all(len(p) <= 300 for p in pieces)
    assert "".join(pieces).replace(" ", "") == text.replace(" ", "")


def test_split_long_hard_cuts_giant_sentence():
    text = "word " * 1000
    pieces = split_long(text.strip(), 200)
    assert all(len(p) <= 200 for p in pieces)


def test_segment_cap_marks_truncated():
    html = "<html><body>" + "".join(f"<p>Paragraph number {i} with text.</p>" for i in range(100)) + "</body></html>"
    parts = segment_html(html, "", max_segments=10)
    assert len(parts.segments) == 10 and parts.truncated


def test_deep_nesting_does_not_crash():
    html = "<div>" * 5000 + "Deep text that is long enough to keep." + "</div>" * 5000
    parts = segment_html(f"<html><body>{html}</body></html>", "")
    assert isinstance(parts.segments, list)  # bounded walk, no recursion error


def test_plain_text_paragraphs():
    parts = segment_text("Para one line one\nline two.\n\n\nPara two.\n\n   \n")
    assert [s.text for s in parts.segments] == ["Para one line one line two.", "Para two."]


def test_dangerous_link_schemes_dropped():
    html = '<html><body><a href="javascript:alert(1)">Next</a><a href="file:///etc/passwd">Next</a><a href="/ok">Next</a></body></html>'
    parts = segment_html(html, "https://x.test/p/1")
    assert [link.url for link in parts.links] == ["https://x.test/ok"]
