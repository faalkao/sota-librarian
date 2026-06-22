"""Conservative legal-source validation for Stage 3 PDF acquisition.

This module does not decide copyright law. It implements a strict technical
allowlist so the acquisition pipeline only downloads from source categories that
were explicitly allowed in configuration and defensibly identified from metadata
and URLs. Ambiguous high-value papers are queued for organisational access.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse


DISALLOWED_DOMAIN_FRAGMENTS = [
    "sci-hub",
    "scihub",
    "libgen",
    "z-library",
    "zlibrary",
    "annas-archive",
]


@dataclass(frozen=True, slots=True)
class SourceValidation:
    allowed: bool
    legal_basis: str | None
    source_type: str | None
    reason: str


def classify_pdf_source(
    url: str | None,
    *,
    arxiv_id: str | None = None,
    is_open_access: bool | None = None,
    oa_status: str | None = None,
    allowed_legal_sources: list[str] | None = None,
    disallowed_sources: list[str] | None = None,
) -> SourceValidation:
    """Classify a candidate PDF URL against the configured legal allowlist.

    Stage 3 is intentionally conservative. If a URL is ambiguous, the caller
    should queue the paper rather than download it.
    """

    allowed_legal_sources = set(allowed_legal_sources or [])
    disallowed_sources = set(disallowed_sources or [])

    if not url:
        return SourceValidation(False, None, None, "No candidate PDF URL available.")

    parsed = urlparse(url)
    domain = (parsed.netloc or "").lower()
    path = (parsed.path or "").lower()
    url_l = url.lower()

    if any(fragment in domain or fragment in url_l for fragment in DISALLOWED_DOMAIN_FRAGMENTS):
        return SourceValidation(False, None, "disallowed", "URL matches a disallowed shadow-library domain.")
    if any(source in disallowed_sources for source in ["scihub", "shadow_library", "paywall_bypass"]):
        # The presence of these config flags does not block all downloads; this
        # branch exists to keep disallowed categories explicit in the code path.
        pass

    if "arxiv.org" in domain:
        return _allowed("preprint_server", allowed_legal_sources, "arXiv preprint PDF URL.")
    if arxiv_id and ("/pdf/" in path or domain.endswith("arxiv.org")):
        return _allowed("preprint_server", allowed_legal_sources, "arXiv identifier-backed preprint URL.")
    if "biorxiv.org" in domain or "medrxiv.org" in domain or "ssrn.com" in domain or "osf.io" in domain:
        return _allowed("preprint_server", allowed_legal_sources, "Known preprint/repository domain.")
    if "pmc.ncbi.nlm.nih.gov" in domain or "ncbi.nlm.nih.gov/pmc" in url_l:
        return _allowed("pubmed_central", allowed_legal_sources, "PubMed Central open full-text route.")
    if "europepmc.org" in domain:
        return _allowed("europe_pmc", allowed_legal_sources, "Europe PMC full-text route.")
    if "core.ac.uk" in domain:
        return _allowed("core", allowed_legal_sources, "CORE open-access full-text route.")

    # Many Unpaywall OA URLs are repository or publisher-hosted URLs. Because
    # Stage 1 records best_oa_pdf_url and OA status but not the final host type,
    # we allow OA-flagged PDF URLs through the configured 'unpaywall' lane.
    if is_open_access or (oa_status and oa_status.lower() in {"gold", "green", "hybrid", "bronze", "true", "oa"}):
        return _allowed("unpaywall", allowed_legal_sources, "Open-access location discovered from source metadata.")

    return SourceValidation(
        False,
        None,
        "unknown",
        "PDF URL exists but source could not be classified as an allowed legal source.",
    )


def _allowed(source_type: str, allowed_legal_sources: set[str], reason: str) -> SourceValidation:
    if source_type in allowed_legal_sources:
        return SourceValidation(True, source_type, source_type, reason)
    return SourceValidation(False, source_type, source_type, f"Source type '{source_type}' is not enabled in legal.allowed_legal_sources.")
