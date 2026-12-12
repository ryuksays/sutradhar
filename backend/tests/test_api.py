from conftest import GOLD, FakeGemini


def _text(res):
    return "\n".join(b["speak"] for b in res["blocks"])


def test_health_has_no_secrets(make_client):
    client, _ = make_client(api_key="AI" + "za" + "SyFAKEFAKE")
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert ("AI" + "za") not in str(body)
    assert "news-en" in body["samples"]


def test_samples_smart_mode_meet_gold(make_client):
    for name, gold in GOLD.items():
        if name.startswith("_"):
            continue
        client, fake = make_client(gemini=FakeGemini(language=gold["language"]))
        res = client.post("/api/map", json={"source": "sample", "sample": name}).json()
        assert res["mode"] == "smart", res
        text = _text(res)
        for phrase in gold["must_include"]:
            assert phrase in text, (name, phrase)
        for phrase in gold["must_exclude"]:
            assert phrase not in text, (name, phrase)
        assert (res["next"] or {}).get("sample") == gold["next"], name


def test_page_understood_once_then_cached(make_client):
    client, fake = make_client()
    first = client.post("/api/map", json={"source": "sample", "sample": "story-1"}).json()
    second = client.post("/api/map", json={"source": "sample", "sample": "story-1"}).json()
    assert len(fake.map_calls) == 1
    assert first["cached"] is False and second["cached"] is True
    assert first["blocks"] == second["blocks"]


def test_pasted_text_is_never_cached(make_client):
    client, fake = make_client()
    body = {"source": "text", "text": "A private note that is long enough to be a paragraph of text.\n\nSecond paragraph here, also long enough."}
    client.post("/api/map", json=body)
    client.post("/api/map", json=body)
    assert len(fake.map_calls) == 2


def test_gemini_outage_falls_back_to_basic_with_plain_notice(make_client):
    client, fake = make_client(gemini=FakeGemini("fail"))
    res = client.post("/api/map", json={"source": "sample", "sample": "news-en"}).json()
    assert res["mode"] == "basic"
    assert "basic mode" in res["notice"]
    assert len(fake.map_calls) == 2  # main model, then the second model, then stop
    assert "hunter2" not in _text(res)


def test_first_model_fails_second_succeeds(make_client):
    client, fake = make_client(gemini=FakeGemini("fail_first"))
    res = client.post("/api/map", json={"source": "sample", "sample": "story-1"}).json()
    assert res["mode"] == "smart" and len(fake.map_calls) == 2


def test_junk_model_output_is_not_trusted(make_client):
    client, _ = make_client(gemini=FakeGemini("junk"))
    res = client.post("/api/map", json={"source": "sample", "sample": "story-1"}).json()
    assert res["mode"] == "basic"
    assert res["next"]["sample"] == "story-2"


def test_daily_map_cap_switches_to_basic(make_client):
    client, fake = make_client(daily_map_cap=1)
    client.post("/api/map", json={"source": "text", "text": "One paragraph long enough to be read aloud by the narrator."})
    res = client.post("/api/map", json={"source": "text", "text": "Another paragraph long enough to be read aloud by the narrator."}).json()
    assert res["mode"] == "basic" and "limit" in res["notice"]
    assert len(fake.map_calls) == 1


