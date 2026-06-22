"""Disk cache for GET responses.

The cache is deliberately transparent: each key maps to a JSON file containing
status code, headers, text body, and original URL. This helps reproducibility and
keeps repeated development runs from hammering public scholarly APIs.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CachedResponse:
    status_code: int
    headers: dict[str, str]
    text: str
    url: str


class DiskHTTPCache:
    def __init__(self, cache_dir: Path, enabled: bool = True) -> None:
        self.cache_dir = Path(cache_dir)
        self.enabled = enabled
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def make_key(method: str, url: str, params: dict[str, Any] | None) -> str:
        payload = json.dumps(
            {"method": method.upper(), "url": url, "params": params or {}},
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def path_for_key(self, key: str) -> Path:
        return self.cache_dir / f"{key}.json"

    def get(self, key: str) -> CachedResponse | None:
        if not self.enabled:
            return None
        path = self.path_for_key(key)
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return CachedResponse(
            status_code=int(data["status_code"]),
            headers=dict(data.get("headers", {})),
            text=str(data.get("text", "")),
            url=str(data.get("url", "")),
        )

    def set(self, key: str, response: CachedResponse) -> None:
        if not self.enabled:
            return
        self.path_for_key(key).write_text(
            json.dumps(
                {
                    "status_code": response.status_code,
                    "headers": response.headers,
                    "text": response.text,
                    "url": response.url,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
