"""Conservative PDF downloader for Stage 3 legal acquisition."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx

from sota_librarian.acquisition.checksums import sha256_bytes
from sota_librarian.config import Settings


class PDFDownloadError(RuntimeError):
    """Raised when a candidate legal PDF cannot be downloaded or validated."""


@dataclass(frozen=True, slots=True)
class DownloadedPDF:
    url: str
    final_url: str
    content_type: str | None
    content: bytes
    sha256: str
    file_size_bytes: int


class DomainThrottle:
    """Simple per-domain throttle for polite PDF acquisition."""

    def __init__(self, min_seconds: float) -> None:
        self.min_seconds = min_seconds
        self._last_seen: dict[str, float] = {}

    def wait(self, url: str) -> None:
        if self.min_seconds <= 0:
            return
        domain = urlparse(url).netloc.lower()
        now = time.monotonic()
        last = self._last_seen.get(domain)
        if last is not None:
            remaining = self.min_seconds - (now - last)
            if remaining > 0:
                time.sleep(remaining)
        self._last_seen[domain] = time.monotonic()


class PDFDownloader:
    """Download and validate PDFs without bypassing access controls."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.BaseTransport | None = None,
        throttle: DomainThrottle | None = None,
    ) -> None:
        self.settings = settings
        self.throttle = throttle or DomainThrottle(settings.acquisition.throttle_seconds_per_domain)
        self.client = httpx.Client(
            timeout=settings.acquisition.download_timeout_seconds,
            headers={"User-Agent": settings.app.user_agent},
            follow_redirects=True,
            transport=transport,
        )

    def close(self) -> None:
        self.client.close()

    def download(self, url: str) -> DownloadedPDF:
        self.throttle.wait(url)
        response = self.client.get(url)
        if response.status_code == 429:
            raise PDFDownloadError("Rate limited while downloading candidate PDF.")
        if response.status_code in {401, 403}:
            raise PDFDownloadError(f"Access denied with HTTP {response.status_code}; queue for organisational access.")
        response.raise_for_status()

        content = response.content
        if not content:
            raise PDFDownloadError("Downloaded response was empty.")
        max_bytes = self.settings.acquisition.max_pdf_size_mb * 1024 * 1024
        if len(content) > max_bytes:
            raise PDFDownloadError(
                f"PDF exceeds configured max size of {self.settings.acquisition.max_pdf_size_mb} MB."
            )

        content_type = response.headers.get("content-type")
        if not _looks_like_pdf(url, content_type, content):
            raise PDFDownloadError(
                f"Downloaded content does not look like a PDF. content-type={content_type!r}"
            )

        return DownloadedPDF(
            url=url,
            final_url=str(response.url),
            content_type=content_type,
            content=content,
            sha256=sha256_bytes(content),
            file_size_bytes=len(content),
        )

    def save(self, pdf: DownloadedPDF, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pdf.content)
        return path


def _looks_like_pdf(url: str, content_type: str | None, content: bytes) -> bool:
    if content.startswith(b"%PDF"):
        return True
    if content_type and "pdf" in content_type.lower():
        return True
    return url.lower().split("?")[0].endswith(".pdf")
