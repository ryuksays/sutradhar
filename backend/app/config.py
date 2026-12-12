"""All tunable limits and settings, read once from the environment and validated at startup.

Rule: every bound in the system lives here, with a hard ceiling. A bad value stops the
server at boot with a clear message instead of failing later on a user's request.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

# Model IDs checked against Google's model and deprecation pages on 12 Dec 2026.
# gemini-2.5-flash-preview-tts shuts down 18 Dec 2026, so it is deliberately not used.
DEFAULT_MAP_MODEL = "gemini-3.5-flash-lite"      # stable; picks content segments, writes topic/summary
DEFAULT_MAP_MODEL_2 = "gemini-3.8-flash"         # used once if the first model fails or returns junk
DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"       # GA, Hindi and Marathi supported
DEFAULT_TTS_MODEL_2 = "gemini-3.8-flash-lite-tts"  # fallback if the main TTS model errors

PROMPT_VERSION = "pm-3-g1"  # bump when the page-map prompt or schema changes (invalidates cache)

ALLOWED_VOICES = ("Kore", "Charon", "Aoede", "Puck", "Sulafat", "Achird", "Leda", "Orus", "Gacrux", "Schedar")
DEFAULT_VOICE = "Kore"


class ConfigError(RuntimeError):
    pass


def _int(name: str, default: int, lo: int, hi: int) -> int:
    raw = os.environ.get(name, str(default)).strip()
    try:
        val = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}") from exc
    if not lo <= val <= hi:
        raise ConfigError(f"{name}={val} is outside the allowed range {lo}..{hi}")
    return val


def _str(name: str, default: str) -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    backend: str            # "vertex" (service account, no key) | "apikey" | "offline" (kill switch: no Gemini calls) | "fake" (tests)
    project: str
    location: str
    api_key: str
    map_models: tuple[str, ...]
    tts_models: tuple[str, ...]
    tts_style: str
    tts_voices: dict            # language -> voice, e.g. {"en": "Kore", "hi": "Kore", "mr": "Kore"}
    cache_bucket: str
    # input bounds
    max_url_len: int
    max_text_chars: int
    max_html_bytes: int
    max_fetch_bytes: int
    max_redirects: int
    max_segments: int
    max_links: int
    max_tts_chars: int
    # time bounds (seconds)
    fetch_timeout_s: int
    map_timeout_s: int
    tts_timeout_s: int
    # spend guards
    daily_map_cap: int
    daily_tts_cap: int
    ip_map_per_10min: int
    ip_tts_per_10min: int
    allowed_origins: tuple[str, ...]


def load_settings() -> Settings:
    backend = _str("SUTRADHAR_BACKEND", "vertex").lower()
    if backend not in {"vertex", "apikey", "offline", "fake"}:
        raise ConfigError("SUTRADHAR_BACKEND must be vertex, apikey, offline or fake")
    project = _str("GOOGLE_CLOUD_PROJECT", "")
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if backend == "vertex" and not project:
        raise ConfigError("GOOGLE_CLOUD_PROJECT is required when SUTRADHAR_BACKEND=vertex")
    if backend == "apikey" and not api_key:
        raise ConfigError("GEMINI_API_KEY is required when SUTRADHAR_BACKEND=apikey")
    tts_style = _str("TTS_STYLE", "")
    if len(tts_style) > 200:
        raise ConfigError("TTS_STYLE must be 200 characters or fewer")
    voices: dict[str, str] = {}
    for pair in _str("TTS_VOICES", "en:Kore,hi:Kore,mr:Kore,other:Kore").split(","):
        lang, _, voice = pair.partition(":")
        lang, voice = lang.strip(), voice.strip()
        if lang not in ("en", "hi", "mr", "other") or voice not in ALLOWED_VOICES:
            raise ConfigError(f"TTS_VOICES entry {pair!r} must look like en:Kore with a voice from {ALLOWED_VOICES}")
        voices[lang] = voice
    voices.setdefault("other", DEFAULT_VOICE)
    origins = tuple(o.strip() for o in _str("ALLOWED_ORIGINS", "").split(",") if o.strip())
    return Settings(
        backend=backend,
        project=project,
        location=_str("VERTEX_LOCATION", "global"),
        api_key=api_key,
        map_models=(_str("MAP_MODEL", DEFAULT_MAP_MODEL), _str("MAP_MODEL_2", DEFAULT_MAP_MODEL_2)),
        tts_models=(_str("TTS_MODEL", DEFAULT_TTS_MODEL), _str("TTS_MODEL_2", DEFAULT_TTS_MODEL_2)),
        tts_style=tts_style,
        tts_voices=voices,
        cache_bucket=_str("CACHE_BUCKET", ""),
        max_url_len=_int("MAX_URL_LEN", 2048, 64, 4096),
        max_text_chars=_int("MAX_TEXT_CHARS", 60_000, 1_000, 200_000),
        max_html_bytes=_int("MAX_HTML_BYTES", 1_500_000, 10_000, 3_000_000),
        max_fetch_bytes=_int("MAX_FETCH_BYTES", 2_000_000, 10_000, 4_000_000),
        max_redirects=_int("MAX_REDIRECTS", 3, 0, 5),
        max_segments=_int("MAX_SEGMENTS", 1_200, 50, 3_000),
        max_links=_int("MAX_LINKS", 300, 10, 1_000),
        max_tts_chars=_int("MAX_TTS_CHARS", 1_500, 100, 3_000),
        fetch_timeout_s=_int("FETCH_TIMEOUT_S", 10, 2, 30),
        map_timeout_s=_int("MAP_TIMEOUT_S", 30, 5, 90),
        tts_timeout_s=_int("TTS_TIMEOUT_S", 45, 5, 120),
        daily_map_cap=_int("DAILY_MAP_CAP", 300, 0, 10_000),
        daily_tts_cap=_int("DAILY_TTS_CAP", 500, 0, 20_000),
        ip_map_per_10min=_int("IP_MAP_PER_10MIN", 30, 1, 1_000),
        ip_tts_per_10min=_int("IP_TTS_PER_10MIN", 150, 1, 5_000),
        allowed_origins=origins,
    )
