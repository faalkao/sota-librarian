"""Acquisition interfaces and simple decision data structures."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AcquisitionDecision:
    paper_id: str
    action: str  # download | queue | metadata_only | exclude
    reason: str
    legal_basis: str | None = None
    source_url: str | None = None


class LegalAcquisitionManager:
    """Compatibility interface for Stage 3+ acquisition implementations."""

    def decide(self, paper_id: str, tier: str) -> AcquisitionDecision:
        raise NotImplementedError("Use acquisition.pipeline.AcquisitionPipeline in Stage 3.")
