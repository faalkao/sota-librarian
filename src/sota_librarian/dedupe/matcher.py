"""Stage 2 deduplication and canonicalisation.

The matcher is deliberately identifier-first and conservative. Fuzzy title
matching is only used when author/year signals support the merge.
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from sota_librarian.ranking.features import (
    CandidatePaper,
    CanonicalCluster,
    author_overlap,
    first_author_key,
    title_similarity,
)


IDENTIFIER_FIELDS = [
    "doi",
    "arxiv_id",
    "pmid",
    "pmcid",
    "semantic_scholar_id",
    "openalex_id",
    "crossref_id",
]


class UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def load_candidates(path: Path) -> list[CandidatePaper]:
    if not path.exists():
        raise FileNotFoundError(f"Stage 1 candidate file not found: {path}")
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return [CandidatePaper.from_csv_row(i, row) for i, row in enumerate(reader)]


def match_confidence(a: CandidatePaper, b: CandidatePaper) -> tuple[float, str]:
    for field in IDENTIFIER_FIELDS:
        av = getattr(a, field)
        bv = getattr(b, field)
        if av and bv and av == bv:
            return 0.99, f"same_{field}"

    if a.normalized_title and a.normalized_title == b.normalized_title:
        if a.year and b.year and abs(a.year - b.year) <= 1:
            if first_author_key(a.authors) and first_author_key(a.authors) == first_author_key(b.authors):
                return 0.95, "exact_title_first_author_year"
            if author_overlap(a.authors, b.authors) >= 0.25:
                return 0.92, "exact_title_author_overlap_year"
        if not a.year or not b.year:
            if author_overlap(a.authors, b.authors) >= 0.25:
                return 0.88, "exact_title_author_overlap_no_year"

    sim = title_similarity(a.title, b.title)
    if sim >= 0.97 and author_overlap(a.authors, b.authors) >= 0.25:
        if not a.year or not b.year or abs((a.year or 0) - (b.year or 0)) <= 1:
            return 0.90, "fuzzy_title_author_year"

    if sim >= 0.90 and author_overlap(a.authors, b.authors) >= 0.4:
        if not a.year or not b.year or abs((a.year or 0) - (b.year or 0)) <= 1:
            return 0.78, "review_required_fuzzy_title_author_year"

    return 0.0, "no_match"


def canonical_paper_id(cluster_candidates: list[CandidatePaper]) -> str:
    ids = []
    for c in cluster_candidates:
        for field in IDENTIFIER_FIELDS:
            value = getattr(c, field)
            if value:
                ids.append(f"{field}:{value}")
    if ids:
        seed = sorted(ids)[0]
    else:
        best = sorted(cluster_candidates, key=lambda c: c.normalized_title)[0]
        seed = f"title:{best.normalized_title}|year:{best.year or ''}|author:{first_author_key(best.authors)}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
    return f"paper_{digest}"


def deduplicate_candidates(
    candidates: list[CandidatePaper], auto_merge_threshold: float = 0.90
) -> tuple[list[CanonicalCluster], dict]:
    uf = UnionFind(len(candidates))
    merge_events: list[dict] = []
    review_events: list[dict] = []

    # Fast identifier blocking.
    index: dict[tuple[str, str], list[int]] = {}
    for i, c in enumerate(candidates):
        for field in IDENTIFIER_FIELDS:
            value = getattr(c, field)
            if value:
                index.setdefault((field, value), []).append(i)

    for (field, value), idxs in index.items():
        if len(idxs) > 1:
            first = idxs[0]
            for other in idxs[1:]:
                uf.union(first, other)
                merge_events.append(
                    {
                        "left_row": first,
                        "right_row": other,
                        "confidence": 0.99,
                        "reason": f"same_{field}",
                        "value": value,
                    }
                )

    # Conservative pairwise pass for non-identifier duplicates.
    for i in range(len(candidates)):
        for j in range(i + 1, len(candidates)):
            if uf.find(i) == uf.find(j):
                continue
            confidence, reason = match_confidence(candidates[i], candidates[j])
            if confidence >= auto_merge_threshold:
                uf.union(i, j)
                merge_events.append(
                    {
                        "left_row": i,
                        "right_row": j,
                        "confidence": confidence,
                        "reason": reason,
                    }
                )
            elif confidence >= 0.70:
                review_events.append(
                    {
                        "left_row": i,
                        "right_row": j,
                        "confidence": confidence,
                        "reason": reason,
                    }
                )

    grouped: dict[int, list[CandidatePaper]] = {}
    for i, c in enumerate(candidates):
        grouped.setdefault(uf.find(i), []).append(c)

    clusters: list[CanonicalCluster] = []
    for members in grouped.values():
        reasons = [
            event["reason"]
            for event in merge_events
            if candidates[event["left_row"]] in members or candidates[event["right_row"]] in members
        ]
        clusters.append(
            CanonicalCluster(
                paper_id=canonical_paper_id(members),
                candidates=members,
                merge_reasons=sorted(set(reasons)) or ["singleton"],
            )
        )

    manifest = {
        "candidate_count": len(candidates),
        "canonical_paper_count": len(clusters),
        "duplicate_count": len(candidates) - len(clusters),
        "merge_events": merge_events,
        "review_events": review_events,
    }
    return clusters, manifest


def cluster_to_export_row(cluster: CanonicalCluster) -> dict:
    best = cluster.best
    ids = cluster.identifiers
    return {
        "paper_id": cluster.paper_id,
        "canonical_title": best.title,
        "normalized_title": best.normalized_title,
        "authors": "; ".join(best.authors),
        "year": best.year,
        "publication_date": best.publication_date,
        "venue": best.venue,
        "abstract": best.abstract,
        "doi": ids.get("doi"),
        "arxiv_id": ids.get("arxiv_id"),
        "semantic_scholar_id": ids.get("semantic_scholar_id"),
        "openalex_id": ids.get("openalex_id"),
        "crossref_id": ids.get("crossref_id"),
        "pmid": ids.get("pmid"),
        "pmcid": ids.get("pmcid"),
        "sources": "; ".join(cluster.sources),
        "citation_count": cluster.max_citation_count,
        "is_open_access": cluster.is_open_access,
        "oa_status": _first_nonempty(c.oa_status for c in cluster.candidates),
        "license": _first_nonempty(c.license for c in cluster.candidates),
        "best_pdf_url": cluster.best_pdf_url,
        "candidate_rows": "; ".join(str(c.row_id) for c in cluster.candidates),
        "merge_reasons": "; ".join(cluster.merge_reasons),
    }


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def _first_nonempty(values):
    for value in values:
        if value:
            return value
    return None