def test_validation_errors_are_plain_words(make_client):
    client, _ = make_client()
    r = client.post("/api/map", json={"source": "sample", "sample": "news-en", "evil": 1})
    assert r.status_code == 400 and "unexpected field" in r.json()["error"]["message"]
    r = client.post("/api/map", json={"source": "bogus"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "BAD_INPUT"
    r = client.post("/api/map", json={"source": "sample", "sample": "../etc/passwd"})
    assert r.status_code == 400 and "doesn't exist" in r.json()["error"]["message"]
    r = client.post("/api/map", json={"source": "text", "text": "   "})
    assert r.status_code == 400
    r = client.post("/api/map", json={"source": "url", "url": "http://169.254.169.254/computeMetadata/v1/"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "FETCH_BLOCKED"


def test_text_over_limit_rejected(make_client):
    client, _ = make_client(max_text_chars=1000)
    r = client.post("/api/map", json={"source": "text", "text": "a " * 1000})
    assert r.status_code == 400 and "too long" in r.json()["error"]["message"]


def test_body_size_guard(make_client):
    client, _ = make_client()
    r = client.post("/api/map", content=b"x" * 10, headers={"content-length": "99999999", "content-type": "application/json"})
    assert r.status_code == 413


def test_page_with_no_text(make_client):
    client, _ = make_client()
    r = client.post("/api/map", json={"source": "html", "html": "<html><body><img src=x></body></html>"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "PAGE_EMPTY"


def test_extension_html_not_cached_and_password_safe(make_client):
    client, fake = make_client()
    html = ("<html><body><form><input type=password value=topsecret></form>"
            "<p>An article sent by the extension, long enough to count as content.</p></body></html>")
    for _ in range(2):
        res = client.post("/api/map", json={"source": "html", "html": html, "page_url": "https://mail.example/inbox"}).json()
        assert "topsecret" not in _text(res)
    assert len(fake.map_calls) == 2


def test_tts_returns_mp3_and_caches_only_public_text(make_client):
    client, fake = make_client()
    res = client.post("/api/map", json={"source": "sample", "sample": "story-1"}).json()
    block = res["blocks"][0]["speak"]
    r1 = client.post("/api/tts", json={"text": block})
    r2 = client.post("/api/tts", json={"text": block})
    assert r1.status_code == 200 and r1.headers["content-type"] == "audio/mpeg" and len(r1.content) > 100
    assert r2.headers["x-sutradhar-cache"] == "hit"
    assert len(fake.tts_calls) == 1
    client.post("/api/tts", json={"text": "Private pasted words."})
    client.post("/api/tts", json={"text": "Private pasted words."})
    assert len(fake.tts_calls) == 3


def test_tts_failure_is_plain_and_retryable(make_client):
    client, _ = make_client(gemini=FakeGemini("fail"))
    r = client.post("/api/tts", json={"text": "Hello there."})
    assert r.status_code == 503
    err = r.json()["error"]
    assert err["code"] == "TTS_UNAVAILABLE" and "browser" in err["message"] and err["retryable"]


def test_tts_bounds_and_voice_allowlist(make_client):
    client, _ = make_client(max_tts_chars=100)
    assert client.post("/api/tts", json={"text": "x" * 101}).status_code == 400
    assert client.post("/api/tts", json={"text": "hi", "voice": "Evil"}).status_code == 400
    assert client.post("/api/tts", json={"text": ""}).status_code == 400


def test_tts_daily_cap(make_client):
    client, _ = make_client(daily_tts_cap=1)
    assert client.post("/api/tts", json={"text": "one"}).status_code == 200
    r = client.post("/api/tts", json={"text": "two"})
    assert r.status_code == 429 and r.json()["error"]["code"] == "DAILY_CAP"


def test_ip_rate_limit(make_client):
    client, _ = make_client(ip_map_per_10min=2)
    for _ in range(2):
        client.post("/api/map", json={"source": "sample", "sample": "story-1"})
    r = client.post("/api/map", json={"source": "sample", "sample": "story-1"})
    assert r.status_code == 429 and r.json()["error"]["code"] == "RATE_LIMITED"


def test_security_headers(make_client):
    client, _ = make_client()
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-request-id"]


def test_offline_kill_switch_makes_no_gemini_calls(make_client):
    client, fake = make_client(backend="offline")
    res = client.post("/api/map", json={"source": "sample", "sample": "story-1"}).json()
    assert res["mode"] == "basic" and "switched off" in res["notice"]
    r = client.post("/api/tts", json={"text": "Hello."})
    assert r.status_code == 503 and "browser" in r.json()["error"]["message"]
    assert fake.map_calls == [] and fake.tts_calls == []


def test_junk_from_first_model_tries_second(make_client):
    client, fake = make_client(gemini=FakeGemini("junk"))
    client.post("/api/map", json={"source": "sample", "sample": "news-en"})
    assert len(fake.map_calls) == 2


def test_voice_chosen_by_language(make_client):
    client, fake = make_client(tts_voices={"en": "Kore", "hi": "Leda", "mr": "Orus", "other": "Kore"})
    client.post("/api/tts", json={"text": "नमस्ते", "lang": "hi"})
    client.post("/api/tts", json={"text": "नमस्कार", "lang": "mr"})
    assert [c[2] for c in fake.tts_calls] == ["Leda", "Orus"]


def test_first_block_is_short_for_fast_start(make_client):
    client, _ = make_client()
    res = client.post("/api/map", json={"source": "sample", "sample": "news-en"}).json()
    assert res["blocks"][0]["chars"] <= 400


class FakeChirp:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    async def speak(self, text, lang, voice):
        from app.cloudvoice import CloudVoiceError
        self.calls.append((lang, voice))
        if self.fail:
            raise CloudVoiceError("http 403: SERVICE_DISABLED")
        return b"\xff\xf3" + b"\x00" * 500


def _client_with_chirp(settings, gemini, chirp, **over):
    import dataclasses
    from fastapi.testclient import TestClient
    from app.main import create_app
    return TestClient(create_app(dataclasses.replace(settings, **over), gemini=gemini, cloud_voice=chirp))


def test_gemini_voice_refused_then_chirp_speaks_and_says_so(settings):
    chirp = FakeChirp()
    client = _client_with_chirp(settings, FakeGemini("fail"), chirp)
    r = client.post("/api/tts", json={"text": "नमस्ते दुनिया", "lang": "hi"})
    assert r.status_code == 200 and r.headers["x-sutradhar-model"] == "chirp3-hd"
    assert chirp.calls == [("hi", "Kore")]


def test_breaker_skips_failing_voices_fast(settings):
    gem, chirp = FakeGemini("fail"), FakeChirp(fail=True)
    client = _client_with_chirp(settings, gem, chirp)
    for _ in range(6):
        assert client.post("/api/tts", json={"text": "Hello there.", "lang": "en"}).status_code == 503
    # Gemini: 4 requests x 2 attempts x 2 models before its breaker opens; Chirp: 2 failures then open
    assert len(gem.tts_calls) == 16 and len(chirp.calls) == 2


def test_suggest_valid_empty_long_and_limit(make_client):
    client, _ = make_client()
    r = client.post("/api/suggest", json={"text": "Read PDFs too, please.", "name": "Judge"})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert client.post("/api/suggest", json={"text": "   "}).status_code == 400
    assert client.post("/api/suggest", json={"text": "x" * 1501}).status_code in (400, 422)
    assert client.post("/api/suggest", json={"text": "hi", "extra": 1}).status_code in (400, 422)
    codes = [client.post("/api/suggest", json={"text": f"idea {i}"}).status_code for i in range(6)]
    assert 429 in codes  # 5 per 10 minutes per address


def test_help_page_served(make_client):
    client, _ = make_client()
    r = client.get("/help")
    assert r.status_code == 200 and "What should Sutradhar do next" in r.text


def test_help_script_is_a_file_not_inline(make_client):
    client, _ = make_client()
    page = client.get("/help").text
    assert "<script>" not in page and 'src="/help.js"' in page  # our CSP blocks inline scripts
    assert client.get("/help.js").status_code == 200


def test_forged_forwarded_for_cannot_dodge_limits(make_client):
    client, _ = make_client()
    codes = [client.post("/api/suggest", json={"text": f"idea {i}"},
                         headers={"x-forwarded-for": f"10.0.0.{i}, 203.0.113.7"}).status_code for i in range(7)]
    assert 429 in codes  # the forged first entry changes every time; the real (last) one does not


def test_post_without_size_is_refused(make_client):
    client, _ = make_client()
    def body():
        yield b'{"text": "hi"}'
    r = client.post("/api/suggest", content=body(), headers={"content-type": "application/json"})
    assert r.status_code == 411
