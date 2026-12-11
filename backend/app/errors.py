"""One error type for everything the user can see. Every error carries a stable code
(for logs, tests and the client) and a plain-words message (for people)."""
from __future__ import annotations


class AppError(Exception):
    def __init__(self, code: str, status: int, message: str, *, retryable: bool = False):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.status = status
        self.message = message
        self.retryable = retryable


# Messages are written for a listener, not a developer.
def bad_input(message: str) -> AppError:
    return AppError("BAD_INPUT", 400, message)


def fetch_blocked(message: str = "That address can't be opened by Sutradhar. Try a normal public web page, or paste the text instead.") -> AppError:
    return AppError("FETCH_BLOCKED", 400, message)


def fetch_failed(message: str = "The page didn't load. The site may be down or may block readers like this one. You can paste the text instead.") -> AppError:
    return AppError("FETCH_FAILED", 502, message, retryable=True)


def page_empty() -> AppError:
    return AppError("PAGE_EMPTY", 422, "I couldn't find any readable text on that page. It may need a login or be built only from images.")


def rate_limited() -> AppError:
    return AppError("RATE_LIMITED", 429, "Too many requests from your connection in the last few minutes. Please wait a little and try again.", retryable=True)


def daily_cap_reached(kind: str) -> AppError:
    if kind == "tts":
        msg = "Today's free demo voice limit is used up. I'll read with your browser's own voice instead."
    else:
        msg = "Today's free demo limit for smart reading is used up. I'll use basic mode instead."
    return AppError("DAILY_CAP", 429, msg)


def tts_unavailable() -> AppError:
    return AppError("TTS_UNAVAILABLE", 503, "The Gemini voice isn't answering right now. I'll read with your browser's own voice instead.", retryable=True)
