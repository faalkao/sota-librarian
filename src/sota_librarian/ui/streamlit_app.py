"""Stage 7 Streamlit dashboard for SOTA Librarian.

Run with:
    streamlit run src/sota_librarian/ui/streamlit_app.py

or:
    sota ui
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import streamlit as st

from sota_librarian.config import ensure_runtime_directories, get_settings
from sota_librarian.db.session import init_db
from sota_librarian.ui.topic_pages import list_topic_workspaces, load_topic_csv
from sota_librarian.ui.dashboard_data import (
    list_access_queue,
    list_monitors,
    list_runs,
    list_update_events,
    load_run_outputs,
)


st.set_page_config(page_title="SOTA Librarian", layout="wide")


def main() -> None:
    settings = get_settings()
    ensure_runtime_directories(settings)
    init_db(settings)

    st.title("SOTA Librarian — Research Intelligence Dashboard")
    st.caption("Stage 7 dashboard: inspect runs, ranked papers, access queue, strategy outputs, and monitoring events.")

    page = st.sidebar.radio(
        "Page",
        [
            "Overview",
            "New Topic Run",
            "Topic Workspaces",
            "Topic Ranking",
            "Topic Review Queue",
            "Ranked Papers",
            "Access Queue",
            "Reports",
            "Monitoring",
            "Local Commands",
        ],
    )
    runs = list_runs(settings)
    selected_run_id = _select_run(runs)

    if page == "Overview":
        _overview(settings, runs, selected_run_id)
    elif page == "New Topic Run":
        _new_topic_run()
    elif page == "Topic Workspaces":
        _topic_workspaces(settings)
    elif page == "Topic Ranking":
        _topic_ranking(settings)
    elif page == "Topic Review Queue":
        _topic_review_queue(settings)
    elif page == "Ranked Papers":
        _ranked_papers(settings, selected_run_id)
    elif page == "Access Queue":
        _access_queue(settings, selected_run_id)
    elif page == "Reports":
        _reports(settings, selected_run_id)
    elif page == "Monitoring":
        _monitoring(settings)
    elif page == "Local Commands":
        _commands(selected_run_id)


def _select_run(runs):
    if not runs:
        st.sidebar.warning("No runs found yet. Use the New Topic Run page or CLI.")
        return None
    options = [run["run_id"] for run in runs]
    return st.sidebar.selectbox("Run", options=options, index=0)


def _overview(settings, runs, selected_run_id):
    st.header("Overview")
    col1, col2, col3 = st.columns(3)
    col1.metric("Runs", len(runs))
    col2.metric("Monitors", len(list_monitors(settings)))
    col3.metric("Recent update events", len(list_update_events(settings, limit=20)))
    st.subheader("Recent runs")
    st.dataframe(runs, use_container_width=True)
    if selected_run_id:
        outputs = load_run_outputs(settings, selected_run_id)
        st.subheader("Selected run outputs")
        st.json({
            "run_dir": outputs["run_dir"],
            "candidate_papers": len(outputs["candidate_papers"]),
            "ranked_papers": len(outputs["ranked_papers"]),
            "missing_papers": len(outputs["critical_missing_papers"]),
            "change_reports": len(outputs["latest_change_reports"]),
        })


def _new_topic_run():
    st.header("New Topic Run")
    st.info("The dashboard shows reproducible commands. For Stage 7, execute long-running discovery/ranking/acquisition steps in your terminal so logs remain visible.")
    topic = st.text_input("Topic", "AI foundation models for Earth observation and remote sensing")
    sources = st.text_input("Sources", "arxiv,openalex,semantic_scholar,crossref,unpaywall")
    max_results = st.number_input("Max results/source", min_value=1, max_value=200, value=5)
    st.code(
        f"sota discover --topic \"{topic}\" --sources {sources} --max-results {max_results}\n"
        "sota rank --run latest\n"
        "sota acquire --run latest\n"
        "sota parse --run latest\n"
        "sota strategy --run latest",
        language="bash",
    )


def _ranked_papers(settings, selected_run_id):
    st.header("Ranked Papers")
    if not selected_run_id:
        return
    outputs = load_run_outputs(settings, selected_run_id)
    rows = outputs["ranked_papers"]
    if rows:
        st.dataframe(rows, use_container_width=True)
    else:
        st.warning("No ranked_papers.csv found. Run `sota rank --run latest`.")


def _access_queue(settings, selected_run_id):
    st.header("Organisational Access Queue")
    rows = list_access_queue(settings, selected_run_id)
    if rows:
        st.dataframe(rows, use_container_width=True)
    else:
        st.info("No access-queue items found for this run.")


def _reports(settings, selected_run_id):
    st.header("Reports")
    if not selected_run_id:
        return
    outputs = load_run_outputs(settings, selected_run_id)
    run_dir = Path(outputs["run_dir"])
    for filename in [
        "evidence_grounded_literature_brief.md",
        "proposal_evidence_pack.md",
        "research_gaps.md",
        "reading_plan.md",
        "implementation_opportunities.md",
    ]:
        path = run_dir / filename
        if path.exists():
            with st.expander(filename, expanded=filename == "evidence_grounded_literature_brief.md"):
                st.markdown(path.read_text(encoding="utf-8"))
    if not outputs["stage6_strategy_manifest"]:
        st.warning("No Stage 6 manifest found. Run `sota strategy --run latest`.")


def _monitoring(settings):
    st.header("Monitoring and Update Workflow")
    st.subheader("Active monitors")
    st.dataframe(list_monitors(settings), use_container_width=True)
    st.subheader("Recent update events")
    st.dataframe(list_update_events(settings), use_container_width=True)
    st.code(
        "sota monitor-add --run latest --cadence weekly\n"
        "sota update --monitor latest --sources arxiv,openalex,crossref,unpaywall --max-results 25",
        language="bash",
    )


def _commands(selected_run_id):
    st.header("Local CLI Commands")
    run = selected_run_id or "latest"
    st.code(
        f"sota status\n"
        f"sota rank --run {run}\n"
        f"sota acquire --run {run}\n"
        f"sota parse --run {run}\n"
        f"sota ask --run {run} --question \"What are the main methods?\"\n"
        f"sota strategy --run {run}\n"
        f"sota monitor-add --run {run}\n"
        f"sota update --monitor latest",
        language="bash",
    )


def _topic_workspaces(settings):
    st.header("Stage 8 Topic Workspaces")
    topics = list_topic_workspaces(settings)
    st.dataframe(topics, use_container_width=True)
    st.code('sota topic-create --topic "Effectively Scale Sustainable Low-Emission Rice Systems"
sota discover-high-recall --topic-id <topic_id>
sota rank-topic --topic-id <topic_id>', language="bash")

def _topic_ranking(settings):
    st.header("Stage 8 Topic Ranking")
    topics = list_topic_workspaces(settings)
    if not topics:
        st.info("No topic workspaces yet.")
        return
    topic = st.selectbox("Topic", options=topics, format_func=lambda x: x["topic"] + " — " + x["topic_id"])
    rows = load_topic_csv(topic["workspace_dir"], "topic_ranked_papers.csv")
    if rows:
        st.dataframe(rows, use_container_width=True)
    else:
        st.warning("No topic_ranked_papers.csv found. Run `sota rank-topic --topic-id ...`.")

def _topic_review_queue(settings):
    st.header("Stage 8 Uncertain Review Queue")
    topics = list_topic_workspaces(settings)
    if not topics:
        st.info("No topic workspaces yet.")
        return
    topic = st.selectbox("Topic", options=topics, format_func=lambda x: x["topic"] + " — " + x["topic_id"], key="review_topic")
    rows = load_topic_csv(topic["workspace_dir"], "uncertain_relevance_queue.csv")
    if rows:
        st.dataframe(rows, use_container_width=True)
        st.code("sota review-paper --topic-id <topic_id> --paper-id <paper_id> --decision accept|reject|boost|demote --reason '...'", language="bash")
    else:
        st.info("No uncertain queue found yet.")


if __name__ == "__main__":
    main()
