# SOTA Librarian — Stage 1 Scholarly Discovery MVP

SOTA Librarian is a local, auditable, legally compliant SOTA discovery and research-intelligence engine.

Stage 1 implements metadata-only scholarly discovery. It does **not** download PDFs, perform deduplication/ranking, parse documents, or run RAG yet.

## Implemented in Stage 1

- Installable Python package with Typer CLI.
- SQLite runtime database and Stage 0 schema.
- Cached/retry/rate-limited HTTP client.
- Source adapter contract.
- Source adapters:
  - arXiv
  - OpenAlex
  - Semantic Scholar
  - Crossref
  - Unpaywall DOI enrichment
- Raw response storage into SQLite and `raw_results/` JSON files.
- Basic metadata normalisation into candidate paper records.
- CLI command:

```bash
sota discover --topic "AI foundation models for Earth observation and remote sensing" --sources arxiv,openalex,semantic_scholar,crossref,unpaywall
```

- Outputs:
  - `raw_results/`
  - `source_manifest.json`
  - `candidate_papers.csv`
  - `run_manifest.json`

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Or with `uv`:

```bash
uv venv
source .venv/bin/activate
uv pip install -e ".[dev]"
cp .env.example .env
```

Edit `.env` and add your institutional email/API keys where available.

## Commands

```bash
sota config-check
sota init
sota status
sota discover --topic "AI foundation models for Earth observation and remote sensing" --sources arxiv,openalex,semantic_scholar,crossref,unpaywall --max-results 5
```

## Tests

```bash
pytest
```

Expected current result:

```text
15 passed
```

## Stage boundary

Stage 1 is discovery only. It intentionally does not download PDFs. Legal full-text acquisition and organisational access queue decisions begin in Stage 3.

## Stage 2: deduplication, role classification, quality gate, and ranking

Stage 2 consumes a Stage 1 `candidate_papers.csv` file and produces canonicalised, ranked, and quality-tiered paper outputs. It does **not** download PDFs and does **not** implement RAG.

Run after `sota discover`:

```bash
sota rank --run latest
```

Outputs are written to the relevant run folder:

- `canonical_papers.csv`
- `ranked_papers.csv`
- `excluded_papers_manifest.csv`
- `deduplication_manifest.json`
- `quality_tiers.csv`
- `stage2_rank_manifest.json`

The Stage 2 database persistence writes to:

- `canonical_papers`
- `identifiers`
- `paper_roles`
- `quality_tiers`
- `ranking_scores`

Stage 3 will use these results for legal PDF acquisition and organisational access queue generation.


## Stage 3: legal acquisition and organisational access queue

Stage 3 adds `sota acquire --run latest`. It consumes Stage 2 outputs and:

- downloads only Tier A/B papers whose PDF URL can be classified as an allowed legal source;
- validates downloaded PDF content;
- records legal basis, source URL, checksum, file size, and decision reason;
- writes `legal_download_manifest.json`;
- logs failed downloads to `failed_access_log.csv` and the `errors_warnings` table;
- queues important unavailable papers in:
  - `critical_missing_papers.csv`
  - `organisational_access_queue.md`
  - `library_request_batch.bib`
  - `manual_upload_manifest_template.csv`

Example:

```bash
sota discover --topic "AI foundation models for Earth observation and remote sensing" --sources arxiv,openalex,semantic_scholar,crossref,unpaywall --max-results 5
sota rank --run latest
sota acquire --run latest
```

Stage 3 deliberately does not parse PDFs or implement RAG. Those arrive in later stages.


## Stage 4: Manual PDF ingestion, parsing, and local indexing

Stage 4 adds local document handling. It does not implement RAG yet.

Commands:

```bash
sota ingest-pdf --file ./paper.pdf --run latest --paper-id <paper_id>
sota parse --run latest
sota index --run latest
```

Outputs in the run folder:

- `parsed_pdfs.csv`
- `stage4_parse_index_manifest.json`
- `stage4_index_manifest.json`

Extracted files are stored under `data/library/extracted/<paper_id>/<pdf_id>/`.
User-provided PDFs are stored under `data/library/uploads/<paper_id>/` and marked non-redistributable by default.


