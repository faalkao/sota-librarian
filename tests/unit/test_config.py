from pathlib import Path

from sota_librarian.config import ensure_runtime_directories, get_settings


def test_config_loads_default(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    get_settings.cache_clear()

    settings = get_settings("configs/default.yaml")

    assert settings.app.name == "SOTA Librarian"
    assert "arxiv" in settings.sources.enabled
    assert settings.acquisition.download_tiers == ["A", "B"]


def test_runtime_directories_created(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    get_settings.cache_clear()
    settings = get_settings("configs/default.yaml")

    ensure_runtime_directories(settings)

    assert Path(settings.app.data_dir).exists()
    assert Path(settings.app.db_path).parent.exists()
