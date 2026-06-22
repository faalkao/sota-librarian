"""Configuration loading for SOTA Librarian.

Configuration is layered as:
1. YAML file, normally configs/default.yaml
2. environment variables from .env / shell

Stage 0 keeps the model intentionally compact while preserving enough structure
for later source adapters, acquisition, parsing, indexing, and RAG modules.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from sota_librarian.exceptions import ConfigError


class EnvSettings(BaseSettings):
    """Environment-level settings.

    Values can be set in .env. The prefix keeps the project isolated from other
    local Python projects.
    """

    model_config = SettingsConfigDict(env_file=".env", env_prefix="SOTA_", extra="ignore")

    env: str = "local"
    config_path: str = "configs/default.yaml"
    data_dir: str = "data"
    db_path: str = "data/indexes/sqlite/sota_librarian.db"
    log_level: str = "INFO"
    log_json: bool = False
    contact_email: str = "your.email@example.com"
    semantic_scholar_api_key: str | None = None
    openalex_api_key: str | None = None
    core_api_key: str | None = None
    ncbi_api_key: str | None = None
    unpaywall_email: str | None = None
    crossref_mailto: str | None = None
    github_token: str | None = None
    scopus_api_key: str | None = None
    web_of_science_api_key: str | None = None
    cab_abstracts_api_key: str | None = None


class AppConfig(BaseModel):
    name: str = "SOTA Librarian"
    environment: str = "local"
    data_dir: Path = Path("data")
    db_path: Path = Path("data/indexes/sqlite/sota_librarian.db")
    log_dir: Path = Path("data/logs")
    run_dir: Path = Path("data/runs")
    user_agent: str = "sota-librarian/0.1"


class LegalConfig(BaseModel):
    allow_automatic_download: bool = True
    allowed_legal_sources: list[str] = Field(default_factory=list)
    disallowed_sources: list[str] = Field(default_factory=list)
    mark_user_pdfs_non_redistributable: bool = True


class SourcesConfig(BaseModel):
    enabled: list[str] = Field(default_factory=list)
    max_results_per_source: int = 25
    http_timeout_seconds: float = 30.0
    cache_enabled: bool = True
    cache_dir: Path = Path("data/cache/http")
    rate_limits: dict[str, dict[str, Any]] = Field(default_factory=dict)


class RankingConfig(BaseModel):
    default_profile: str = "ai_fast_moving"
    max_candidates: int = 500
    quality_thresholds: dict[str, float] = Field(default_factory=dict)


class AcquisitionConfig(BaseModel):
    download_tiers: list[str] = Field(default_factory=lambda: ["A", "B"])
    metadata_only_tiers: list[str] = Field(default_factory=lambda: ["C"])
    exclude_tiers: list[str] = Field(default_factory=lambda: ["D"])
    preserve_excluded_metadata: bool = True
    max_downloads_per_run: int = 100
    throttle_seconds_per_domain: float = 2.0
    download_timeout_seconds: float = 45.0
    max_pdf_size_mb: int = 100


class ParsingConfig(BaseModel):
    chunk_tokens: int = 800
    chunk_overlap_tokens: int = 100
    min_text_quality_for_no_ocr: float = 0.55
    use_ocr_fallback: bool = False
    use_grobid: bool = False


class IndexingConfig(BaseModel):
    full_text: str = "sqlite_fts5"
    vector_store: str = "none"


class MonitoringConfig(BaseModel):
    default_cadence: str = "weekly"
    default_update_sources: list[str] = Field(default_factory=lambda: ["arxiv", "openalex", "crossref", "unpaywall"])
    max_update_results_per_source: int = 25


class LLMConfig(BaseModel):
    provider: str = "none"
    model: str | None = None
    temperature: float = 0.1


class Settings(BaseModel):
    app: AppConfig = Field(default_factory=AppConfig)
    legal: LegalConfig = Field(default_factory=LegalConfig)
    sources: SourcesConfig = Field(default_factory=SourcesConfig)
    ranking: RankingConfig = Field(default_factory=RankingConfig)
    acquisition: AcquisitionConfig = Field(default_factory=AcquisitionConfig)
    parsing: ParsingConfig = Field(default_factory=ParsingConfig)
    indexing: IndexingConfig = Field(default_factory=IndexingConfig)
    monitoring: MonitoringConfig = Field(default_factory=MonitoringConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    env: EnvSettings = Field(default_factory=EnvSettings)


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"Configuration file not found: {path}")
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"Configuration file must contain a YAML mapping: {path}")
    return data


@lru_cache(maxsize=1)
def get_settings(config_path: str | None = None) -> Settings:
    """Load and validate settings.

    Use this function across the codebase instead of reading environment variables
    directly. Tests can clear the cache with ``get_settings.cache_clear()``.
    """

    load_dotenv()
    env = EnvSettings()
    yaml_path = Path(config_path or env.config_path)
    raw = _load_yaml(yaml_path)

    # Environment variables override the key local paths and logging settings.
    raw.setdefault("app", {})
    raw["app"]["environment"] = env.env
    raw["app"]["data_dir"] = env.data_dir
    raw["app"]["db_path"] = env.db_path
    raw["app"].setdefault("user_agent", f"sota-librarian/0.2 (mailto:{env.contact_email})")

    try:
        return Settings(**raw, env=env)
    except ValidationError as exc:
        raise ConfigError(f"Invalid configuration: {exc}") from exc


def ensure_runtime_directories(settings: Settings) -> None:
    """Create local runtime directories required by Stage 0 and later stages."""

    paths = [
        settings.app.data_dir,
        settings.app.db_path.parent,
        settings.app.log_dir,
        settings.app.run_dir,
        settings.app.data_dir / "library" / "papers",
        settings.app.data_dir / "library" / "uploads",
        settings.app.data_dir / "library" / "extracted",
        settings.app.data_dir / "cache" / "http",
        settings.sources.cache_dir,
        settings.app.data_dir / "indexes" / "sqlite",
        settings.app.data_dir / "topics",
    ]
    for path in paths:
        Path(path).mkdir(parents=True, exist_ok=True)
