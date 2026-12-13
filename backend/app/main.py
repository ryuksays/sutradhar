"""HTTP API and static files. Run: uvicorn app.main:app (from backend/)."""
from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
from datetime import datetime, timezone
import logging
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import pagemap
from .audio import AudioError, encode_for_browser
from .cloudvoice import LOCALE, Breaker, ChirpVoice, CloudVoiceError
from .config import ALLOWED_VOICES, Settings, load_settings
from .errors import (AppError, bad_input, daily_cap_reached, page_empty, rate_limited,
                     tts_unavailable)
from .fetcher import Resolver, fetch_page, system_resolver
from .gemini import GeminiError, GeminiPort, GenAIGemini, OfflineGemini, call_with_fallback
from .segmenter import PageParts, segment_html, segment_text, tag_blocks
from .store import Budget, Cache, IpLimiter, MemoryLRU

VERSION = "0.1.0"
ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = ROOT / "samples"
WEB_DIR = ROOT / "web"
MAX_BODY_BYTES = 2_200_000
TTS_CHAR_UNITS_PER_DAY = 66  # x 500 characters (33,000/day, under 1M in a 30-day month): keeps Chirp HD inside its free monthly tier
_SAMPLE_NAME = re.compile(r"^[a-z0-9][a-z0-9\-]{0,40}$")
_LOCAL_HREF = re.compile(r'href="([a-z0-9][a-z0-9\-]{0,40})\.html"')
OVERLAY_JS = WEB_DIR / "overlay" / "sutradhar.js"
SKINS = {"news-en": "news", "story": "story", "recipe-en": "recipe", "article-hi": "hindi", "article-mr": "marathi",
         "forum-en": "forum", "reference-en": "wiki", "workout-en": "workout", "breathing-en": "breathing",
         "sleep-hi": "sleep"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        msg = record.getMessage()
        try:
            payload = json.loads(msg) if msg.startswith("{") else {"message": msg}
        except json.JSONDecodeError:
            payload = {"message": msg}
        payload.setdefault("severity", record.levelname)
        payload.setdefault("logger", record.name)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def _setup_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)


log = logging.getLogger("sutradhar.api")


class MapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["url", "text", "html", "sample"]
    url: str | None = Field(default=None, max_length=4096)
    text: str | None = Field(default=None, max_length=200_000)
    html: str | None = Field(default=None, max_length=3_000_000)
    page_url: str | None = Field(default=None, max_length=4096)
    sample: str | None = Field(default=None, max_length=64)


class SummaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: MapRequest


class FocusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: MapRequest
    ask: str = Field(min_length=1, max_length=200)


# Fixed spoken cues of the guided mode (overlay K_TEXT). Keep in step with overlay/src/overlay.js; a test checks it.
GUIDE_CUES = frozenset(
    [str(n) for n in range(1, 101)]
    + ["Get ready.", "Ready… and go.", "Time.", "Halfway.", "Down", "Up", "Hold", "Last one.", "Breathe in", "Breathe out", "Switch sides.", "Slower.", "Faster.",
       "तैयार हो जाइए।", "तैयार… और शुरू।", "समय पूरा।", "आधा हो गया।", "नीचे", "ऊपर", "रुकिए", "आख़िरी बार।", "साँस अंदर", "साँस बाहर", "अब दूसरी तरफ़।", "धीरे।", "तेज़।",
       "तयार व्हा.", "तयार… आणि सुरू.", "वेळ पूर्ण.", "अर्धे झाले.", "खाली", "वर", "थांबा", "शेवटचा.", "श्वास आत", "श्वास बाहेर", "आता दुसरी बाजू.", "हळू.", "जलद."])


class SuggestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=1_500)
    name: str = Field(default="", max_length=60)


class TtsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=3_000)
    lang: Literal["en", "hi", "mr", "other"] = "other"
    voice: str | None = Field(default=None, max_length=32)