## Stage 5: local RAG and evidence synthesis

Stage 5 adds `sota ask`, a local extractive RAG command over parsed/indexed chunks. It does not call external LLMs by default. It writes:

- `answers/<answer_id>/answer.md`
- `answers/<answer_id>/evidence_pack.json`
- `answers/<answer_id>/citation_validation.json`
- `answers/<answer_id>/answer_manifest.json`

Example:

```bash
sota ask --run latest --question "What are the main methods for Earth observation foundation models?" --top-k 8
```


## Stage 6: Research-strategy reports and proposal evidence pack

Stage 6 adds deterministic, local, evidence-grounded strategy reports generated from Stage 2 ranked papers, Stage 3 access/download status, and Stage 4 indexed chunks. It does not call an external LLM.

Run after discovery/ranking/acquisition/parsing:

```bash
sota strategy --run latest
```

Main outputs are written under `data/runs/<run_id>/strategy/` and convenience copies are written at the run root:

- `evidence_grounded_literature_brief.md`
- `proposal_evidence_pack.md`
- `research_gaps.md`
- `methods_comparison_table.csv`
- `dataset_benchmark_table.csv`
- `reading_plan.md`
- `implementation_opportunities.md`
- `sota_shortlist.md`
- `stage6_strategy_manifest.json`

The reports are intentionally conservative: if there are no indexed evidence chunks, the system still generates metadata-based reports but records a warning and asks you to add/parse PDFs before trusting gap or proposal claims.

## Stage 7: Streamlit dashboard and monitoring/update workflow

Stage 7 adds a researcher dashboard plus a living-SOTA update workflow. It preserves run history: update runs do not mutate the baseline run.

Core commands:

```bash
sota monitor-add --run latest --cadence weekly
sota update --monitor latest --sources arxiv,openalex,crossref,unpaywall --max-results 25
```

Outputs are written under:

```text
data/runs/<baseline_run_id>/monitor/update_<timestamp>/
  what_changed.md
  new_papers.csv
  stage7_update_manifest.json
```

Database tables added:

- `topic_monitors`
- `update_events`

Dashboard command:

```bash
python -m pip install -e ".[ui]"
sota ui
```

The Streamlit dashboard provides pages for:

- overview and recent runs;
- reproducible new-topic command generation;
- ranked papers;
- organisational access queue;
- strategy reports;
- monitors and update events;
- local CLI command recipes.

Stage 7 intentionally does not implement automatic background scheduling inside the package. Use cron, launchd, GitHub Actions, or another scheduler to call `sota update --monitor <monitor_id>` at your preferred cadence.


## Stage 8 — high-recall topic workspaces for low-emission rice systems

Stage 8 adds a global-library plus topic-workspace architecture. Papers remain in one canonical library, while topic-specific relevance, rankings, review decisions, and reports are stored separately. The implementation topic used for testing is **Effectively Scale Sustainable Low-Emission Rice Systems**.

Core commands:

```bash
sota topic-create --topic "Effectively Scale Sustainable Low-Emission Rice Systems"
sota topic-list
sota topic-show --topic-id <topic_id>
sota topic-switch --topic-id <topic_id>
sota discover-high-recall --topic-id <topic_id> --sources openalex,semantic_scholar,crossref,unpaywall,pubmed,europe_pmc,datacite,core,manual_curated --max-results 25
sota rank-topic --topic-id <topic_id>
sota review-queue --topic-id <topic_id>
sota review-paper --topic-id <topic_id> --paper-id <paper_id> --decision accept|reject|boost|demote|request_access --reason "..."
sota eval-topic --topic-id <topic_id> --golden tests/fixtures/golden_topics/low_emission_rice.yaml
sota missed-diagnostics --topic-id <topic_id> --golden tests/fixtures/golden_topics/low_emission_rice.yaml
```

Legal/compliance notes: Google Scholar is manual-import-only. Scopus, Web of Science, and CAB Abstracts are credential/subscription placeholders that fail gracefully when keys are absent. Stage 8 does not bypass paywalls and does not implement illegal scraping.
