"""Cache and spend guard.

Cache: a small in-memory LRU in front of an optional Cloud Storage bucket. The cache is a
speed-up only: if storage fails, the request still works (logged as a cache error).

Spend guard: a per-day count of Gemini calls (reset at midnight India time). With a bucket,
the count is shared by all server instances (atomic update with generation checks). If the
bucket can't be reached, each instance falls back to a local count with a quarter of the
cap: fail safe (less spend), never fail open.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections import OrderedDict, deque
from datetime import datetime
from zoneinfo import ZoneInfo

log = logging.getLogger("sutradhar.store")
IST = ZoneInfo("Asia/Kolkata")
STORAGE_TIMEOUT_S = 4


def today_ist() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d")


class MemoryLRU:
    def __init__(self, max_items: int = 300, max_bytes: int = 64 * 1024 * 1024):
        self._d: OrderedDict[str, bytes] = OrderedDict()
        self._bytes = 0
        self.max_items, self.max_bytes = max_items, max_bytes

    def get(self, key: str) -> bytes | None:
        val = self._d.get(key)
        if val is not None:
            self._d.move_to_end(key)
        return val

    def put(self, key: str, val: bytes) -> None:
        if len(val) > self.max_bytes // 4:
            return
        if key in self._d:
            self._bytes -= len(self._d.pop(key))
        self._d[key] = val
        self._bytes += len(val)
        while len(self._d) > self.max_items or self._bytes > self.max_bytes:
            _, old = self._d.popitem(last=False)
            self._bytes -= len(old)


class Cache:
    """Only keys under PERSIST_PREFIX ever reach the bucket (our own sample audio).
    Everything else lives in this server's memory for a while and is then forgotten."""

    PERSIST_PREFIX = "audio/sample/"

    def __init__(self, bucket_name: str = ""):
        self.mem = MemoryLRU()
        self._bucket = None
        if bucket_name:
            from google.cloud import storage  # imported only when a bucket is configured

            self._bucket = storage.Client().bucket(bucket_name)

    async def get(self, key: str) -> bytes | None:
        val = self.mem.get(key)
        if val is not None or self._bucket is None or not key.startswith(self.PERSIST_PREFIX):
            return val
        try:
            blob = self._bucket.blob(key)
            val = await asyncio.wait_for(asyncio.to_thread(_download_or_none, blob), STORAGE_TIMEOUT_S)
        except Exception as exc:  # noqa: BLE001 - cache miss is safe; logged for observability
            log.warning(json.dumps({"event": "cache_get_error", "error": type(exc).__name__}))
            return None
        if val is not None:
            self.mem.put(key, val)
        return val

    async def put(self, key: str, val: bytes, content_type: str) -> None:
        self.mem.put(key, val)
        if self._bucket is None or not key.startswith(self.PERSIST_PREFIX):
            return
        try:
            blob = self._bucket.blob(key)
            await asyncio.wait_for(asyncio.to_thread(blob.upload_from_string, val, content_type=content_type),
                                   STORAGE_TIMEOUT_S * 2)
        except Exception as exc:  # noqa: BLE001
            log.warning(json.dumps({"event": "cache_put_error", "error": type(exc).__name__}))


def _download_or_none(blob) -> bytes | None:
    from google.api_core.exceptions import NotFound

    try:
        return blob.download_as_bytes()
    except NotFound:
        return None


class Budget:
    """Daily caps on Gemini calls, by kind ('map' or 'tts')."""

    def __init__(self, caps: dict[str, int], bucket_name: str = ""):
        self.caps = caps
        self._local: dict[str, dict[str, int]] = {}
        self._bucket = None
        self._degraded = False
        if bucket_name:
            from google.cloud import storage

            self._bucket = storage.Client().bucket(bucket_name)

    def _local_take(self, kind: str, cap: int) -> bool:
        day = self._local.setdefault(today_ist(), {})
        if len(self._local) > 3:  # keep only recent days
            for old in sorted(self._local)[:-3]:
                self._local.pop(old, None)
        if day.get(kind, 0) >= cap:
            return False
        day[kind] = day.get(kind, 0) + 1
        return True

    async def take(self, kind: str) -> bool:
        cap = self.caps.get(kind, 0)
        if cap <= 0:
            return False
        if self._bucket is None:
            return self._local_take(kind, cap)
        try:
            return await asyncio.wait_for(asyncio.to_thread(self._shared_take, kind, cap), STORAGE_TIMEOUT_S * 3)
        except Exception as exc:  # noqa: BLE001 - fail safe: smaller local cap, logged loudly
            if not self._degraded:
                log.error(json.dumps({"event": "budget_store_degraded", "error": type(exc).__name__}))
            self._degraded = True
            return self._local_take(kind, max(1, cap // 4))

    def _shared_take(self, kind: str, cap: int) -> bool:
        from google.api_core.exceptions import NotFound, PreconditionFailed

        blob = self._bucket.blob(f"budget/{today_ist()}.json")
        for attempt in range(6):
            try:
                try:
                    blob.reload()
                    gen = blob.generation
                    counts = json.loads(blob.download_as_bytes(if_generation_match=gen) or b"{}")
                except NotFound:
                    gen, counts = 0, {}
                if not isinstance(counts, dict):
                    counts = {}
                used = int(counts.get(kind, 0))
                if used >= cap:
                    return False
                counts[kind] = used + 1
                # if_generation_match=0 means "only create if it doesn't exist yet"
                blob.upload_from_string(json.dumps(counts), content_type="application/json",
                                        if_generation_match=gen)
                self._degraded = False
                return True
            except PreconditionFailed:
                time.sleep(0.05 * (attempt + 1) + random.random() * 0.05)
        raise RuntimeError("budget counter busy")

    async def remaining(self) -> dict[str, int | None]:
        if self._bucket is None:
            day = self._local.get(today_ist(), {})
            return {k: max(0, c - day.get(k, 0)) for k, c in self.caps.items()}
        try:
            data = await asyncio.wait_for(asyncio.to_thread(self._read_shared), STORAGE_TIMEOUT_S)
        except Exception:  # noqa: BLE001
            return {k: None for k in self.caps}
        return {k: max(0, c - int(data.get(k, 0))) for k, c in self.caps.items()}

    def _read_shared(self) -> dict:
        from google.api_core.exceptions import NotFound

        try:
            data = json.loads(self._bucket.blob(f"budget/{today_ist()}.json").download_as_bytes())
            return data if isinstance(data, dict) else {}
        except NotFound:
            return {}


class IpLimiter:
    """Sliding 10-minute window per client address, bounded memory."""

    WINDOW_S = 600
    MAX_TRACKED = 20_000

    def __init__(self, limits: dict[str, int]):
        self.limits = limits
        self._hits: OrderedDict[tuple[str, str], deque] = OrderedDict()

    def allow(self, kind: str, ip: str) -> bool:
        now = time.monotonic()
        key = (kind, ip)
        q = self._hits.get(key)
        if q is None:
            q = deque()
            self._hits[key] = q
            while len(self._hits) > self.MAX_TRACKED:
                self._hits.popitem(last=False)
        else:
            self._hits.move_to_end(key)
        while q and now - q[0] > self.WINDOW_S:
            q.popleft()
        if len(q) >= self.limits.get(kind, 0):
            return False
        q.append(now)
        return True
