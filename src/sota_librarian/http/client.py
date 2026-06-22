"""HTTP client wrapper used by scholarly source adapters."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx

from sota_librarian.config import Settings
from sota_librarian.http.cache import CachedResponse, DiskHTTPCache
from sota_librarian.http.rate_limiter import RateLimiter


class ScholarlyHTTPError(RuntimeError):
    """Raised when a scholarly source request fails after retries."""


class ScholarlyRateLimitError(ScholarlyHTTPError):
    """Raised after repeated HTTP 429 responses from a scholarly source."""


@dataclass
class HTTPResult:
    status_code: int
    text: str
    headers: dict[str, str]
    url: str
    cache_hit: bool = False

    def json(self) -> Any:
        import json

        return json.loads(self.text)


class ScholarlyHTTPClient:
    """Small sync HTTP client with caching, retry, User-Agent, and rate limiting."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.BaseTransport | None = None,
        rate_limiter: RateLimiter | None = None,
        cache: DiskHTTPCache | None = None,
    ) -> None:
        self.settings = settings
        self.rate_limiter = rate_limiter or RateLimiter(settings.sources.rate_limits)
        self.cache = cache or DiskHTTPCache(
            settings.sources.cache_dir,
            enabled=settings.sources.cache_enabled,
        )
        self.client = httpx.Client(
            timeout=settings.sources.http_timeout_seconds,
            headers={"User-Agent": settings.app.user_agent},
            transport=transport,
            follow_redirects=True,
        )

    def close(self) -> None:
        self.client.close()

    def get(
        self,
        source: str,
        url: str,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retries: int = 2,
    ) -> HTTPResult:
        key = self.cache.make_key("GET", url, params)
        cached = self.cache.get(key)
        if cached:
            return HTTPResult(
                status_code=cached.status_code,
                text=cached.text,
                headers=cached.headers,
                url=cached.url,
                cache_hit=True,
            )

        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            self.rate_limiter.wait(source)
            try:
                response = self.client.get(url, params=params, headers=headers)
                if response.status_code in {429, 500, 502, 503, 504} and attempt < retries:
                    time.sleep(_retry_delay_seconds(response, attempt))
                    continue
                if response.status_code == 429:
                    raise ScholarlyRateLimitError(
                        f"Rate limited by {source} after {attempt + 1} attempts. "
                        "For Semantic Scholar, set SOTA_SEMANTIC_SCHOLAR_API_KEY or rerun without semantic_scholar."
                    )
                response.raise_for_status()
                result = HTTPResult(
                    status_code=response.status_code,
                    text=response.text,
                    headers=dict(response.headers),
                    url=str(response.url),
                    cache_hit=False,
                )
                self.cache.set(
                    key,
                    CachedResponse(
                        status_code=result.status_code,
                        headers=result.headers,
                        text=result.text,
                        url=result.url,
                    ),
                )
                return result
            except (httpx.HTTPError, httpx.TimeoutException) as exc:
                last_exc = exc
                if attempt < retries:
                    time.sleep(2**attempt)
                    continue

        raise ScholarlyHTTPError(f"GET failed for {source} {url}: {last_exc}")


def _retry_delay_seconds(response: httpx.Response, attempt: int) -> float:
    retry_after = response.headers.get("Retry-After")
    if retry_after:
        try:
            return max(float(retry_after), 0.0)
        except ValueError:
            pass
    return float(2**attempt)
