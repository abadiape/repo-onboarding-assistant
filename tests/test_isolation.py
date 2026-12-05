from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from analyzers.repository_scan import scan_repository
from analyzers.scan_io import ScanContext, get_active_context, read_text_cached
from skills.onboarding_skill import analyze_phase, render_phase, run_onboarding, scan_phase, write_phase

FIXTURE = Path(__file__).parent / "fixtures" / "framework_repo"


def test_scan_context_evicts_old_entries_to_stay_within_budget(tmp_path, caplog):
    caplog.set_level(logging.DEBUG, logger="analyzers.scan_io")
    first, second = tmp_path / "a.txt", tmp_path / "b.txt"
    first.write_text("12345", encoding="utf-8")
    second.write_text("67890", encoding="utf-8")
    context = ScanContext(root=tmp_path, max_cache_bytes=7)

    assert read_text_cached(first, context=context) == "12345"
    assert read_text_cached(second, context=context) == "67890"
    assert set(context.text_cache) == {second}
    assert context.cached_bytes == 5
    assert "Evicting cached file" in caplog.text

    first.write_text("changed", encoding="utf-8")
    assert read_text_cached(first, context=context) == "changed"
    assert read_text_cached(second, context=context) == "67890"
    assert context.cached_bytes <= 7


def test_scan_context_defaults_to_50_mib_cache(tmp_path):
    assert ScanContext(root=tmp_path).max_cache_bytes == 50 * 1024 * 1024


def test_sequential_scans_with_different_roots_do_not_share_cache(tmp_path):
    repos = []
    for name, dependency in (("one", "flask"), ("two", "django")):
        repo = tmp_path / name
        repo.mkdir()
        (repo / "requirements.txt").write_text(f"{dependency}\n", encoding="utf-8")
        repos.append(repo)

    first = scan_repository(repos[0])
    second = scan_repository(repos[1])

    assert "Flask" in first.frameworks and "Django" not in first.frameworks
    assert "Django" in second.frameworks and "Flask" not in second.frameworks
    assert get_active_context() is None


def _normalized_tree(out: Path) -> dict[str, str]:
    tree = {}
    for path in sorted(out.iterdir()):
        text = path.read_text(encoding="utf-8")
        if path.name == "manifest.json":
            data = json.loads(text)
            data.pop("generated_at", None)
            text = json.dumps(data, sort_keys=True).replace(str(out), "OUT")
        else:
            text = text.replace(str(out), "OUT")
        tree[path.name] = text
    return tree


def test_parallel_run_onboarding_produces_identical_trees(tmp_path):
    outs = [tmp_path / "a", tmp_path / "b"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda out: run_onboarding(FIXTURE, out, allow_outside=True), outs))

    assert _normalized_tree(outs[0]) == _normalized_tree(outs[1])


def test_write_phase_registry_covers_every_written_artifact(tmp_path):
    model = scan_phase(FIXTURE)
    rendered = render_phase(model, analyze_phase(model))
    expected = set(rendered) | {"knowledge_hub.html"}
    registry = write_phase(tmp_path, rendered)

    written = {path.name for path in tmp_path.iterdir()}
    registered = {artifact.name for artifact in registry.list_artifacts()}
    assert expected <= written
    assert registered <= written
    assert {name for name in written if name.endswith((".json", ".md", ".mmd"))} <= (
        registered | {"knowledge_hub.json"}
    )
