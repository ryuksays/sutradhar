"""HTTP API and static files. Run: uvicorn app.main:app (from backend/)."""
from __future__ import annotations

import asyncio
import hashlib
import json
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
from fastapi.responses import JSONResponse, Response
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
from .segmenter import PageParts, segment_html, segment_text
from .store import Budget, Cache, IpLimiter, MemoryLRU

VERSION = "0.1.0"
ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = ROOT / "samples"
WEB_DIR = ROOT / "web"
MAX_BODY_BYTES = 2_200_000
_SAMPLE_NAME = re.compile(r"^[a-z0-9][a-z0-9\-]{0,40}$")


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


class TtsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=3_000)
    lang: Literal["en", "hi", "mr", "other"] = "other"
    voice: str | None = Field(default=None, max_length=32)


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?"))[:64]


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
    budget = budget or Budget({"map": settings.daily_map_cap, "tts": settings.daily_tts_cap},
                              settings.cache_bucket)
    if cloud_voice is None and settings.backend in ("vertex", "apikey"):
        cloud_voice = ChirpVoice(timeout_s=settings.tts_timeout_s)
    gemini_breaker = Breaker(threshold=4, cooldown_s=90)
    chirp_breaker = Breaker(threshold=2, cooldown_s=300)
    limiter = IpLimiter({"map": settings.ip_map_per_10min, "tts": settings.ip_tts_per_10min})
    # Hashes of text that came from public pages ("pub") or our own samples ("sample").
    # Only these may have their audio reused; only sample audio is ever written to storage.
    public_text = MemoryLRU(max_items=20_000, max_bytes=8 * 1024 * 1024)
    samples = list_samples()

    app = FastAPI(title="Sutradhar", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        rid = request.headers.get("x-cloud-trace-context", "").split("/")[0][:32] or uuid.uuid4().hex[:16]
        request.state.rid = rid
        start = time.perf_counter()
        declared = request.headers.get("content-length")
        if declared and (not declared.isdigit() or int(declared) > MAX_BODY_BYTES):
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
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
            log.info(json.dumps({"event": "request", "rid": rid, "path": request.url.path,
                                 "status": resp.status_code, "ms": round((time.perf_counter() - start) * 1000)}))
        else:
            resp.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; media-src 'self' blob: data:; style-src 'self'; "
                "script-src 'self'; connect-src 'self'; manifest-src 'self'; frame-ancestors 'none'; "
                "base-uri 'none'; form-action 'self'")
        return resp

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        log.info(json.dumps({"event": "app_error", "rid": getattr(request.state, "rid", ""), "code": exc.code}))
        return _err(exc, getattr(request.state, "rid", ""))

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

    @app.post("/api/map")
    async def map_page(req: MapRequest, request: Request):
        if not limiter.allow("map", _client_ip(request)):
            raise rate_limited()
        parts, page_url, cacheable = await _parts_for(req)
        if not parts.segments:
            raise page_empty()
        key = pagemap.cache_key(parts, settings.map_models[0])
        map_id = key[:16]
        sel = None
        mode, notice, cached = "smart", None, False
        if cacheable:
            raw = await cache.get(f"pagemap/v1/{key}.json")
            if raw:
                try:
                    sel = pagemap.validate_selection(json.loads(raw), parts, page_url)
                    cached = sel is not None
                except (json.JSONDecodeError, TypeError, ValueError):
                    sel = None
        if sel is None:
            if settings.backend == "offline":
                sel = pagemap.heuristic_selection(parts, page_url)
                mode, notice = "basic", "Smart reading is switched off right now, so I'm using basic mode."
            elif not await budget.take("map"):
                sel = pagemap.heuristic_selection(parts, page_url)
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
                    sel = pagemap.heuristic_selection(parts, page_url)
                    mode = "basic"
                    notice = "Smart reading isn't available right now, so I'm using basic mode. It may read a few extra bits like menus."
                elif cacheable:
                    await cache.put(f"pagemap/v1/{key}.json", pagemap.selection_to_cache(sel), "application/json")
        result = pagemap.assemble(parts, sel, mode=mode, notice=notice, cached=cached,
                                  max_tts_chars=settings.max_tts_chars, map_id=map_id)
        if cacheable:
            tag = b"sample" if req.source == "sample" else b"pub"
            for spoken in [result["confirm_line"]] + [b["speak"] for b in result["blocks"]]:
                public_text.put(_hash(spoken), tag)
        host = urlsplit(page_url).netloc if page_url.startswith("http") else req.source
        log.info(json.dumps({"event": "map", "rid": request.state.rid, "source": req.source,
                             "host_hash": _hash(host), "mode": mode, "cached": cached,
                             "segments": len(parts.segments), "blocks": len(result["blocks"]),
                             "lang": result["language"], "has_next": bool(result["next"])}))
        return result

    async def _parts_for(req: MapRequest) -> tuple[PageParts, str, bool]:
        """Returns (parts, page_url, cacheable). Only anonymous public content is cacheable."""
        if req.source == "sample":
            name = (req.sample or "").strip()
            if name not in samples:
                raise bad_input("That sample page doesn't exist.")
            html = samples[name].read_text(encoding="utf-8")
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
        if not limiter.allow("tts", _client_ip(request)):
            raise rate_limited()
        origin = public_text.get(_hash(text))
        public = origin is not None
        place = "audio/sample/v1" if origin == b"sample" else "audio/mem/v1"
        akey = f"{place}/{hashlib.sha256(f'{settings.tts_models[0]}|{voice}|{settings.tts_style}|{text}'.encode()).hexdigest()}.mp3"
        ckey = akey.replace("/v1/", "/v1/chirp-", 1).replace("audio/sample/", "audio/mem/", 1)
        if public:
            for key, label in ((akey, "gemini"), (ckey, "chirp3-hd")):
                hit = await cache.get(key)
                if hit:
                    return Response(hit, media_type="audio/mpeg",
                                    headers={"X-Sutradhar-Cache": "hit", "X-Sutradhar-Model": label})
        if settings.backend == "offline":
            raise tts_unavailable()
        if not await budget.take("tts"):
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
        if public and ctype == "audio/mpeg":
            await cache.put(akey if model.startswith("gemini") else ckey, audio, ctype)
        return Response(audio, media_type=ctype, headers={"X-Sutradhar-Model": model, "X-Sutradhar-Cache": "miss"})

    if SAMPLES_DIR.is_dir():
        app.mount("/samples", StaticFiles(directory=SAMPLES_DIR), name="samples")
    if WEB_DIR.is_dir() and any(WEB_DIR.iterdir()):
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


def _err(exc: AppError, rid: str) -> JSONResponse:
    return JSONResponse(status_code=exc.status,
                        content={"error": {"code": exc.code, "message": exc.message,
                                           "retryable": exc.retryable, "request_id": rid}})

# Server entry point: uvicorn app.main:create_app --factory  (tests call create_app with fakes)
