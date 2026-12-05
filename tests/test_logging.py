"""Logging behaviour of the onboarding CLI and the safe IO helpers."""
from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from analyzers.safe_io import safe_read_text
from analyzers.scan_io import read_text_cached
from skills.onboarding_skill import main

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "ast_repo"


@pytest.fixture(autouse=True)
def restore_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


def test_default_run_emits_expected_lines_on_stdout(tmp_path, capsys):
    assert main([str(FIXTURE), "-o", str(tmp_path), "--allow-outside"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "Repository: ast_repo"
    assert out[1].startswith("Languages:")
    assert any(line.startswith("Start with: ") for line in out)
    assert f"Artifacts written to {tmp_path}:" in out
    assert any(line.startswith("  - ") for line in out)


def test_quiet_silences_stdout(tmp_path, capsys):
    assert main([str(FIXTURE), "-o", str(tmp_path), "--quiet", "--allow-outside"]) == 0
    assert capsys.readouterr().out == ""
    assert (tmp_path / "manifest.json").exists()


def test_relative_output_directory_needs_no_override(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main([str(FIXTURE), "-o", "outputs"]) == 0
    assert (tmp_path / "outputs" / "manifest.json").is_file()


def test_error_is_logged_to_stderr(capsys):
    assert main(["/nonexistent-repo-path"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Error: Repository path does not exist" in captured.err


def test_verbose_emits_debug_on_stderr(tmp_path, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README.md").write_text("# Sample\n", encoding="utf-8")
    assert main([
        str(repo),
        "-o",
        str(tmp_path / "out"),
        "--verbose",
        "--allow-outside",
    ]) == 0
    assert "DEBUG analyzers" in capsys.readouterr().err


def test_unreadable_file_logs_debug_without_crashing(tmp_path, caplog):
    missing = tmp_path / "missing.txt"
    with caplog.at_level(logging.DEBUG):
        assert safe_read_text(missing, 100) is None
        assert read_text_cached(missing) == ""
    assert any(r.levelno == logging.DEBUG for r in caplog.records)
    assert not any(r.levelno >= logging.ERROR for r in caplog.records)

