"""Golden-topic evaluation for Stage 8."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import yaml
from sqlalchemy import select

from sota_librarian.config import Settings
from sota_librarian.db.models import GoldenExpectedPaper, GoldenTopic, TopicWorkspace
from sota_librarian.db.session import session_scope
from sota_librarian.ranking.features import title_similarity


@dataclass(frozen=True)
class GoldenEvaluationResult:
    topic_id: str
    metrics: dict
    output_path: Path


def load_golden(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data


def evaluate_topic(settings: Settings, topic_id: str, golden_path: Path) -> GoldenEvaluationResult:
    golden = load_golden(golden_path)
    topic = _topic(settings, topic_id)
    workspace_dir = Path(topic.workspace_dir or settings.app.data_dir / "topics" / topic_id)
    ranked_path = workspace_dir / "topic_ranked_papers.csv"
    ranked = _read_csv(ranked_path) if ranked_path.exists() else []
    seed_papers = golden.get("seed_papers", []) or []
    expected_categories = golden.get("expected_categories", []) or []
    matches = []
    for seed in seed_papers:
        title = seed.get("title", "")
        best_rank = None
        best_score = 0.0
        best_title = None
        for row in ranked:
            sim = title_similarity(title, row.get("title", "")) if title and row.get("title") else 0.0
            if sim > best_score:
                best_score = sim
                best_rank = int(row.get("rank") or 999999)
                best_title = row.get("title")
        matches.append({"expected_title": title, "best_match_title": best_title, "best_similarity": best_score, "best_rank": best_rank, "found": best_score >= 0.82})
    recall50 = _recall_at(matches, 50)
    recall100 = _recall_at(matches, 100)
    recall300 = _recall_at(matches, 300)
    precision20 = _precision_at(ranked, 20)
    precision50 = _precision_at(ranked, 50)
    category_hits = _category_coverage(ranked, expected_categories)
    metrics = {
        "topic_id": topic_id,
        "topic": topic.topic,
        "golden_path": str(golden_path),
        "seed_paper_count": len(seed_papers),
        "seed_paper_recall_at_50": recall50,
        "seed_paper_recall_at_100": recall100,
        "seed_paper_recall_at_300": recall300,
        "precision_at_20_proxy": precision20,
        "precision_at_50_proxy": precision50,
        "expected_category_coverage_proxy": category_hits,
        "missed_paper_count": sum(1 for m in matches if not m["found"]),
        "matches": matches,
    }
    with session_scope(settings) as session:
        gt = GoldenTopic(golden_topic_id=f"gt_{uuid4().hex[:12]}", topic=golden.get("topic", topic.topic), fixture_path=str(golden_path), expected_categories_json=json.dumps(expected_categories))
        session.add(gt)
        for seed in seed_papers:
            session.add(GoldenExpectedPaper(expected_id=f"gep_{uuid4().hex[:12]}", golden_topic_id=gt.golden_topic_id, title=seed.get("title", ""), doi=seed.get("doi") or None, category=seed.get("category") or None))
    out = workspace_dir / "golden_topic_evaluation.json"
    out.write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    return GoldenEvaluationResult(topic_id, metrics, out)


def _topic(settings: Settings, topic_id: str) -> TopicWorkspace:
    with session_scope(settings) as session:
        topic = session.scalar(select(TopicWorkspace).where(TopicWorkspace.topic_id == topic_id))
        if not topic:
            raise FileNotFoundError(f"Topic workspace not found: {topic_id}")
        return TopicWorkspace(topic_id=topic.topic_id, topic=topic.topic, normalized_topic=topic.normalized_topic, workspace_dir=topic.workspace_dir, profile=topic.profile)


def _read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _recall_at(matches: list[dict], k: int) -> float:
    if not matches:
        return 0.0
    found = sum(1 for m in matches if m["found"] and (m["best_rank"] or 999999) <= k)
    return found / len(matches)


def _precision_at(ranked: list[dict], k: int) -> float:
    if not ranked:
        return 0.0
    top = ranked[:k]
    relevant = sum(1 for r in top if (r.get("topic_tier") in {"A", "B"}) or float(r.get("relevance_score") or 0) >= 0.52)
    return relevant / len(top)


def _category_coverage(ranked: list[dict], categories: list[str]) -> float:
    if not categories:
        return 0.0
    text = " ".join((r.get("title") or "") + " " + (r.get("explanation") or "") for r in ranked[:300]).lower()
    hits = 0
    for cat in categories:
        words = [w for w in cat.lower().replace("/", " ").split() if len(w) > 3]
        if any(w in text for w in words):
            hits += 1
    return hits / len(categories)
