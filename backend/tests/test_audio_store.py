import asyncio
import struct

import pytest

from app.audio import AudioError, encode_for_browser, pcm_to_wav, to_pcm
from app.store import Budget, IpLimiter, MemoryLRU


def test_raw_pcm_to_mp3():
    pcm = struct.pack("<h", 1000) * 24_000
    audio, ctype = encode_for_browser(pcm, "audio/L16;codec=pcm;rate=24000")
    assert ctype == "audio/mpeg" and len(audio) < len(pcm) / 4


def test_wav_input_parsed():
    pcm = struct.pack("<h", 5) * 100
    out, rate = to_pcm(pcm_to_wav(pcm, 16000), "audio/wav")
    assert out == pcm and rate == 16000


def test_bad_audio_rejected():
    with pytest.raises(AudioError):
        to_pcm(b"\x00\x01", "audio/ogg")
    with pytest.raises(AudioError):
        to_pcm(b"\x00\x00", "audio/L16;rate=999999")


def test_lru_bounds():
    lru = MemoryLRU(max_items=2, max_bytes=1000)
    lru.put("a", b"1"), lru.put("b", b"2"), lru.put("c", b"3")
    assert lru.get("a") is None and lru.get("c") == b"3"


def test_budget_local_cap_and_zero_cap():
    b = Budget({"map": 2, "tts": 0})
    assert asyncio.run(b.take("map")) and asyncio.run(b.take("map"))
    assert not asyncio.run(b.take("map"))
    assert not asyncio.run(b.take("tts"))  # cap 0 = switched off (kill switch)
    assert asyncio.run(b.remaining()) == {"map": 0, "tts": 0}


def test_ip_limiter():
    lim = IpLimiter({"map": 2})
    assert lim.allow("map", "1.1.1.1") and lim.allow("map", "1.1.1.1")
    assert not lim.allow("map", "1.1.1.1")
    assert lim.allow("map", "2.2.2.2")
