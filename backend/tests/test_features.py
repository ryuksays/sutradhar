from pathlib import Path

import pytest

from app import pagemap
from app.segmenter import segment_html
from conftest import FakeGemini

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def _parts(name):
    url = f"https://{pagemap.SAMPLE_HOST}/samples/{name}.html"
    return segment_html((SAMPLES / f"{name}.html").read_text(encoding="utf-8"), url), url


@pytest.mark.parametrize("text,secs", [("Sauté on medium flame for 3 minutes, until soft", 180),
                                       ("Rinse for about 30 seconds", 30), ("Bake 1.5 hours", 5400),
                                       ("Cook for 8 to 10 minutes", 480), ("5 मिनट तक पकाएँ", 300),
                                       ("10 मिनिटे शिजवा", 600), ("Stir well", 0), ("Rest 99 hours", 7200)])
def test_parse_seconds(text, secs):
    assert pagemap.parse_seconds(text) == secs


def test_basic_mode_finds_recipe_steps_timers_and_checks():
    parts, url = _parts("recipe-en")
    sel = pagemap.heuristic_selection(parts, url)
    res = pagemap.assemble(parts, sel, mode="basic", notice=None, cached=False, max_tts_chars=1500, map_id="t")
    cook = res["cook"]
    assert len(cook["ingredients"]) == 9 and cook["ingredients"][0].startswith("2 cups thick poha")
    assert len(cook["steps"]) == 6
    sautee = cook["steps"][2]
    assert sautee["seconds"] == 180 and sautee["check"] == "until the onion turns soft and translucent"
    covered = cook["steps"][4]
    assert covered["seconds"] == 120 and "hot and fluffy" in covered["check"]
    assert [s["title"] for s in res["sections"]] == ["Ingredients", "Method", "Notes"]


def test_sections_point_at_blocks_that_start_with_their_heading():
    parts, url = _parts("reference-en")
    sel = pagemap.heuristic_selection(parts, url)
    res = pagemap.assemble(parts, sel, mode="basic", notice=None, cached=False, max_tts_chars=1500, map_id="t")
    for sec in res["sections"]:
        assert res["blocks"][sec["block"]]["parts"][0]["text"] == sec["title"]
    assert "References" not in [s["title"] for s in res["sections"]]


def test_model_check_text_must_be_the_pages_own_words():
    parts, url = _parts("recipe-en")
    sid = next(s.id for s in parts.segments if s.text.startswith("Add the curry leaves"))
    sid2 = next(s.id for s in parts.segments if s.text.startswith("Cover and cook"))
    data = {"content_ids": [sid, sid2], "next_link_id": "", "next_confidence": 0, "language": "en", "topic": "t",
            "summary": "", "page_kind": "recipe_or_how_to", "sections": [], "materials_ids": [],
            "steps": [{"id": sid, "seconds": 180, "check": "until the onion turns soft and translucent"},
                      {"id": sid2, "seconds": 120, "check": "until it smells amazing"}]}
    sel = pagemap.validate_selection(data, parts, url)
    assert sel.steps[0]["check"] == "until the onion turns soft and translucent"
    assert sel.steps[1]["check"] == ""  # invented words are dropped


def test_non_recipe_pages_have_no_cook_mode():
    parts, url = _parts("news-en")
    sel = pagemap.heuristic_selection(parts, url)
    assert pagemap.assemble(parts, sel, mode="basic", notice=None, cached=False, max_tts_chars=1500, map_id="t")["cook"] is None


def test_summary_endpoint_labels_generated_text(make_client):
    client, fake = make_client()
    r = client.post("/api/summary", json={"page": {"source": "sample", "sample": "news-en"}}).json()
    assert r["summary"].startswith("This is a short test summary")
    assert "not the page's own words" in r["label"]


def test_summary_unavailable_is_plain(make_client):
    client, _ = make_client(gemini=FakeGemini("fail"))
    r = client.post("/api/summary", json={"page": {"source": "sample", "sample": "news-en"}})
    assert r.status_code == 503 and "whole page" in r.json()["error"]["message"]


def test_focus_smart_reads_only_matching_parts(make_client):
    client, _ = make_client()
    r = client.post("/api/focus", json={"page": {"source": "sample", "sample": "recipe-en"}, "ask": "mustard seeds"}).json()
    text = " ".join(b["speak"] for b in r["blocks"])
    assert r["focus"]["found"] and "mustard seeds" in text and "Rinse the poha" not in text


def test_focus_basic_pulls_whole_section_by_heading(make_client):
    client, _ = make_client(gemini=FakeGemini("fail"))
    r = client.post("/api/focus", json={"page": {"source": "sample", "sample": "recipe-en"}, "ask": "just the ingredients"}).json()
    text = " ".join(b["speak"] for b in r["blocks"])
    assert r["focus"]["mode"] == "basic" and "2 cups thick poha" in text and "Rinse the poha" not in text


def test_focus_not_found_says_so(make_client):
    client, _ = make_client(gemini=FakeGemini("fail"))
    r = client.post("/api/focus", json={"page": {"source": "sample", "sample": "news-en"}, "ask": "quantum chromodynamics"}).json()
    assert r["focus"]["found"] is False and "couldn't find" in r["focus"]["message"]


def test_focus_rejects_empty_and_long_asks(make_client):
    client, _ = make_client()
    assert client.post("/api/focus", json={"page": {"source": "sample", "sample": "news-en"}, "ask": "  "}).status_code == 400
    assert client.post("/api/focus", json={"page": {"source": "sample", "sample": "news-en"}, "ask": "x" * 201}).status_code == 400
