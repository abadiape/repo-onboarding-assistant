from __future__ import annotations

from pathlib import Path

import pytest

from skills.onboarding_skill import (
    analyze_phase,
    render_phase,
    run_onboarding,
    scan_phase,
    write_phase,
)

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("fixture", ["framework_repo", "relationship_repo"])
def test_split_phases_match_run_onboarding(tmp_path, fixture):
    # Same-length directory names keep path-dependent manifest sizes equal.
    whole, phased = tmp_path / "a", tmp_path / "b"
    run_onboarding(FIXTURES / fixture, whole)

    model = scan_phase(FIXTURES / fixture)
    rendered = render_phase(model, analyze_phase(model))
    registry = write_phase(phased, rendered)

    names = sorted(path.name for path in whole.iterdir())
    assert names == sorted(path.name for path in phased.iterdir())
    assert {artifact.name for artifact in registry.list_artifacts()} <= set(names)
    for name in names:
        if name == "manifest.json":  # carries a timestamp and output paths
            continue
        assert (whole / name).read_text(encoding="utf-8") == (
            phased / name
        ).read_text(encoding="utf-8"), name


def test_render_phase_is_pure(tmp_path):
    model = scan_phase(FIXTURES / "framework_repo")
    rendered = render_phase(model, analyze_phase(model))
    assert not list(tmp_path.iterdir())
    assert "summary.md" in rendered and "knowledge_hub.json" in rendered
