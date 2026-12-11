"""Audio conversion. Gemini returns 24 kHz 16-bit mono PCM (raw or in a WAV wrapper).
We send MP3 to the browser: about 6x smaller than WAV, plays everywhere, fine for speech.
If MP3 encoding ever fails we send WAV and log it, so audio still plays."""
from __future__ import annotations

import logging
import re
import struct

log = logging.getLogger("sutradhar.audio")
DEFAULT_RATE = 24_000


class AudioError(Exception):
    pass


def to_pcm(data: bytes, mime: str) -> tuple[bytes, int]:
    """Return (pcm16 mono little-endian, sample_rate) from Gemini's audio bytes."""
    mime_l = (mime or "").lower()
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return _parse_wav(data)
    if "l16" in mime_l or "pcm" in mime_l or not mime_l:
        m = re.search(r"rate=(\d+)", mime_l)
        rate = int(m.group(1)) if m else DEFAULT_RATE
        if not 8_000 <= rate <= 48_000:
            raise AudioError(f"unexpected sample rate {rate}")
        return data[: len(data) - (len(data) % 2)], rate
    raise AudioError(f"unsupported audio type {mime!r}")


def _parse_wav(data: bytes) -> tuple[bytes, int]:
    pos, rate, channels, bits = 12, DEFAULT_RATE, 1, 16
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b"fmt " and len(body) >= 16:
            _fmt, channels, rate, _br, _ba, bits = struct.unpack("<HHIIHH", body[:16])
        elif cid == b"data":
            if channels != 1 or bits != 16:
                raise AudioError(f"unsupported wav layout ch={channels} bits={bits}")
            return body[: len(body) - (len(body) % 2)], rate
        pos += 8 + size + (size % 2)
    raise AudioError("wav has no data chunk")


def pcm_to_wav(pcm: bytes, rate: int) -> bytes:
    header = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(pcm), b"WAVE", b"fmt ", 16, 1, 1,
                         rate, rate * 2, 2, 16, b"data", len(pcm))
    return header + pcm


def encode_for_browser(data: bytes, mime: str) -> tuple[bytes, str]:
    """Returns (bytes, content_type). MP3 48 kbps mono; WAV if MP3 encoding fails."""
    pcm, rate = to_pcm(data, mime)
    if not pcm:
        raise AudioError("empty audio")
    try:
        import lameenc

        enc = lameenc.Encoder()
        enc.set_bit_rate(48)
        enc.set_in_sample_rate(rate)
        enc.set_channels(1)
        enc.set_quality(2)
        mp3 = enc.encode(pcm) + enc.flush()
        if mp3:
            return bytes(mp3), "audio/mpeg"
        log.error('{"event":"mp3_empty"}')
    except Exception as exc:  # noqa: BLE001 - logged, and we still return playable audio
        log.error('{"event":"mp3_encode_failed","error":"%s"}', type(exc).__name__)
    return pcm_to_wav(pcm, rate), "audio/wav"
