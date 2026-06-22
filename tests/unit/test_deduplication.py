from sota_librarian.dedupe.matcher import deduplicate_candidates
from sota_librarian.ranking.features import CandidatePaper


def test_deduplicate_by_doi():
    candidates = [
        CandidatePaper(row_id=0, title="EO Foundation Model", source="openalex", doi="10.1000/abc", authors=["A Smith"], year=2024),
        CandidatePaper(row_id=1, title="EO Foundation Model", source="semantic_scholar", doi="10.1000/abc", authors=["A Smith"], year=2024),
    ]
    clusters, manifest = deduplicate_candidates(candidates)
    assert len(clusters) == 1
    assert manifest["duplicate_count"] == 1
    assert clusters[0].identifiers["doi"] == "10.1000/abc"


def test_deduplicate_by_title_author_year():
    candidates = [
        CandidatePaper(row_id=0, title="A Foundation Model for Earth Observation", source="arxiv", authors=["Jane Doe"], year=2024),
        CandidatePaper(row_id=1, title="A Foundation Model for Earth Observation", source="openalex", authors=["J. Doe"], year=2024),
    ]
    clusters, _ = deduplicate_candidates(candidates)
    assert len(clusters) == 1
