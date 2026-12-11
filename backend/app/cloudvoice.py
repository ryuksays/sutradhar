"""Second voice: Google Cloud Text-to-Speech, Chirp 3 HD voices (same voice names as Gemini TTS).

Why: Gemini TTS on Vertex can refuse calls intermittently with "Access requires an eligible paid
billing account" (an account eligibility gate on Google's side). Chirp 3 HD is a separate,
generally available Google voice service with Hindi and Marathi, used only when Gemini fails.
The response says which voice spoke, and the UI shows it.

Needs the Cloud Text-to-Speech API enabled on the project. If it isn't, the breaker opens and
the browser voice takes over, with a plain message.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time

import httpx

log = logging.getLogger("sutradhar.cloudvoice")
LOCALE = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN"}
ENDPOINT = "https://texttospeech.googleapis.com/v1/text:synthesize"


class CloudVoiceError(Exception):
    pass


class Breaker:
    """Circuit breaker: after `threshold` failures in a row, skip the service for `cooldown_s`."""

    def __init__(self, threshold: int = 3, cooldown_s: int = 120):
        self.threshold, self.cooldown_s = threshold, cooldown_s
        self.fails = 0
        self.open_until = 0.0

    def allow(self) -> bool:
        return time.monotonic() >= self.open_until

    def ok(self) -> None:
        self.fails = 0
        self.open_until = 0.0

    def fail(self) -> None:
        self.fails += 1
        if self.fails >= self.threshold:
            self.open_until = time.monotonic() + self.cooldown_s
            log.warning(json.dumps({"event": "breaker_open", "cooldown_s": self.cooldown_s}))


class ChirpVoice:
    def __init__(self, timeout_s: int = 30):
        self.timeout_s = timeout_s
        self._creds = None

    def _token(self) -> str:
        import google.auth
        import google.auth.transport.requests

        if self._creds is None:
            self._creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        if not self._creds.valid:
            self._creds.refresh(google.auth.transport.requests.Request())
        return self._creds.token

    async def speak(self, text: str, lang: str, voice: str) -> bytes:
        locale = LOCALE.get(lang)
        if not locale:
            raise CloudVoiceError(f"no Chirp locale for {lang}")
        token = await asyncio.wait_for(asyncio.to_thread(self._token), 10)
        body = {"input": {"text": text},
                "voice": {"languageCode": locale, "name": f"{locale}-Chirp3-HD-{voice}"},
                "audioConfig": {"audioEncoding": "MP3", "sampleRateHertz": 24000}}
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                resp = await client.post(ENDPOINT, json=body, headers={"Authorization": f"Bearer {token}"})
        except httpx.HTTPError as exc:
            raise CloudVoiceError(type(exc).__name__) from exc
        if resp.status_code != 200:
            raise CloudVoiceError(f"http {resp.status_code}: {resp.text[:200]}")
        audio = base64.b64decode(resp.json().get("audioContent", ""))
        if len(audio) < 200:
            raise CloudVoiceError("empty audio")
        return audio
