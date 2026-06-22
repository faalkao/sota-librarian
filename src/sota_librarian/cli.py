"""Command-line interface for SOTA Librarian.

Stage 1 adds ``sota discover`` for metadata-only scholarly discovery. It does
not download PDFs and does not perform RAG.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import typer
from rich.console import Console
from rich.table import Table
from sqlalchemy import func, select

from sota_librarian.config import ensure_runtime_directories, get_settings
from sota_librarian.acquisition.manual_ingest import ManualPDFIngestor
from sota_librarian.acquisition.pipeline import AcquisitionPipeline
from sota_librarian.db.models import SearchRun
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.discovery.pipeline import DiscoveryService
from sota_librarian.logging_config import configure_logging
from sota_librarian.monitor.pipeline import MonitorPipeline
from sota_librarian.parse.pipeline import ParseIndexPipeline
from sota_librarian.rag.pipeline import AskPipeline
from sota_librarian.ranking.pipeline import RankingPipeline
from sota_librarian.sources.registry import SUPPORTED_SOURCES, validate_sources
from sota_librarian.strategy.pipeline import StrategyPipeline
from sota_librarian.topic.workspace import TopicWorkspaceService
from sota_librarian.topic.high_recall_discovery import HighRecallDiscoveryPipeline
from sota_librarian.topic.ranking import run_topic_ranking
from sota_librarian.relevance.review_queue import add_review_decision, queue_rows, write_review_queue_csv
from sota_librarian.eval.golden_topics import evaluate_topic
from sota_librarian.eval.missed_papers import missed_diagnostics

app = typer.Typer(help="SOTA Librarian: local SOTA research-intelligence engine.")
console = Console()


def _bootstrap(config_path: str | None = None):
    get_settings.cache_clear()
    settings = get_settings(config_path)
    configure_logging(settings.env.log_level, settings.env.log_json)
    ensure_runtime_directories(settings)
    return settings


def _config_hash(settings) -> str:
    payload = settings.model_dump(mode="json")
    encoded = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


@app.command("init")
def init_command(
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Initialise local folders and SQLite database."""

    settings = _bootstrap(config)
    db_path = init_db(settings)
    console.print(f"[green]Initialised SOTA Librarian database:[/green] {db_path}")
    console.print(f"[green]Data directory:[/green] {settings.app.data_dir}")


