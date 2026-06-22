from sota_librarian.acquisition.base import AcquisitionDecision
from sota_librarian.ranking.base import RankingResult
from sota_librarian.sources.base import NormalisedCandidate, SourceQuery


def test_source_query_dataclass():
    q = SourceQuery(source="arxiv", query_text="foundation models remote sensing")
    assert q.source == "arxiv"
    assert q.max_results == 100


def test_normalised_candidate_minimal():
    candidate = NormalisedCandidate(title="A Test Paper", source="test")
    assert candidate.title == "A Test Paper"
    assert candidate.source == "test"


def test_ranking_result_placeholder():
    result = RankingResult(paper_id="paper-1", total_score=0.75)
    assert result.total_score == 0.75


def test_acquisition_decision_placeholder():
    decision = AcquisitionDecision(paper_id="paper-1", action="queue", reason="No legal PDF")
    assert decision.action == "queue"
