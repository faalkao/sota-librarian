import json
from pathlib import Path

import httpx

from sota_librarian.config import get_settings
from sota_librarian.http.cache import DiskHTTPCache
from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.http.rate_limiter import RateLimiter
from sota_librarian.sources.arxiv import ArxivAdapter
from sota_librarian.sources.crossref import CrossrefAdapter
from sota_librarian.sources.openalex import OpenAlexAdapter
from sota_librarian.sources.semantic_scholar import SemanticScholarAdapter
from sota_librarian.sources.unpaywall import UnpaywallAdapter


def make_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    monkeypatch.setenv("SOTA_UNPAYWALL_EMAIL", "test@example.com")
    monkeypatch.setenv("SOTA_CROSSREF_MAILTO", "test@example.com")
    get_settings.cache_clear()
    return get_settings("configs/default.yaml")


def make_client(settings, tmp_path, handler):
    return ScholarlyHTTPClient(
        settings,
        transport=httpx.MockTransport(handler),
        rate_limiter=RateLimiter({}),
        cache=DiskHTTPCache(tmp_path / "cache", enabled=False),
    )


def test_arxiv_adapter_search_and_normalise(monkeypatch, tmp_path):
    settings = make_settings(monkeypatch, tmp_path)
    xml = """
    <feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
      <entry>
        <id>http://arxiv.org/abs/2401.00001v1</id>
        <title> Test EO Foundation Model </title>
        <summary> A remote sensing foundation model. </summary>
        <published>2024-01-02T00:00:00Z</published>
        <updated>2024-01-03T00:00:00Z</updated>
        <author><name>Ada Lovelace</name></author>
        <arxiv:doi>10.1234/test</arxiv:doi>
        <link title="pdf" href="http://arxiv.org/pdf/2401.00001v1" />
      </entry>
    </feed>
    """

    def handler(request):
        return httpx.Response(200, text=xml)

    adapter = ArxivAdapter(make_client(settings, tmp_path, handler))
    records = adapter.search(adapter.build_queries("EO foundation model", 1)[0])
    candidate = adapter.normalise(records[0])

    assert len(records) == 1
    assert candidate.title == "Test EO Foundation Model"
    assert candidate.arxiv_id == "2401.00001"
    assert candidate.doi == "10.1234/test"
    assert candidate.is_open_access is True


def test_openalex_adapter_search_and_normalise(monkeypatch, tmp_path):
    settings = make_settings(monkeypatch, tmp_path)
    payload = {
        "results": [
            {
                "id": "https://openalex.org/W1",
                "display_name": "OpenAlex EO Paper",
                "doi": "https://doi.org/10.1000/oa",
                "publication_year": 2025,
                "publication_date": "2025-03-01",
                "cited_by_count": 12,
                "authorships": [{"author": {"display_name": "Grace Hopper"}}],
                "primary_location": {"source": {"display_name": "Test Journal"}},
                "open_access": {"is_oa": True, "oa_status": "gold"},
                "best_oa_location": {"pdf_url": "https://example.org/paper.pdf", "license": "cc-by"},
                "abstract_inverted_index": {"hello": [0], "world": [1]},
            }
        ]
    }

    def handler(request):
        return httpx.Response(200, json=payload)

    adapter = OpenAlexAdapter(make_client(settings, tmp_path, handler), settings)
    records = adapter.search(adapter.build_queries("EO", 1)[0])
    candidate = adapter.normalise(records[0])

    assert candidate.openalex_id == "https://openalex.org/W1"
    assert candidate.doi == "10.1000/oa"
    assert candidate.abstract == "hello world"
    assert candidate.best_oa_pdf_url == "https://example.org/paper.pdf"


def test_semantic_scholar_adapter_search_and_normalise(monkeypatch, tmp_path):
    settings = make_settings(monkeypatch, tmp_path)
    payload = {
        "data": [
            {
                "paperId": "S2ID",
                "title": "Semantic Scholar EO Paper",
                "abstract": "An abstract.",
                "venue": "NeurIPS",
                "year": 2024,
                "publicationDate": "2024-12-01",
                "citationCount": 7,
                "referenceCount": 30,
                "isOpenAccess": True,
                "openAccessPdf": {"url": "https://example.org/s2.pdf"},
                "externalIds": {"DOI": "10.1000/s2", "ArXiv": "2401.1"},
                "authors": [{"name": "Alan Turing"}],
                "url": "https://semanticscholar.org/paper/S2ID",
            }
        ]
    }

    def handler(request):
        return httpx.Response(200, json=payload)

    adapter = SemanticScholarAdapter(make_client(settings, tmp_path, handler), settings)
    records = adapter.search(adapter.build_queries("EO", 1)[0])
    candidate = adapter.normalise(records[0])

    assert candidate.semantic_scholar_id == "S2ID"
    assert candidate.doi == "10.1000/s2"
    assert candidate.arxiv_id == "2401.1"
    assert candidate.pdf_url == "https://example.org/s2.pdf"


def test_crossref_adapter_search_and_normalise(monkeypatch, tmp_path):
    settings = make_settings(monkeypatch, tmp_path)
    payload = {
        "message": {
            "items": [
                {
                    "DOI": "10.1000/cr",
                    "title": ["Crossref EO Paper"],
                    "container-title": ["Journal of Tests"],
                    "published-online": {"date-parts": [[2023, 5, 2]]},
                    "author": [{"given": "Katherine", "family": "Johnson"}],
                    "URL": "https://doi.org/10.1000/cr",
                    "reference-count": 42,
                    "license": [{"URL": "https://creativecommons.org/licenses/by/4.0/"}],
                }
            ]
        }
    }

    def handler(request):
        return httpx.Response(200, json=payload)

    adapter = CrossrefAdapter(make_client(settings, tmp_path, handler), settings)
    records = adapter.search(adapter.build_queries("EO", 1)[0])
    candidate = adapter.normalise(records[0])

    assert candidate.title == "Crossref EO Paper"
    assert candidate.doi == "10.1000/cr"
    assert candidate.year == 2023
    assert candidate.license == "https://creativecommons.org/licenses/by/4.0/"


def test_unpaywall_adapter_lookup_and_normalise(monkeypatch, tmp_path):
    settings = make_settings(monkeypatch, tmp_path)
    payload = {
        "doi": "10.1000/upw",
        "title": "Unpaywall OA Paper",
        "year": 2022,
        "is_oa": True,
        "oa_status": "green",
        "doi_url": "https://doi.org/10.1000/upw",
        "best_oa_location": {
            "url": "https://repo.example/paper",
            "url_for_pdf": "https://repo.example/paper.pdf",
            "license": "cc-by",
        },
        "z_authors": [{"given": "Mary", "family": "Jackson"}],
    }

    def handler(request):
        assert "email" in request.url.params
        return httpx.Response(200, json=payload)

    adapter = UnpaywallAdapter(make_client(settings, tmp_path, handler), settings)
    record = adapter.lookup_doi("10.1000/upw")
    candidate = adapter.normalise(record)

    assert candidate.doi == "10.1000/upw"
    assert candidate.is_open_access is True
    assert candidate.best_oa_pdf_url == "https://repo.example/paper.pdf"
