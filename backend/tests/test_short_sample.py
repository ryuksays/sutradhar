"""Gold checks for the short two-page turn sample (short-1, short-2; night item 14)."""
from pathlib import Path

from app import pagemap
from app.segmenter import ANCHOR_ATTR, segment_html
from conftest import FakeGemini

SAMPLES = Path(__file__).resolve().parents[2] / "samples"

SHORT_GOLD = {
    "short-1": {
        "language": "en",
        "must_include": [
            "The Last Ferry from Alibag",
            "Mandwa jetty smelled of wet rope",
            "blue bicycle skidded around the banyan tree",
        ],
        "must_exclude": [
            "Waterproof ferry totes",
            "Monsoon on the Pier",
            "Devika",
            "uses cookies",
            "sample page made for",
        ],
        "next": "short-2",
    },
    "short-2": {
        "language": "en",
        "must_include": [
            "The Last Ferry from Alibag",
            "warm steel tiffin box",
            "hot ukadiche modak",
            "The End.",
        ],
        "must_exclude": [
            "Fresh coastal spices",
            "Monsoon on the Pier",
            "Sameer",
            "uses cookies",
            "sample page made for",
        ],
        "next": None,
    },
}


def test_short_samples_meet_gold_basic_and_smart(make_client):
    for name, gold in SHORT_GOLD.items():
        url = f"https://{pagemap.SAMPLE_HOST}/samples/{name}.html"
        parts = segment_html((SAMPLES / f"{name}.html").read_text(encoding="utf-8"), url)
        sel = pagemap.heuristic_selection(parts, url)
        basic = pagemap.assemble(parts, sel, mode="basic", notice=None, cached=False, max_tts_chars=1500, map_id="t")
        client, _ = make_client(gemini=FakeGemini(language="en"))
        smart = client.post("/api/map", json={"source": "sample", "sample": name}).json()
        for res in (basic, smart):
            text = "\n".join(b["speak"] for b in res["blocks"])
            words = len(text.split())
            assert 90 <= words <= 180, (name, words)
            for phrase in gold["must_include"]:
                assert phrase in text, (name, phrase)
            for phrase in gold["must_exclude"]:
                assert phrase not in text, (name, phrase)
            assert (res["next"] or {}).get("sample") == gold["next"], name
            assert res["language"] == gold["language"]


def test_short_samples_served_and_tagged(make_client):
    import re
    client, _ = make_client()
    for name in ("short-1", "short-2"):
        page = client.get(f"/site/{name}")
        assert page.status_code == 200
        assert f'data-sample="{name}"' in page.text
        on_screen = set(re.findall(ANCHOR_ATTR + r'="([^"]+)"', page.text))
        res = client.post("/api/map", json={"source": "sample", "sample": name}).json()
        anchors = [p["anchor"] for b in res["blocks"] for p in b["parts"]]
        assert anchors and all(a in on_screen for a in anchors), name
    assert 'href="/site/short-2"' in client.get("/site/short-1").text
    assert 'href="/site/short-1"' in client.get("/site/short-2").text
