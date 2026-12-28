"""Async caching layer for external API responses.

Provides stale-on-error fallback so that external feed failures never
propagate as unhandled exceptions to callers. Every cache interaction
reports provenance metadata: ``source`` (``live`` / ``cached`` /
``stale`` / ``fallback``), ``fetched_at``, and ``is_stale``.
"""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple


@dataclass
class CacheEntry:
    """A single cached external value with provenance."""

    value: Any
    fetched_at: datetime
    ttl: float

    def age_seconds(self, now: Optional[datetime] = None) -> float:
        now = now or datetime.now(timezone.utc)
        return (now - self.fetched_at).total_seconds()

    def is_expired(self, now: Optional[datetime] = None) -> bool:
        return self.age_seconds(now) >= self.ttl


class ExternalAPICache:
    """TTL cache with graceful degradation.

    ``get_or_fetch`` never raises: on fetch failure it returns the stale
    entry (``source="stale"``) when one exists, otherwise ``None`` with
    ``source="fallback"`` so the calling client can supply its own
    fallback payload.
    """

    def __init__(self) -> None:
        self._entries: Dict[str, CacheEntry] = {}
        self._locks: Dict[str, asyncio.Lock] = {}

    def _lock_for(self, key: str) -> asyncio.Lock:
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
        return self._locks[key]

    def get(self, key: str) -> Optional[CacheEntry]:
        """Non-blocking peek at the raw entry (any freshness)."""
        return self._entries.get(key)

    def is_stale(self, key: str) -> bool:
        """True when an entry exists but its TTL has expired."""
        entry = self._entries.get(key)
        return entry is not None and entry.is_expired()

    def invalidate(self, key: str) -> None:
        """Drop a cached entry."""
        self._entries.pop(key, None)

    def clear(self) -> None:
        self._entries.clear()

    async def get_or_fetch(
        self,
        key: str,
        fetch_func: Callable[[], Awaitable[Any]],
        ttl: float,
    ) -> Tuple[Optional[Any], str, Optional[datetime], bool]:
        """Return ``(value, source, fetched_at, is_stale)``.

        - Fresh cache hit        -> (value, "cached", fetched_at, False)
        - Successful fetch       -> (value, "live", now, False)
        - Failed fetch, stale entry -> (stale_value, "stale", old_fetched_at, True)
        - Failed fetch, no entry -> (None, "fallback", now, True)
        """
        async with self._lock_for(key):
            entry = self._entries.get(key)
            now = datetime.now(timezone.utc)

            if entry is not None and not entry.is_expired(now):
                return entry.value, "cached", entry.fetched_at, False

            try:
                value = await fetch_func()
            except Exception:
                # Graceful degradation: never raise on network failure.
                if entry is not None:
                    return entry.value, "stale", entry.fetched_at, True
                return None, "fallback", now, True

            self._entries[key] = CacheEntry(value=value, fetched_at=now, ttl=ttl)
            return value, "live", now, False