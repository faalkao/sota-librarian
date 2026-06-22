import csv
import json

import httpx
from sqlalchemy import func, select

from sota_librarian.config import get_settings
from sota_librarian.db.models import RawSourceResult, SearchRun, SourceQuery
from sota_librarian.db.session import session_scope
from sota_librarian.discovery.pipeline import DiscoveryService
from sota_librarian.http.cache import DiskHTTPCache
from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.http.rate_limiter import RateLimiter


ARXIV_XML = """
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2401.00001v1</id>
    <title>EO Foundation Model</title>
    <summary>A foundation model for satellite imagery.</summary>
    <published>2024-01-02T00:00:00Z</published>
    <author><name>Researcher One</name></author>
    <arxiv:doi>10.1000/example</arxiv:doi>
    <link title="pdf" href="http://arxiv.org/pdf/2401.00001v1" />
  </entry>
</feed>
"""


def test_stage1_discovery_pipeline_with_mocked_sources(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    monkeypatch.setenv("SOTA_UNPAYWALL_EMAIL", "test@example.com")
    monkeypatch.setenv("SOTA_CROSSREF_MAILTO", "test@example.com")
    get_settings.cache_clear()
    settings = get_settings("configs/default.yaml")

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "export.arxiv.org":
            return httpx.Response(200, text=ARXIV_XML)
        if host == "api.openalex.org":
            return httpx.Response(200, json={"results": []})
        if host == "api.semanticscholar.org":
            return httpx.Response(200, json={"data": []})
        if host == "api.crossref.org":
            return httpx.Response(200, json={"message": {"items": []}})
        if host == "api.unpaywall.org":
            return httpx.Response(
                200,
                json={
                    "doi": "10.1000/example",
                    "title": "EO Foundation Model",
                    "year": 2024,
                    "is_oa": True,
                    "oa_status": "green",
                    "best_oa_location": {
                        "url": "https://repo.example/paper",
                        "url_for_pdf": "https://repo.example/paper.pdf",
                        "license": "cc-by",
                    },
                },
            )
        return httpx.Response(404)

    http = ScholarlyHTTPClient(
        settings,
        transport=httpx.MockTransport(handler),
        rate_limiter=RateLimiter({}),
        cache=DiskHTTPCache(tmp_path / "cache", enabled=False),
    )
    service = DiscoveryService(settings, http=http)
    manifest = service.discover(
        "AI foundation models for Earth observation",
        ["arxiv", "openalex", "semantic_scholar", "crossref", "unpaywall"],
        max_results=1,
    )

    run_dir = settings.app.run_dir / manifest["run_id"]
    assert (run_dir / "raw_results").exists()
    assert (run_dir / "source_manifest.json").exists()
    assert (run_dir / "candidate_papers.csv").exists()

    rows = list(csv.DictReader((run_dir / "candidate_papers.csv").open()))
    assert len(rows) == 1
    assert rows[0]["title"] == "EO Foundation Model"
    assert rows[0]["doi"] == "10.1000/example"
    assert rows[0]["best_oa_pdf_url"] == "https://repo.example/paper.pdf"

    source_manifest = json.loads((run_dir / "source_manifest.json").read_text())
    assert source_manifest["unpaywall"]["raw_records"] == 1

    with session_scope(settings) as session:
        assert session.scalar(select(func.count()).select_from(SearchRun)) == 1
        assert session.scalar(select(func.count()).select_from(SourceQuery)) == 5
        assert session.scalar(select(func.count()).select_from(RawSourceResult)) == 2


def test_discovery_continues_when_one_source_is_rate_limited(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data2"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data2" / "indexes" / "sqlite" / "test.db"))
    monkeypatch.setenv("SOTA_UNPAYWALL_EMAIL", "test@example.com")
    monkeypatch.setenv("SOTA_CROSSREF_MAILTO", "test@example.com")
    get_settings.cache_clear()
    settings = get_settings("configs/default.yaml")

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "export.arxiv.org":
            return httpx.Response(200, text=ARXIV_XML)
        if host == "api.semanticscholar.org":
            return httpx.Response(429, json={"message": "rate limited"})
        if host == "api.unpaywall.org":
            return httpx.Response(
                200,
                json={
                    "doi": "10.1000/example",
                    "title": "EO Foundation Model",
                    "year": 2024,
                    "is_oa": True,
                    "oa_status": "green",
                    "best_oa_location": {"url_for_pdf": "https://repo.example/paper.pdf"},
                },
            )
        return httpx.Response(200, json={"results": [], "data": [], "message": {"items": []}})

    http = ScholarlyHTTPClient(
        settings,
        transport=httpx.MockTransport(handler),
        rate_limiter=RateLimiter({}),
        cache=DiskHTTPCache(tmp_path / "cache2", enabled=False),
    )
    service = DiscoveryService(settings, http=http)
    manifest = service.discover(
        "AI foundation models for Earth observation",
        ["arxiv", "semantic_scholar", "unpaywall"],
        max_results=1,
    )

    run_dir = settings.app.run_dir / manifest["run_id"]
    rows = list(csv.DictReader((run_dir / "candidate_papers.csv").open()))
    assert len(rows) == 1
    source_manifest = json.loads((run_dir / "source_manifest.json").read_text())
    assert source_manifest["semantic_scholar"]["status"] == "failed"
    assert source_manifest["semantic_scholar"]["failed_queries"] == 1
    assert source_manifest["arxiv"]["status"] == "completed"
    assert rows[0]["best_oa_pdf_url"] == "https://repo.example/paper.pdf"