def _client_ip(request: Request) -> str:
    # Cloud Run's front end APPENDS the real client address; anything before it was written by the client and can be
    # forged to dodge the per-address limits. So the last entry is the one we trust.
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[-1].strip() if fwd else (request.client.host if request.client else "?"))[:64]


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def list_samples() -> dict[str, Path]:
    if not SAMPLES_DIR.is_dir():
        return {}
    return {p.stem: p for p in sorted(SAMPLES_DIR.glob("*.html")) if _SAMPLE_NAME.match(p.stem)}


def create_app(settings: Settings | None = None, *, gemini: GeminiPort | None = None,
               cache: Cache | None = None, budget: Budget | None = None,
               resolver: Resolver = system_resolver, transport=None, cloud_voice=None) -> FastAPI:
    _setup_logging()
    settings = settings or load_settings()
    if gemini is None:
        if settings.backend == "fake":
            raise RuntimeError("SUTRADHAR_BACKEND=fake needs an injected Gemini adapter (tests only)")
        gemini = OfflineGemini() if settings.backend == "offline" else GenAIGemini(settings)
    cache = cache or Cache(settings.cache_bucket)
    budget = budget or Budget({"map": settings.daily_map_cap, "tts": settings.daily_tts_cap, "suggest": 200,
                              "tts_chars_500": TTS_CHAR_UNITS_PER_DAY},
                              settings.cache_bucket)
    if cloud_voice is None and settings.backend in ("vertex", "apikey"):
        cloud_voice = ChirpVoice(timeout_s=settings.tts_timeout_s)
    gemini_breaker = Breaker(threshold=4, cooldown_s=90)
    chirp_breaker = Breaker(threshold=2, cooldown_s=300)
    limiter = IpLimiter({"map": settings.ip_map_per_10min, "tts": settings.ip_tts_per_10min, "suggest": 5})
    # Hashes of text that came from public pages ("pub") or our own samples ("sample").
    # Only these may have their audio reused; only sample audio is ever written to storage.
    public_text = MemoryLRU(max_items=20_000, max_bytes=8 * 1024 * 1024)
    samples = list_samples()
    # Our own sample pages, tagged once: the page served at /site/<name> and the page read by
    # /api/map for that sample are the same string, so every anchor names an element on screen.
    tagged = {name: tag_blocks(path.read_text(encoding="utf-8")) for name, path in samples.items()}
    overlay_v = hashlib.sha256(OVERLAY_JS.read_bytes()).hexdigest()[:10] if OVERLAY_JS.is_file() else "0"

    def demo_page(name: str) -> str:
        """A sample site as a visitor sees it: links between our samples stay on /site, unknown
        sample links go nowhere, and the Sutradhar overlay script is added at the end of the body."""
        skin = SKINS.get(name.split("-")[0] if name.startswith("story-") else name, "")
        html = tagged[name].replace('href="sample.css"', 'href="/samples/sample.css"><link rel="stylesheet" href="/samples/skins.css"', 1)
        html = html.replace("<body", f'<body data-site="{skin}"', 1) if skin else html
        html = _LOCAL_HREF.sub(lambda m: f'href="/site/{m.group(1)}"' if m.group(1) in samples else 'href="#"', html)
        tag = (f'<script src="/overlay/sutradhar.js?v={overlay_v}" data-mode="demo" '
               f'data-sample="{name}" defer></script>')
        html = html.replace("</head>", '<link rel="icon" href="/icon.svg" type="image/svg+xml"></head>', 1)
        return html.replace("</body>", tag + "</body>", 1) if "</body>" in html else html + tag

    app = FastAPI(title="Sutradhar", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        rid = request.headers.get("x-cloud-trace-context", "").split("/")[0][:32] or uuid.uuid4().hex[:16]
        request.state.rid = rid
        start = time.perf_counter()
        declared = request.headers.get("content-length")
        if request.method == "POST" and not declared:
            # No declared size (chunked upload): refuse rather than read an unbounded body.
            resp = _err(AppError("LENGTH_REQUIRED", 411, "The request had no size, so it was refused. Please try again."), rid)
        elif declared and (not declared.isdigit() or int(declared) > MAX_BODY_BYTES):
            resp = _err(AppError("TOO_LARGE", 413, "That's too much text to send at once. Please send a shorter page."), rid)
        else:
            try:
                resp = await call_next(request)
            except Exception:  # noqa: BLE001 - last line of defence; logged with stack
                log.exception(json.dumps({"event": "unhandled", "rid": rid, "path": request.url.path}))
                resp = _err(AppError("INTERNAL", 500, "Something went wrong on our side. Please try again."), rid)
        resp.headers["X-Request-Id"] = rid
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=()"
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
            log.info(json.dumps({"event": "request", "rid": rid, "path": request.url.path,
                                 "status": resp.status_code, "ms": round((time.perf_counter() - start) * 1000)}))
        else:
            resp.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob: data:; style-src 'self'; "
                "script-src 'self'; connect-src 'self'; manifest-src 'self'; frame-ancestors 'none'; "
                "base-uri 'none'; form-action 'self'")
        return resp

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        log.info(json.dumps({"event": "app_error", "rid": getattr(request.state, "rid", ""), "code": exc.code}))
        return _err(exc, getattr(request.state, "rid", ""))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        # A mistyped page address gets a real page with a way back, not raw JSON; the API keeps JSON.
        if exc.status_code == 404 and not request.url.path.startswith("/api"):
            return HTMLResponse(NOT_FOUND_PAGE, status_code=404)
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(p) for p in first.get("loc", [])[1:]) or "request"
        kind = first.get("type", "")
        if kind == "extra_forbidden":
            msg = f"The request has an unexpected field ({field})."
        elif "too_long" in kind:
            msg = f"The {field} is too long."
        elif kind in ("missing", "literal_error", "string_too_short"):
            msg = f"The {field} is missing or not one of the allowed values."
        else:
            msg = f"The {field} isn't valid."
        return _err(bad_input(msg), getattr(request.state, "rid", ""))

    @app.get("/api/health")
    async def health():
        return {"ok": True, "version": VERSION, "backend": settings.backend,
                "map_models": [m for m in settings.map_models if m],
                "tts_models": [m for m in settings.tts_models if m],
                "samples": sorted(samples)}

    @app.get("/api/limits")
    async def limits():
        return {"remaining_today": await budget.remaining()}

    map_breaker = Breaker(threshold=4, cooldown_s=60)
    summaries = MemoryLRU(max_items=500, max_bytes=4 * 1024 * 1024)

    async def _understand(req: MapRequest, rid: str):
        """Segment the page and get a reading plan. Returns (parts, page_url, cacheable, selection, result)."""
        parts, page_url, cacheable = await _parts_for(req)
        if not parts.segments:
            raise page_empty()
        key = pagemap.cache_key(parts, settings.map_models[0])
        map_id = key[:16]
        sel = None
        mode, notice, cached = "smart", None, False
        raw = await cache.get(f"pagemap/v1/{key}.json") if cacheable else None
        if raw:
            try:
                sel = pagemap.validate_selection(json.loads(raw), parts, page_url)
                cached = sel is not None
            except (json.JSONDecodeError, TypeError, ValueError):
                sel = None
        if sel is None:
            if settings.backend == "offline":
                mode, notice = "basic", "Smart reading is switched off right now, so I'm using basic mode."
            elif not map_breaker.allow():
                mode, notice = "basic", "Smart reading isn't available right now, so I'm using basic mode."
            elif not await budget.take("map"):
                mode, notice = "basic", daily_cap_reached("map").message
            else:
                prompt = pagemap.build_prompt(parts, page_url)
                # Each model gets one try; an error OR an answer that fails validation moves to the next.
                for model in (m for m in settings.map_models if m):
                    try:
                        data, _ = await call_with_fallback((model,), "page_map", gemini, prompt,
                                                           settings.map_timeout_s)
                    except GeminiError:
                        continue
                    sel = pagemap.validate_selection(data, parts, page_url)  # type: ignore[arg-type]
                    if sel is not None:
                        break
                    log.warning(json.dumps({"event": "map_invalid", "model": model, "map_id": map_id}))
                if sel is None:
                    map_breaker.fail()
                    mode = "basic"
                    notice = "Smart reading isn't available right now, so I'm using basic mode. It may read a few extra bits."
                else:
                    map_breaker.ok()
                    if cacheable:
                        await cache.put(f"pagemap/v1/{key}.json", pagemap.selection_to_cache(sel), "application/json")
            if sel is None:
                sel = pagemap.heuristic_selection(parts, page_url)
        result = pagemap.assemble(parts, sel, mode=mode, notice=notice, cached=cached,
                                  max_tts_chars=settings.max_tts_chars, map_id=map_id)
        if cacheable:
            tag = b"sample" if req.source == "sample" else b"pub"
            for spoken in [result["confirm_line"]] + [b["speak"] for b in result["blocks"]]:
                public_text.put(_hash(spoken), tag)
        host = urlsplit(page_url).netloc if page_url.startswith("http") else req.source
        log.info(json.dumps({"event": "map", "rid": rid, "source": req.source,
                             "host_hash": _hash(host), "mode": mode, "cached": cached,
                             "segments": len(parts.segments), "blocks": len(result["blocks"]),
                             "lang": result["language"], "has_next": bool(result["next"]),
                             "sections": len(result["sections"]), "cook": bool(result["cook"])}))
        return parts, page_url, cacheable, sel, result

    @app.post("/api/map")
    async def map_page(req: MapRequest, request: Request):
        if not limiter.allow("map", _client_ip(request)):
            raise rate_limited()
        return (await _understand(req, request.state.rid))[4]

    @app.post("/api/summary")
    async def summary(req: SummaryRequest, request: Request):
        if not limiter.allow("map", _client_ip(request)):
            raise rate_limited()
        parts, _, cacheable, sel, result = await _understand(req.page, request.state.rid)
        unavailable = AppError("SUMMARY_UNAVAILABLE", 503, "A summary needs Gemini, which isn't answering right now. You can still listen to the whole page.", retryable=True)
        skey = f"{result['map_id']}|{settings.map_models[0]}"
        if cacheable and (hit := summaries.get(skey)):
            text = hit.decode()
        else:
            if settings.backend == "offline" or not map_breaker.allow() or not await budget.take("map"):
                raise unavailable
            by_id = {s.id: s for s in parts.segments}
            body = "\n\n".join(by_id[i].text for i in sel.content_ids if i in by_id)[:24_000]
            lang_name = {"en": "English", "hi": "Hindi", "mr": "Marathi"}.get(result["language"], "the content's own language")
            prompt = f"LANGUAGE: {lang_name}\nCONTENT:\n{body}"
            text = ""
            for model in (m for m in settings.map_models if m):
                try:
                    data, _ = await call_with_fallback((model,), "ask_json", gemini, pagemap.SUMMARY_SYSTEM_REF[0],
                                                       prompt, pagemap.SUMMARY_SYSTEM_REF[1], settings.map_timeout_s)
                except GeminiError:
                    continue
                text = re.sub(r"\s+", " ", str(data.get("summary") or "")).strip()  # type: ignore[union-attr]
                if 20 <= len(text) <= 1_400:
                    break
                text = ""
            if not text:
                map_breaker.fail()
                raise unavailable
            if cacheable:
                summaries.put(skey, text.encode())
                public_text.put(_hash(text), b"pub")
        return {"summary": text, "language": result["language"], "topic": result["topic"],
                "label": "Summary by Gemini, not the page's own words."}

    @app.post("/api/focus")
    async def focus(req: FocusRequest, request: Request):
        if not limiter.allow("map", _client_ip(request)):
            raise rate_limited()
        ask = re.sub(r"\s+", " ", req.ask).strip()
        if not ask:
            raise bad_input("Please say what you'd like to hear.")
        parts, page_url, cacheable, sel, result = await _understand(req.page, request.state.rid)
        by_id = {s.id: s for s in parts.segments}
        content = [by_id[i] for i in sel.content_ids if i in by_id]
        ids: list[str] = []
        note, found, how = "", False, "basic"
        if settings.backend != "offline" and map_breaker.allow() and await budget.take("map"):
            lines = [f"REQUEST: {ask[:200]}", "SEGMENTS:"] + [f"{s.id} [{s.tag}] {s.text[:500]}" for s in content]
            for model in (m for m in settings.map_models if m):
                try:
                    data, _ = await call_with_fallback((model,), "ask_json", gemini, pagemap.FOCUS_SYSTEM_REF[0],
                                                       "\n".join(lines)[:60_000], pagemap.FOCUS_SYSTEM_REF[1],
                                                       settings.map_timeout_s)
                except GeminiError:
                    continue
                allowed = {s.id for s in content}
                picked = [i for i in pagemap._expand_ids(data.get("ids") or [], {s.id: n for n, s in enumerate(parts.segments)})  # type: ignore[union-attr]
                          if i in allowed]
                order = {s.id: n for n, s in enumerate(content)}
                ids = sorted(picked, key=lambda i: order[i])
                found = bool(data.get("found")) and bool(ids)  # type: ignore[union-attr]
                note = pagemap._clean_phrase(data.get("note"), 80)  # type: ignore[union-attr]
                how = "smart"
                break
        if how == "basic":
            ids, found = pagemap.keyword_focus(content, ask)
        if not found:
            return {"focus": {"ask": ask, "found": False, "note": "", "mode": how,
                              "message": "I couldn't find that on this page. You can listen to all of it instead."}}
        focused = dataclasses.replace(sel, content_ids=ids, sections=[], steps=[], materials_ids=[])
        res = pagemap.assemble(parts, focused, mode=result["mode"], notice=None, cached=False,
                               max_tts_chars=settings.max_tts_chars, map_id=result["map_id"])
        if cacheable:
            for b in res["blocks"]:
                public_text.put(_hash(b["speak"]), b"pub")
        res["focus"] = {"ask": ask, "found": True, "note": note or f"only: {ask}", "mode": how}
        return res

    async def _parts_for(req: MapRequest) -> tuple[PageParts, str, bool]:
        """Returns (parts, page_url, cacheable). Only anonymous public content is cacheable."""
        if req.source == "sample":
            name = (req.sample or "").strip()
            if name not in samples:
                raise bad_input("That sample page doesn't exist.")
            html = tagged[name]
            url = f"https://{pagemap.SAMPLE_HOST}/samples/{name}.html"
            return segment_html(html, url, max_segments=settings.max_segments, max_links=settings.max_links), url, True
        if req.source == "url":
            if not req.url:
                raise bad_input("Please give a web address to read.")
            fetched = await fetch_page(req.url.strip(), max_len=settings.max_url_len,
                                       max_bytes=settings.max_fetch_bytes, max_redirects=settings.max_redirects,
                                       timeout_s=settings.fetch_timeout_s, resolver=resolver, transport=transport)
            if fetched.content_type.startswith("text/plain"):
                return segment_text(fetched.text, max_segments=settings.max_segments), fetched.final_url, True
            return (segment_html(fetched.text, fetched.final_url, max_segments=settings.max_segments,
                                 max_links=settings.max_links), fetched.final_url, True)
        if req.source == "text":
            text = (req.text or "").strip()
            if not text:
                raise bad_input("Please paste some text to read.")
            if len(text) > settings.max_text_chars:
                raise bad_input(f"That text is too long. Please paste up to {settings.max_text_chars:,} characters.")
            return segment_text(text, max_segments=settings.max_segments), "", False
        html = req.html or ""
        if not html.strip():
            raise bad_input("The page sent was empty.")
        if len(html.encode("utf-8", errors="ignore")) > settings.max_html_bytes:
            raise bad_input("That page is too large to read in this demo.")
        page_url = (req.page_url or "").strip()
        if page_url and not page_url.startswith(("http://", "https://")):
            page_url = ""
        return (segment_html(html, page_url[: settings.max_url_len], max_segments=settings.max_segments,
                             max_links=settings.max_links), page_url, False)

    @app.post("/api/tts")
    async def tts(req: TtsRequest, request: Request):
        text = req.text.strip()
        if not text:
            raise bad_input("There's no text to read.")
        if len(text) > settings.max_tts_chars:
            raise bad_input(f"Each piece to read must be {settings.max_tts_chars:,} characters or fewer.")
        voice = req.voice or settings.tts_voices.get(req.lang) or settings.tts_voices["other"]
        if voice not in ALLOWED_VOICES:
            raise bad_input("That voice isn't available.")
        origin = public_text.get(_hash(text))
        public = origin is not None
        # The guide's fixed cues ("Down", "Breathe in", rep numbers) are cached too: they repeat for everyone and carry
        # nothing private. Any other text that is not from a public page is never cached (pasted words stay private).
        cacheable = public or text in GUIDE_CUES
        # Our own sample pages and the guide's fixed cues are public and repeat for everyone: keep them in storage (any voice),
        # so they survive restarts and are never paid for twice. Everything else stays in memory only.
        place = "audio/sample/v1" if (origin == b"sample" or text in GUIDE_CUES) else "audio/mem/v1"
        akey = f"{place}/{hashlib.sha256(f'{settings.tts_models[0]}|{voice}|{settings.tts_style}|{text}'.encode()).hexdigest()}.mp3"
        # The Chirp voice depends on the language (a digit "5" is "five" in en-IN, "पाँच" in hi-IN): key it by language.
        ckey = akey.replace("/v1/", f"/v1/chirp-{req.lang}-", 1)
        if cacheable:
            for key, label in ((akey, "gemini"), (ckey, "chirp3-hd")):
                hit = await cache.get(key)
                if hit:
                    return Response(hit, media_type="audio/mpeg",
                                    headers={"X-Sutradhar-Cache": "hit", "X-Sutradhar-Model": label})
        # Stored clips cost nothing, so only new speech counts against the per-address limit.
        if not limiter.allow("tts", _client_ip(request)):
            raise rate_limited()
        if settings.backend == "offline":
            raise tts_unavailable()
        if not await budget.take("tts"):
            raise daily_cap_reached("tts")
        # Zero-spend guard: Chirp HD is free for the first 1 million characters a month (Google pricing, 13 Dec 2026).
        # New speech is capped at 66 units of 500 characters a day (33,000/day, about 990,000 in a 30-day month), so the free tier
        # is never exceeded. Stored clips never reach this line.
        units = min(6, -(-len(text) // 500)) if settings.backend in ("vertex", "apikey") else 0  # real paid voices only
        for _ in range(units):
            if not await budget.take("tts_chars_500"):
                raise daily_cap_reached("tts")
        audio, ctype, model = b"", "", ""
        if gemini_breaker.allow():
            # Google's eligibility gate on Vertex can refuse a call and accept the next one: one short retry.
            for attempt in range(2):
                try:
                    (data, mime), model = await call_with_fallback(settings.tts_models, "speak", gemini, text, voice,
                                                                   settings.tts_style, settings.tts_timeout_s)  # type: ignore[misc]
                    audio, ctype = encode_for_browser(data, mime)
                    gemini_breaker.ok()
                    break
                except (GeminiError, AudioError) as exc:
                    log.warning(json.dumps({"event": "tts_gemini_failed", "rid": request.state.rid,
                                            "attempt": attempt, "reason": str(exc)}))
                    if isinstance(exc, GeminiError) and not exc.retryable:
                        break  # e.g. 402 billing or 403: a retry cannot succeed; go straight to the next voice
                    if attempt == 0:
                        await asyncio.sleep(0.6)
            if not audio:
                gemini_breaker.fail()
        if not audio and cloud_voice is not None and chirp_breaker.allow() and req.lang in LOCALE:
            try:
                audio, ctype, model = await cloud_voice.speak(text, req.lang, voice), "audio/mpeg", "chirp3-hd"
                chirp_breaker.ok()
            except (CloudVoiceError, asyncio.TimeoutError, OSError) as exc:
                chirp_breaker.fail()
                log.error(json.dumps({"event": "tts_chirp_failed", "rid": request.state.rid, "reason": str(exc)[:200]}))
        if not audio:
            raise tts_unavailable()
        if cacheable and ctype == "audio/mpeg":
            await cache.put(akey if model.startswith("gemini") else ckey, audio, ctype)
        return Response(audio, media_type=ctype, headers={"X-Sutradhar-Model": model, "X-Sutradhar-Cache": "miss"})

    @app.get("/")
    async def root(sample: str | None = None):
        """The judges' link lands on a sample site with the orb on it. Old ?sample= links still work."""
        name = sample if sample in tagged else "news-en"
        return RedirectResponse(f"/site/{name}", status_code=302)

    @app.get("/help")
    async def help_page():
        return FileResponse(WEB_DIR / "help.html", media_type="text/html")

    @app.post("/api/suggest")
    async def suggest(req: SuggestRequest, request: Request):
        """A suggestion from a judge or user: kept (bucket, else one log line), never shown to anyone else."""
        clean = lambda t: re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", t).strip()
        text, name = clean(req.text), clean(req.name)
        if not text:
            raise bad_input("Please write a suggestion first.")
        if not limiter.allow("suggest", _client_ip(request)):
            raise rate_limited()
        if not await budget.take("suggest"):
            raise rate_limited()
        now = datetime.now(timezone.utc)
        sid = hashlib.sha256(f"{now.isoformat()}|{request.state.rid}".encode()).hexdigest()[:16]
        record = {"id": sid, "at": now.isoformat(timespec="seconds"), "name": name, "text": text}
        log.info(json.dumps({"event": "suggestion", **record}, ensure_ascii=False))
        await cache.put(f"suggestions/{now:%Y-%m-%d}/{sid}.json",
                        json.dumps(record, ensure_ascii=False).encode("utf-8"), "application/json")
        return {"ok": True, "id": sid}

    @app.get("/about")
    async def about():
        return FileResponse(WEB_DIR / "about.html", media_type="text/html")

    @app.get("/read")
    async def read_page():
        return FileResponse(WEB_DIR / "read.html", media_type="text/html")

    @app.get("/site/{name}")
    async def site(name: str):
        if name not in tagged:
            return HTMLResponse(NOT_FOUND_PAGE, status_code=404)
        return HTMLResponse(demo_page(name), headers={"Cache-Control": "no-cache"})

    @app.get("/site")
    async def site_root():
        return RedirectResponse("/site/news-en", status_code=302)

    app.add_middleware(TextGZip)
    if SAMPLES_DIR.is_dir():
        app.mount("/samples", StaticFiles(directory=SAMPLES_DIR), name="samples")
    if WEB_DIR.is_dir() and any(WEB_DIR.iterdir()):
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


class TextGZip:
    """Compress pages, scripts, styles and JSON (the overlay script shrinks about 4x). Audio is already
    compressed (MP3), so /api/tts passes through untouched and costs no CPU."""

    def __init__(self, app):
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=1024, compresslevel=6)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not scope.get("path", "").startswith("/api/tts"):
            await self.gzip(scope, receive, send)
        else:
            await self.app(scope, receive, send)


NOT_FOUND_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Page not found · Sutradhar</title>
<link rel="icon" href="/icon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/overlay/pages.css"></head><body class="plain"><main class="plain-main">
<h1>That page doesn't exist</h1>
<p class="lead">The link may be old or mistyped. Here is where to go instead:</p>
<ul class="sites">
<li><a href="/site/news-en">Try a sample site <small>A news page with the orb on it</small></a></li>
<li><a href="/read">Your own link or text <small>Any public page</small></a></li>
<li><a href="/about">About Sutradhar <small>All samples and how it works</small></a></li>
</ul>
</main></body></html>"""


def _err(exc: AppError, rid: str) -> JSONResponse:
    return JSONResponse(status_code=exc.status,
                        content={"error": {"code": exc.code, "message": exc.message,
                                           "retryable": exc.retryable, "request_id": rid}})

# Server entry point: uvicorn app.main:create_app --factory  (tests call create_app with fakes)
