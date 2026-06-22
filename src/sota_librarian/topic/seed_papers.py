"""Seed-paper helpers for future snowballing stages."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SeedPaper:
    title: str
    doi: str | None = None
    category: str | None = None
    reason: str | None = None
