import json
from dataclasses import asdict

import pytest

from analyzers.flow_synthesis import CommonPrefix, FlowSynthesizer, extract_activities


def _flow(name, *symbols):
    return {
        "name": name,
        "entry_point": {"type": "CLI", "symbol": symbols[0]},
        "steps": [{"symbol": symbol, "symbol_id": f"id:{symbol}"} for symbol in symbols],
        "edges": [],
    }


@pytest.mark.parametrize(("paths", "expected"), [
    ([], []),
    ([["a", "b"], ["a", "b"]], ["a", "b"]),
    ([["a", "b", "c"], ["a", "b", "d"]], ["a", "b"]),
    ([["a"], ["b"]], []),
    ([["a"], []], []),
])
def test_common_prefix(paths, expected):
    assert CommonPrefix.find(paths) == expected


def test_normalization_filters_only_configured_names_and_adjacent_duplicates():
    flow = _flow("scan", "main", "scan_repository", "scan_repository", "mod.add", "go", "mod.append")
    family = FlowSynthesizer().build_families([flow])[0]
    assert family.representative_path == ["main", "scan_repository", "go"]
    assert family.member_paths == [flow]
    custom = FlowSynthesizer(utility_symbols={"go"}).build_families([flow])[0]
    assert custom.representative_path == ["main", "scan_repository", "mod.add", "mod.append"]
    unfiltered = FlowSynthesizer(utility_symbols=set()).build_families([flow])[0]
    assert "mod.add" in unfiltered.representative_path


def test_normalization_keeps_entry_point_and_nonconsecutive_repeats():
    flow = _flow("add", "add", "scan_repository", "add", "scan_repository")
    assert FlowSynthesizer().build_families([flow])[0].representative_path == [
        "add", "scan_repository",
    ]
    other = _flow("repeat", "main", "scan_repository", "build_graph", "scan_repository")
    assert FlowSynthesizer().build_families([other])[0].representative_path == [
        "main", "scan_repository", "build_graph", "scan_repository",
    ]


def test_families_group_architectural_stages_preserve_evidence_and_select_representative():
    paths = [
        _flow("short", "main", "run_onboarding", "analyze_architecture", "helper"),
        _flow("rich", "main", "run_onboarding", "analyze_architecture",
              "discover_symbols", "resolve_relationships"),
        _flow("other", "main", "run_onboarding", "build_call_graph", "helper"),
    ]
    synthesizer = FlowSynthesizer()
    families = synthesizer.build_families(paths)
    assert len(families) == 2
    family = next(item for item in families if item.path_count == 2)
    assert family.common_prefix == ["main", "run_onboarding", "analyze_architecture"]
    assert family.representative_path == [step["symbol"] for step in paths[1]["steps"]]
    assert {item["name"] for item in family.member_paths} == {"short", "rich"}
    assert family.unique_suffixes == [["discover_symbols", "resolve_relationships"], ["helper"]]
    assert family.confidence == 0.6
    assert [asdict(item) for item in families] == [
        asdict(item) for item in synthesizer.build_families(list(reversed(paths)))
    ]
    output = [asdict(item) for item in synthesizer.generate_flows(families)]
    assert json.loads(json.dumps(output)) == output
    result = next(item for item in output if item["family_size"] == 2)
    assert result["activities"] == [
        "Architecture Analysis", "Symbol Discovery", "Relationship Resolution",
    ]
    assert result["evidence_paths"] == family.member_paths
    assert result["flow_family_id"] == family.id


def test_symbols_with_same_name_but_different_identity_are_not_grouped():
    first = _flow("one", "main", "analyze_data")
    second = _flow("two", "main", "analyze_data")
    second["steps"][1]["symbol_id"] = "different-id"
    assert len(FlowSynthesizer().build_families([first, second])) == 2


def test_large_branch_set_compresses_to_workflow_families():
    paths = [
        _flow(str(index), "main", "run_onboarding", stage, f"helper_{index}")
        for stage in ("analyze_architecture", "build_call_graph")
        for index in range(50)
    ]
    families = FlowSynthesizer().build_families(paths)
    assert len(families) == 2
    assert [family.path_count for family in families] == [50, 50]


def test_representative_ties_prefer_fewer_filtered_utilities():
    paths = [
        _flow("utility", "main", "scan_repository", "discover_models", "add"),
        _flow("clean", "main", "scan_repository", "discover_symbols"),
    ]
    family = FlowSynthesizer().build_families(paths)[0]
    assert family.representative_path == ["main", "scan_repository", "discover_symbols"]
    assert family.path_count == 2
    assert family.unique_suffixes == [["discover_models"], ["discover_symbols"]]


def test_activity_labels_deduplicate_in_path_order():
    assert extract_activities([
        "scan_repository", "discover_symbols", "scan_repository", "resolve_relationships",
        "build_call_graph", "generate_knowledge_hub", "main",
    ]) == [
        "Repository Scanning", "Symbol Discovery", "Relationship Resolution",
        "Call Graph Construction", "Knowledge Hub Generation",
    ]


def test_invalid_empty_path_is_reported():
    with pytest.raises(ValueError, match="at least one step"):
        FlowSynthesizer().build_families([{"steps": []}])