@app.command("config-check")
def config_check(
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Validate configuration and display key settings."""

    settings = _bootstrap(config)
    table = Table(title="SOTA Librarian Configuration")
    table.add_column("Key")
    table.add_column("Value")
    table.add_row("App", settings.app.name)
    table.add_row("Environment", settings.app.environment)
    table.add_row("Data dir", str(settings.app.data_dir))
    table.add_row("DB path", str(settings.app.db_path))
    table.add_row("Enabled sources", ", ".join(settings.sources.enabled))
    table.add_row("Max results/source", str(settings.sources.max_results_per_source))
    table.add_row("Cache enabled", str(settings.sources.cache_enabled))
    table.add_row("HTTP cache dir", str(settings.sources.cache_dir))
    table.add_row("Default ranking profile", settings.ranking.default_profile)
    table.add_row("Download tiers", ", ".join(settings.acquisition.download_tiers))
    table.add_row("Max downloads/run", str(settings.acquisition.max_downloads_per_run))
    table.add_row("Download throttle/domain", str(settings.acquisition.throttle_seconds_per_domain))
    table.add_row("Monitoring default cadence", getattr(settings, "monitoring", None).default_cadence if hasattr(settings, "monitoring") else "weekly")
    console.print(table)


@app.command("status")
def status(
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Show local package/database status."""

    settings = _bootstrap(config)
    db_exists = Path(settings.app.db_path).exists()
    run_count = 0
    if db_exists:
        init_db(settings)
        with session_scope(settings) as session:
            run_count = session.scalar(select(func.count()).select_from(SearchRun)) or 0

    table = Table(title="SOTA Librarian Status")
    table.add_column("Item")
    table.add_column("Status")
    table.add_row("Database", "exists" if db_exists else "missing")
    table.add_row("DB path", str(settings.app.db_path))
    table.add_row("Runs", str(run_count))
    table.add_row("Data dir", str(settings.app.data_dir))
    console.print(table)


@app.command("run")
def run_topic(
    topic: str = typer.Option(..., "--topic", "-t", help="Research topic to create a Stage 0 run for."),
    profile: str | None = typer.Option(None, "--profile", help="Ranking profile name."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Create a Stage 0 placeholder run.

    Keep this command as a lightweight lifecycle smoke test. Use ``sota discover``
    for the Stage 1 scholarly discovery MVP.
    """

    settings = _bootstrap(config)
    init_db(settings)
    run_id = f"run_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid4().hex[:8]}"
    selected_profile = profile or settings.ranking.default_profile

    with session_scope(settings) as session:
        session.add(
            SearchRun(
                run_id=run_id,
                topic=topic,
                profile=selected_profile,
                config_hash=_config_hash(settings),
                status="created_stage0_placeholder",
                source_set=",".join(settings.sources.enabled),
                notes=(
                    "Stage 0 placeholder run only. Use 'sota discover' for Stage 1 "
                    "metadata discovery and raw source-result storage."
                ),
            )
        )

    run_dir = settings.app.run_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run_manifest.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "topic": topic,
                "profile": selected_profile,
                "status": "created_stage0_placeholder",
                "created_at": datetime.now(UTC).isoformat(),
                "next_stage": "Use sota discover for Stage 1 discovery MVP",
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    console.print("[green]Created Stage 0 run placeholder.[/green]")
    console.print(f"Run ID: [bold]{run_id}[/bold]")
    console.print(f"Manifest: {run_dir / 'run_manifest.json'}")


@app.command("discover")
def discover(
    topic: str = typer.Option(..., "--topic", "-t", help="Research topic to discover papers for."),
    sources: str | None = typer.Option(
        None,
        "--sources",
        help="Comma-separated sources. Stage 1 supports: arxiv,openalex,semantic_scholar,crossref,unpaywall.",
    ),
    max_results: int | None = typer.Option(
        None,
        "--max-results",
        min=1,
        help="Maximum result count per topic-search source. Defaults to config value.",
    ),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Run Stage 1 scholarly discovery MVP.

    This command stores raw source responses, normalises basic candidate metadata,
    and exports ``candidate_papers.csv``. It does not download PDFs.
    """

    settings = _bootstrap(config)
    init_db(settings)
    requested = sources.split(",") if sources else settings.sources.enabled
    try:
        source_names = validate_sources(requested)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        console.print(f"Supported Stage 1 sources: {', '.join(sorted(SUPPORTED_SOURCES))}")
        raise typer.Exit(code=2) from exc

    service = DiscoveryService(settings)
    manifest = service.discover(topic=topic, source_names=source_names, max_results=max_results)

    console.print("[green]Stage 1 discovery completed.[/green]")
    console.print(f"Run ID: [bold]{manifest['run_id']}[/bold]")
    console.print(f"Candidate papers: [bold]{manifest['candidate_count']}[/bold]")
    console.print(f"Raw results: {manifest['outputs']['raw_results_dir']}")
    console.print(f"Source manifest: {manifest['outputs']['source_manifest']}")
    console.print(f"Candidate CSV: {manifest['outputs']['candidate_papers']}")


@app.command("rank")
def rank(
    run: str = typer.Option("latest", "--run", help="Run ID to rank, or 'latest'."),
    profile: str | None = typer.Option(None, "--profile", help="Optional ranking profile override."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Run Stage 2 deduplication, role classification, quality tiering, and ranking.

    This command consumes a Stage 1 ``candidate_papers.csv`` file from the run
    folder. It does not download PDFs and does not perform RAG.
    """

    settings = _bootstrap(config)
    init_db(settings)
    pipeline = RankingPipeline(settings)
    try:
        manifest = pipeline.rank(run_id=run, profile=profile)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    console.print("[green]Stage 2 ranking completed.[/green]")
    console.print(f"Run ID: [bold]{manifest['run_id']}[/bold]")
    console.print(f"Canonical papers: [bold]{manifest['canonical_paper_count']}[/bold]")
    console.print(f"Ranked papers: [bold]{manifest['ranked_count']}[/bold]")
    console.print(f"Excluded papers: [bold]{manifest['excluded_count']}[/bold]")
    console.print(f"Canonical CSV: {manifest['outputs']['canonical_papers']}")
    console.print(f"Ranked CSV: {manifest['outputs']['ranked_papers']}")
    console.print(f"Quality tiers: {manifest['outputs']['quality_tiers']}")


@app.command("acquire")
def acquire(
    run: str = typer.Option("latest", "--run", help="Run ID to acquire PDFs for, or 'latest'."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Run Stage 3 legal PDF acquisition and organisational access queue generation.

    This command consumes Stage 2 outputs. It downloads only PDFs that are
    classified as allowed legal sources, writes a legal download manifest, and
    queues important unavailable Tier A/B papers for organisational/manual access.
    It does not parse PDFs and does not perform RAG.
    """

    settings = _bootstrap(config)
    init_db(settings)
    pipeline = AcquisitionPipeline(settings)
    try:
        manifest = pipeline.acquire(run_id=run)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    console.print("[green]Stage 3 acquisition completed.[/green]")
    console.print(f"Run ID: [bold]{manifest['run_id']}[/bold]")
    console.print(f"Downloaded PDFs: [bold]{manifest['downloaded_count']}[/bold]")
    console.print(f"Queued missing papers: [bold]{manifest['queued_count']}[/bold]")
    console.print(f"Failed downloads: [bold]{manifest['failed_download_count']}[/bold]")
    console.print(f"Legal manifest: {manifest['outputs']['legal_download_manifest']}")
    console.print(f"Access queue: {manifest['outputs']['organisational_access_queue']}")
    console.print(f"Critical missing CSV: {manifest['outputs']['critical_missing_papers']}")


@app.command("ingest-pdf")
def ingest_pdf(
    file: Path = typer.Option(..., "--file", "-f", help="Path to an authorised/user-provided PDF."),
    run: str = typer.Option("latest", "--run", help="Run ID to link against, or 'latest'."),
    paper_id: str | None = typer.Option(None, "--paper-id", help="Canonical paper ID to attach the PDF to."),
    doi: str | None = typer.Option(None, "--doi", help="Optional DOI to match against canonical identifiers."),
    title: str | None = typer.Option(None, "--title", help="Optional title override for matching."),
    notes: str | None = typer.Option(None, "--notes", help="Optional ingestion note."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Ingest a manually obtained PDF and attach it to an existing paper record.

    Use this for papers obtained through your organisation, library, author
    contact, or other authorised access. The PDF is stored locally as
    user-provided and non-redistributable by default.
    """

    settings = _bootstrap(config)
    init_db(settings)
    ingestor = ManualPDFIngestor(settings)
    try:
        result = ingestor.ingest(
            file_path=file,
            run_id=run,
            paper_id=paper_id,
            doi=doi,
            title=title,
            notes=notes,
        )
    except Exception as exc:  # noqa: BLE001 - CLI should show clear user-facing message
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    console.print("[green]Manual PDF ingested.[/green]")
    console.print(f"Paper ID: [bold]{result.paper_id}[/bold]")
    console.print(f"PDF ID: [bold]{result.pdf_id}[/bold]")
    console.print(f"Stored path: {result.stored_path}")
    console.print(f"Match: {result.match_method} ({result.match_confidence:.2f})")


@app.command("parse")
def parse(
    run: str = typer.Option("latest", "--run", help="Run ID to parse, or 'latest'."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Parse local PDFs for a run and create chunk records plus FTS index rows.

    Stage 4 uses PyMuPDF extraction and deterministic chunking. OCR, GROBID,
    vector indexing, and RAG are intentionally deferred to later stages.
    """

    settings = _bootstrap(config)
    init_db(settings)
    pipeline = ParseIndexPipeline(settings)
    try:
        manifest = pipeline.parse(run_id=run)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    console.print("[green]Stage 4 parse/index completed.[/green]")
    console.print(f"Run ID: [bold]{manifest['run_id']}[/bold]")
    console.print(f"PDFs considered: [bold]{manifest['pdfs_considered']}[/bold]")
    console.print(f"Parsed PDFs: [bold]{manifest['parsed_count']}[/bold]")
    console.print(f"Indexed chunks: [bold]{manifest['indexed_chunks']}[/bold]")
    console.print(f"Parsed CSV: {manifest['outputs']['parsed_pdfs']}")


@app.command("index")
def index(
    run: str = typer.Option("latest", "--run", help="Run ID to reindex, or 'latest'."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Rebuild SQLite FTS5 index from existing chunk records for a run."""

    settings = _bootstrap(config)
    init_db(settings)
    pipeline = ParseIndexPipeline(settings)
    try:
        manifest = pipeline.index(run_id=run)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    console.print("[green]Stage 4 FTS index rebuilt.[/green]")
    console.print(f"Run ID: [bold]{manifest['run_id']}[/bold]")
    console.print(f"Indexed chunks: [bold]{manifest['indexed_chunks']}[/bold]")


@app.command("ask")
def ask(
    question: str = typer.Option(..., "--question", "-q", help="Question to answer from the local indexed corpus."),
    run: str = typer.Option("latest", "--run", help="Run ID to query, or 'latest'."),
    top_k: int = typer.Option(8, "--top-k", min=1, max=30, help="Number of evidence chunks to retrieve."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Run Stage 5 local RAG/evidence synthesis over indexed chunks.

    This command is local and extractive in Stage 5: it retrieves evidence from
    SQLite FTS/chunks, constructs an evidence pack, writes a cited answer, and
    validates that generated claims cite retrieved evidence.
    """

    settings = _bootstrap(config)
    init_db(settings)
    pipeline = AskPipeline(settings)
    try:
        result = pipeline.ask(question=question, run_id=run, top_k=top_k)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    console.print("[green]Stage 5 local RAG completed.[/green]")
    console.print(f"Run ID: [bold]{result.run_id}[/bold]")
    console.print(f"Answer ID: [bold]{result.answer_id}[/bold]")
    console.print(f"Question type: {result.question_type}")
    console.print(f"Evidence chunks: [bold]{result.evidence_count}[/bold]")
    console.print(f"Citation support rate: [bold]{result.citation_support_rate:.2f}[/bold]")
    console.print(f"Answer: {result.answer_path}")
    console.print(f"Evidence pack: {result.evidence_pack_path}")
    console.print(f"Validation: {result.validation_path}")


@app.command("strategy")
def strategy(
    run: str = typer.Option("latest", "--run", help="Run ID to generate strategy reports for, or 'latest'."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Run Stage 6 research-strategy reports and proposal evidence pack.

    This command consumes ranked papers, access-queue/download status, and any
    indexed local chunks. It generates evidence-grounded literature and proposal
    strategy reports without calling an external LLM.
    """

    settings = _bootstrap(config)
    init_db(settings)
    pipeline = StrategyPipeline(settings)
    try:
        result = pipeline.generate(run_id=run)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    console.print("[green]Stage 6 research-strategy reports completed.[/green]")
    console.print(f"Run ID: [bold]{result.run_id}[/bold]")
    console.print(f"Report ID: [bold]{result.report_id}[/bold]")
    console.print(f"Ranked papers: [bold]{result.ranked_papers}[/bold]")
    console.print(f"Evidence snippets: [bold]{result.evidence_snippets}[/bold]")
    console.print(f"Access queue items: [bold]{result.access_queue_items}[/bold]")
    console.print(f"Output directory: {result.output_dir}")
    console.print(f"Literature brief: {result.literature_brief_path}")
    console.print(f"Proposal pack: {result.proposal_pack_path}")
    console.print(f"Manifest: {result.manifest_path}")


@app.command("monitor-add")
def monitor_add(
    run: str = typer.Option("latest", "--run", help="Baseline run ID to monitor, or 'latest'."),
    cadence: str = typer.Option("weekly", "--cadence", help="Requested cadence label: daily, weekly, monthly, manual."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Create a Stage 7 living-SOTA monitor for an existing run.

    This records monitoring metadata and a reproducible baseline. It does not
    create an OS-level scheduled job; use cron/launchd or run `sota update`
    manually for each monitoring iteration.
    """

    settings = _bootstrap(config)
    init_db(settings)
    pipeline = MonitorPipeline(settings)
    try:
        result = pipeline.add_monitor(run_id=run, cadence=cadence)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    console.print("[green]Stage 7 monitor created.[/green]")
    console.print(f"Monitor ID: [bold]{result.monitor_id}[/bold]")
    console.print(f"Topic: {result.topic}")
    console.print(f"Baseline run: {result.baseline_run_id}")
    console.print(f"Cadence: {result.cadence}")
    console.print(f"Manifest: {result.manifest_path}")
    console.print(f"Next command: sota update --monitor {result.monitor_id}")


@app.command("update")
def update(
    monitor: str | None = typer.Option("latest", "--monitor", help="Monitor ID to update, or 'latest'."),
    run: str | None = typer.Option(None, "--run", help="Baseline run ID. Overrides --monitor when supplied."),
    sources: str | None = typer.Option(None, "--sources", help="Comma-separated discovery sources for the update run."),
    max_results: int | None = typer.Option(None, "--max-results", min=1, help="Max results/source for update discovery."),
    no_discovery: bool = typer.Option(False, "--no-discovery", help="Compare existing outputs only; do not run new discovery."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Run one Stage 7 monitoring/update iteration and produce a change report.

    By default this creates a new Stage 1 discovery run for the baseline topic,
    compares DOI/title fingerprints with the baseline run, writes `what_changed.md`,
    and records update events. It does not automatically rerank, acquire, parse,
    or regenerate strategy reports for the update run.
    """

    settings = _bootstrap(config)
    init_db(settings)
    source_names = [s.strip() for s in sources.split(",") if s.strip()] if sources else None
    pipeline = MonitorPipeline(settings)
    try:
        result = pipeline.update(
            monitor_id=monitor,
            run_id=run,
            sources=source_names,
            max_results=max_results,
            execute_discovery=not no_discovery,
        )
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    console.print("[green]Stage 7 monitoring update completed.[/green]")
    if result.monitor_id:
        console.print(f"Monitor ID: [bold]{result.monitor_id}[/bold]")
    console.print(f"Topic: {result.topic}")
    console.print(f"Baseline run: [bold]{result.baseline_run_id}[/bold]")
    console.print(f"Update run: [bold]{result.update_run_id or 'none'}[/bold]")
    console.print(f"New papers: [bold]{result.new_count}[/bold]")
    console.print(f"Removed/not seen: [bold]{result.removed_count}[/bold]")
    console.print(f"Unchanged: [bold]{result.unchanged_count}[/bold]")
    console.print(f"Change report: {result.changed_report_path}")
    console.print(f"Manifest: {result.manifest_path}")


@app.command("ui")
def ui(
    host: str = typer.Option("localhost", "--host", help="Streamlit server host."),
    port: int = typer.Option(8501, "--port", help="Streamlit server port."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Launch the Stage 7 Streamlit researcher dashboard.

    Install the UI extra first: `python -m pip install -e \".[ui]\"`.
    """

    settings = _bootstrap(config)
    init_db(settings)
    app_path = Path(__file__).parent / "ui" / "streamlit_app.py"
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(app_path),
        "--server.address",
        host,
        "--server.port",
        str(port),
    ]
    try:
        raise typer.Exit(subprocess.call(cmd))
    except ModuleNotFoundError as exc:
        console.print("[red]Streamlit is not installed. Run: python -m pip install -e '.[ui]'[/red]")
        raise typer.Exit(code=2) from exc


@app.command("topic-create")
def topic_create(
    topic: str = typer.Option(..., "--topic", "-t", help="Topic workspace title."),
    profile: str = typer.Option("low_emission_rice", "--profile", help="Topic profile."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Create a Stage 8 topic workspace without creating a separate database."""

    settings = _bootstrap(config)
    init_db(settings)
    result = TopicWorkspaceService(settings).create_topic(topic=topic, profile=profile)
    console.print("[green]Stage 8 topic workspace created.[/green]")
    console.print(f"Topic ID: [bold]{result.topic_id}[/bold]")
    console.print(f"Workspace: {result.workspace_dir}")
    console.print(f"Manifest: {result.manifest_path}")
    console.print(f"High-recall query plan: {result.query_plan_path}")


@app.command("topic-list")
def topic_list(
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """List Stage 8 topic workspaces."""

    settings = _bootstrap(config)
    init_db(settings)
    topics = TopicWorkspaceService(settings).list_topics()
    table = Table(title="Topic Workspaces")
    table.add_column("Topic ID")
    table.add_column("Topic")
    table.add_column("Profile")
    table.add_column("Created")
    for row in topics:
        table.add_row(row["topic_id"], row["topic"], row["profile"], row["created_at"])
    console.print(table)


@app.command("topic-show")
def topic_show(
    topic_id: str = typer.Option(..., "--topic-id", help="Topic workspace ID."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Show one Stage 8 topic workspace."""

    settings = _bootstrap(config)
    init_db(settings)
    try:
        topic = TopicWorkspaceService(settings).get_topic(topic_id)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc
    table = Table(title="Topic Workspace")
    table.add_column("Field")
    table.add_column("Value")
    table.add_row("Topic ID", topic.topic_id)
    table.add_row("Topic", topic.topic)
    table.add_row("Profile", topic.profile)
    table.add_row("Workspace", topic.workspace_dir or "")
    table.add_row("Inclusion", topic.inclusion_criteria or "")
    table.add_row("Exclusion", topic.exclusion_criteria or "")
    console.print(table)


@app.command("topic-switch")
def topic_switch(
    topic_id: str = typer.Option(..., "--topic-id", help="Topic workspace ID."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Set the active topic pointer. This never deletes global or old-topic data."""

    settings = _bootstrap(config)
    init_db(settings)
    try:
        payload = TopicWorkspaceService(settings).switch_topic(topic_id)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc
    console.print("[green]Active topic switched.[/green]")
    console.print(f"Topic ID: [bold]{payload['topic_id']}[/bold]")
    console.print(f"Topic: {payload['topic']}")


@app.command("discover-high-recall")
def discover_high_recall(
    topic_id: str = typer.Option(..., "--topic-id", help="Topic workspace ID."),
    sources: str = typer.Option(
        "openalex,semantic_scholar,crossref,unpaywall,pubmed,europe_pmc,datacite,core,manual_curated",
        "--sources",
        help="Comma-separated Stage 8 sources.",
    ),
    max_results: int = typer.Option(25, "--max-results", min=1, help="Maximum results per generated query."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Run Stage 8 high-recall discovery and link canonical papers to a topic."""

    settings = _bootstrap(config)
    init_db(settings)
    source_names = [s.strip() for s in sources.split(",") if s.strip()]
    pipeline = HighRecallDiscoveryPipeline(settings)
    try:
        manifest = pipeline.discover(topic_id=topic_id, source_names=source_names, max_results=max_results)
    except (FileNotFoundError, ValueError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc
    console.print("[green]Stage 8 high-recall discovery completed.[/green]")
    console.print(f"Topic ID: [bold]{manifest['topic_id']}[/bold]")
    console.print(f"Run ID: [bold]{manifest['run_id']}[/bold]")
    console.print(f"Candidates: [bold]{manifest['candidate_count']}[/bold]")
    console.print(f"Linked papers: [bold]{manifest['linked_paper_count']}[/bold]")
    console.print(f"Query plan: {manifest['outputs']['high_recall_query_plan']}")
    console.print(f"Source contribution: {manifest['outputs']['source_contribution_report']}")


@app.command("rank-topic")
def rank_topic_command(
    topic_id: str = typer.Option(..., "--topic-id", help="Topic workspace ID."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Run Stage 8 topic-specific relevance scoring and ranking."""

    settings = _bootstrap(config)
    init_db(settings)
    try:
        manifest = run_topic_ranking(settings, topic_id)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc
    console.print("[green]Stage 8 topic ranking completed.[/green]")
    console.print(f"Topic ID: [bold]{manifest['topic_id']}[/bold]")
    console.print(f"Ranked papers: [bold]{manifest['ranked_count']}[/bold]")
    console.print(f"Excluded papers: [bold]{manifest['excluded_count']}[/bold]")
    console.print(f"Uncertain papers: [bold]{manifest['uncertain_count']}[/bold]")
    console.print(f"Ranked CSV: {manifest['outputs']['topic_ranked_papers']}")


@app.command("review-queue")
def review_queue_command(
    topic_id: str = typer.Option(..., "--topic-id", help="Topic workspace ID."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Show and export the Stage 8 uncertain relevance queue."""

    settings = _bootstrap(config)
    init_db(settings)
    rows = queue_rows(settings, topic_id)
    workspace = TopicWorkspaceService(settings).get_topic(topic_id)
    out = Path(workspace.workspace_dir or settings.app.data_dir / "topics" / topic_id) / "uncertain_relevance_queue.csv"
    write_review_queue_csv(rows, out)
    table = Table(title="Uncertain Relevance Queue")
    for col in ["paper_id", "title", "uncertainty_type", "status"]:
        table.add_column(col)
    for row in rows[:50]:
        table.add_row(row["paper_id"], row["title"][:80], row["uncertainty_type"], row["status"])
    console.print(table)
    console.print(f"Queue CSV: {out}")


@app.command("review-paper")
def review_paper_command(
    topic_id: str = typer.Option(..., "--topic-id", help="Topic workspace ID."),
    paper_id: str = typer.Option(..., "--paper-id", help="Canonical paper ID."),
    decision: str = typer.Option(..., "--decision", help="accept|reject|boost|demote|request_access"),
    reason: str | None = typer.Option(None, "--reason", help="Review reason."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Store a topic-specific human review decision."""

    settings = _bootstrap(config)
    init_db(settings)
    try:
        payload = add_review_decision(settings, topic_id, paper_id, decision, reason)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc
    console.print("[green]Review decision stored.[/green]")
    console.print(json.dumps(payload, indent=2))
    console.print("Re-run: sota rank-topic --topic-id " + topic_id)


@app.command("eval-topic")
def eval_topic_command(
    topic_id: str = typer.Option(..., "--topic-id", help="Topic workspace ID."),
    golden: Path = typer.Option(..., "--golden", help="Golden-topic YAML fixture."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Evaluate topic recall/precision against a golden-topic fixture."""

    settings = _bootstrap(config)
    init_db(settings)
    result = evaluate_topic(settings, topic_id, golden)
    console.print("[green]Golden-topic evaluation completed.[/green]")
    console.print(f"Output: {result.output_path}")
    console.print(json.dumps(result.metrics, indent=2)[:2000])


@app.command("missed-diagnostics")
def missed_diagnostics_command(
    topic_id: str = typer.Option(..., "--topic-id", help="Topic workspace ID."),
    golden: Path = typer.Option(..., "--golden", help="Golden-topic YAML fixture."),
    config: str | None = typer.Option(None, "--config", help="Path to YAML config."),
) -> None:
    """Generate missed-paper diagnostics for a golden-topic fixture."""

    settings = _bootstrap(config)
    init_db(settings)
    result = missed_diagnostics(settings, topic_id, golden)
    console.print("[green]Missed-paper diagnostics completed.[/green]")
    console.print(f"Missed/diagnostic count: [bold]{result['missed_count']}[/bold]")
    console.print(f"Markdown: {result['markdown']}")
    console.print(f"CSV: {result['csv']}")


if __name__ == "__main__":
    app()
