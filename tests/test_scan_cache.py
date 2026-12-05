from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from analyzers import scan_io
from analyzers.repository_scan import scan_repository
from skills.onboarding_skill import run_onboarding

FIXTURES = Path(__file__).parent / "fixtures"


def _make_repo(root: Path) -> None:
    (root / "pyproject.toml").write_text(
        '[build-system]\nrequires=["setuptools"]\nbuild-backend="setuptools.build_meta"\n'
        '[project]\nname="x"\ndependencies=["flask", "pytest"]\n',
        encoding="utf-8",
    )
    (root / "requirements.txt").write_text("flask\npytest\n", encoding="utf-8")
    (root / "package.json").write_text(
        '{"scripts": {"build": "tsc", "test": "jest"}, "dependencies": {"react": "1"}}',
        encoding="utf-8",
    )
    (root / "app.py").write_text("print('hi')\n", encoding="utf-8")


def test_manifests_are_read_at_most_once(tmp_path, monkeypatch):
    _make_repo(tmp_path)
    reads: Counter[Path] = Counter()
    original = scan_io.safe_read_bytes

    def counting(path: Path, limit: int) -> bytes | None:
        reads[path] += 1
        return original(path, limit)

    monkeypatch.setattr(scan_io, "safe_read_bytes", counting)
    scan_repository(tmp_path)

    manifests = {
        p: n for p, n in reads.items()
        if p.name in {"pyproject.toml", "requirements.txt", "package.json"}
    }
    assert len(manifests) == 3
    assert all(count == 1 for count in manifests.values()), manifests


def test_scan_context_rejects_paths_outside_root(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    reads: list[Path] = []
    monkeypatch.setattr(
        scan_io,
        "safe_read_bytes",
        lambda path, limit: reads.append(path) or outside.read_bytes()[:limit],
    )

    assert scan_io.read_text_cached(outside, context=scan_io.ScanContext(root=root)) == ""
    assert reads == []


def test_scan_context_rejects_symlinked_paths(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    link = root / "linked.txt"
    link.symlink_to(outside)
    reads: list[Path] = []
    monkeypatch.setattr(
        scan_io,
        "safe_read_bytes",
        lambda path, limit: reads.append(path) or outside.read_bytes()[:limit],
    )

    assert scan_io.read_text_cached(link, context=scan_io.ScanContext(root=root)) == ""
    assert reads == []


def test_cache_does_not_leak_between_scans(tmp_path):
    _make_repo(tmp_path)
    first = scan_repository(tmp_path)
    (tmp_path / "requirements.txt").write_text("django\n", encoding="utf-8")
    second = scan_repository(tmp_path)
    assert "Django" in second.frameworks
    assert "Django" not in first.frameworks


def _old_groupings(relationships: list[dict[str, Any]]) -> dict[str, Any]:
    framework = [r for r in relationships if r["framework_metadata"].get("framework")]
    return {
        "framework_relationships": framework,
        "framework_relationships_by_type": {
            kind: [r for r in framework if r["relationship_type"] == kind]
            for kind in sorted({r["relationship_type"] for r in framework})
        },
        "unresolved_framework_relationships": [
            r for r in framework
            if r["source_id"].startswith("unresolved:")
            or r["target_id"].startswith("unresolved:")
            or r["framework_metadata"].get("resolution_status") in {"unresolved", "ambiguous"}
            or r["framework_metadata"].get("receiver_resolution_status") == "ambiguous"
        ],
        "partial_framework_relationships": [
            r for r in framework
            if r["framework_metadata"].get("resolution_status") == "partial"
        ],
        "imports": [r for r in relationships if r["relationship_type"] == "IMPORTS"],
        "framework_routes": [
            r for r in relationships if r["relationship_type"] == "DECLARES_ROUTE"
        ],
    }


@pytest.mark.parametrize("fixture", ["framework_repo", "relationship_repo", "synthetic_resolver_repo"])
def test_grouped_relationships_match_old_comprehensions(tmp_path, fixture):
    run_onboarding(FIXTURES / fixture, tmp_path, allow_outside=True)
    knowledge = json.loads((tmp_path / "repository_knowledge.json").read_text(encoding="utf-8"))
    expected = _old_groupings(knowledge["relationships"])
    for key, value in expected.items():
        assert knowledge[key] == value, key
