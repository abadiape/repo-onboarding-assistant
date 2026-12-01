from dataclasses import asdict

from analyzers.onboarding_prioritization import (
    build_candidate_inventory, generate_onboarding_narrative, rank_candidates,
)


def _inventory():
    workflows = [
        {
            "name": name, "confidence": 0.8, "capabilities": ["Repository Analysis"],
            "source_modules": ["src/scan.py", "tests/test_scan.py"],
            "evidence": [{"type": "module", "source": "src/scan.py"}],
        }
        for name in (
            "Dependency Analysis Workflow", "Repository Understanding Workflow",
            "Knowledge Generation Workflow",
        )
    ]
    capabilities = [
        {
            "name": name, "confidence": 0.8, "source_modules": ["src/scan.py"],
            "evidence": [{"type": "module", "source": "src/scan.py"}],
        }
        for name in ("Repository Analysis", "Knowledge Generation")
    ]
    return build_candidate_inventory(
        [{"title": "Core Workflow", "confidence": 0.7,
          "related_workflows": ["Repository Understanding Workflow"],
          "evidence_sources": [{"type": "module", "name": "src/scan.py"}]}],
        workflows, capabilities,
        [{"title": "Scan Flow", "confidence": 0.8, "representative_path": ["main", "scan"]}],
        [{"file": "src/main.py", "symbol": "main"}],
        [{"file": "src/scan.py", "symbol": "scan", "kind": "symbol",
          "centrality_approximation": 10},
         {"file": "src/core.py", "symbol": "Core", "kind": "architectural_component",
          "significance": 0.8}],
        ["summary.md"],
    )


def test_inventory_normalizes_all_sources_without_scores():
    inventory = _inventory()
    assert {item.type for item in inventory} == {
        "workflow", "capability", "finding", "flow", "entry_point",
        "hotspot", "component", "artifact",
    }
    assert not hasattr(inventory[0], "score")
    assert next(item for item in inventory if item.type == "finding").evidence == [
        {"type": "module", "name": "src/scan.py"},
    ]


def test_ranking_prefers_foundations_and_is_independent_of_input_order():
    inventory = _inventory()
    ranked = rank_candidates(inventory)
    assert [asdict(item) for item in ranked] == [
        asdict(item) for item in rank_candidates(list(reversed(inventory)))
    ]
    workflows = [item for item in ranked if item.type == "workflow"]
    assert workflows[0].name == "Repository Understanding Workflow"
    assert workflows[0].score > next(
        item.score for item in workflows if item.name == "Dependency Analysis Workflow"
    )
    assert "evidence breadth" in workflows[0].justification
    assert all(0 <= item.score <= 1 for item in ranked)


def test_narrative_builds_diverse_starts_file_recommendations_and_stages():
    narrative = generate_onboarding_narrative("example", "An example.", _inventory())
    assert [item.type for item in narrative.start_here] == ["workflow", "capability", "finding"]
    assert narrative.critical_components[0].name == "src/main.py"
    assert "tests/test_scan.py" not in [item.name for item in narrative.critical_components]
    assert any(item.name == "src/scan.py" and item.evidence for item in narrative.critical_components)
    assert [stage.order for stage in narrative.learning_path] == [1, 2, 3]
    assert [stage.title for stage in narrative.learning_path] == [
        "Understand the repository", "Explore the architecture", "Explore outputs and knowledge",
    ]
    assert "Knowledge Generation" in [
        item.name for item in narrative.learning_path[2].related_items
    ]


def test_empty_repository_does_not_invent_recommendations():
    inventory = build_candidate_inventory([], [], [], [], [], [], ["summary.md"])
    narrative = generate_onboarding_narrative("empty", "", inventory)
    assert not narrative.start_here and not narrative.learning_path
    assert not narrative.critical_components
    assert "No repository purpose" in narrative.summary
