"""Streamlit topic-workspace helpers for Stage 8."""

from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy import select

from sota_librarian.config import Settings
from sota_librarian.db.models import TopicWorkspace
from sota_librarian.db.session import session_scope


def list_topic_workspaces(settings: Settings) -> list[dict]:
    with session_scope(settings) as session:
        topics = session.scalars(select(TopicWorkspace).order_by(TopicWorkspace.created_at.desc())).all()
        return [
            {"topic_id": t.topic_id, "topic": t.topic, "profile": t.profile, "workspace_dir": t.workspace_dir or "", "created_at": t.created_at}
            for t in topics
        ]


def load_topic_csv(workspace_dir: str | None, filename: str) -> list[dict]:
    if not workspace_dir:
        return []
    path = Path(workspace_dir) / filename
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))
