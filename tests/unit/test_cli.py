from typer.testing import CliRunner

from sota_librarian.cli import app
from sota_librarian.config import get_settings

runner = CliRunner()


def test_cli_config_check(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    get_settings.cache_clear()

    result = runner.invoke(app, ["config-check", "--config", "configs/default.yaml"])

    assert result.exit_code == 0
    assert "SOTA Librarian" in result.output


def test_cli_run_creates_placeholder(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    get_settings.cache_clear()

    result = runner.invoke(
        app,
        ["run", "--config", "configs/default.yaml", "--topic", "AI foundation models for EO"],
    )

    assert result.exit_code == 0
    assert "Created Stage 0 run placeholder" in result.output
