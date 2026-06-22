import pytest

from sota_librarian.sources.google_scholar_manual import GoogleScholarManualAdapter
from sota_librarian.sources.scopus import ScopusAdapter
from sota_librarian.sources.web_of_science import WebOfScienceAdapter
from sota_librarian.sources.cab_abstracts import CABAbstractsAdapter
from sota_librarian.sources.base import SourceQuery


class DummySettings:
    class env:
        scopus_api_key = None
        web_of_science_api_key = None
        cab_abstracts_api_key = None


def test_google_scholar_is_manual_only():
    adapter = GoogleScholarManualAdapter(None, DummySettings())
    assert adapter.supports_topic_search is False
    with pytest.raises(RuntimeError, match="manual-import-only"):
        adapter.search(SourceQuery(source="google_scholar_manual", query_text="rice methane"))


def test_subscription_placeholders_fail_gracefully_without_credentials():
    for cls, name in [
        (ScopusAdapter, "scopus"),
        (WebOfScienceAdapter, "web_of_science"),
        (CABAbstractsAdapter, "cab_abstracts"),
    ]:
        adapter = cls(None, DummySettings())
        with pytest.raises(RuntimeError):
            adapter.search(SourceQuery(source=name, query_text="rice methane"))
