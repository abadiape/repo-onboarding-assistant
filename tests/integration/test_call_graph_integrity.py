"""Structural checks for artifacts produced by a repository analysis."""
import json
import os
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def artifacts(request):
    output_dir = Path(os.environ.get(
        "CALL_GRAPH_ARTIFACT_DIR", Path(__file__).resolve().parents[2] / "outputs"
    ))
    paths = [output_dir / "repository_symbols.json", output_dir / "call_graph.json"]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        pytest.fail(
            "Call graph integrity artifacts are missing: " + ", ".join(missing)
            + ". Run repository analysis first or set CALL_GRAPH_ARTIFACT_DIR.",
            pytrace=False,
        )
    with paths[0].open(encoding="utf-8") as file:
        symbols = json.load(file)["symbols"]
    with paths[1].open(encoding="utf-8") as file:
        graph = json.load(file)
    if request.config.getoption("verbose") > 0:
        edges = graph["edges"]
        nodes = graph.get("nodes")
        node_count = len(nodes) if nodes is not None else len({
            identifier for edge in edges
            for identifier in (edge.get("caller_id"), edge.get("callee_id"))
            if identifier is not None
        })
        resolved = sum(edge.get("resolution_type") != "unresolved" for edge in edges)
        print(
            f"\nSymbols: {len(symbols)}\nNodes: {node_count}\nEdges: {len(edges)}"
            f"\nResolved: {resolved}\nUnresolved: {len(edges) - resolved}"
        )
    return symbols, graph


def symbol_ids(symbols):
    return {symbol["id"] for symbol in symbols}


def dangling_edge_report(symbols, edges):
    names = {symbol["id"]: symbol.get("qualified_name", symbol["id"]) for symbol in symbols}
    details = []
    count = 0
    for edge in edges:
        caller_id = edge.get("caller_id")
        callee_id = edge.get("callee_id")
        problems = []
        if caller_id not in names:
            problems.append("unknown caller")
        if callee_id is None and edge.get("resolution_type") != "unresolved":
            problems.append("missing resolved callee")
        elif callee_id is not None and callee_id not in names:
            problems.append("unknown callee")
        if not problems:
            continue
        count += 1
        if len(details) < 20:
            caller = names.get(caller_id, f"<unknown: {caller_id}>")
            callee = edge.get("callee_name") or names.get(callee_id, f"<unknown: {callee_id}>")
            details.append(
                f"caller={caller}; callee={callee}; "
                f"file={edge.get('file_path', '<unknown>')}; "
                f"line={edge.get('line_number', '<unknown>')}; "
                f"{', '.join(problems)}"
            )
    if not count:
        return ""
    return f"Dangling edges: {count} (showing first {len(details)})\n" + "\n".join(details)


def test_dangling_edges(artifacts):
    symbols, graph = artifacts
    report = dangling_edge_report(symbols, graph["edges"])
    if report:
        pytest.fail(report, pytrace=False)


def test_all_caller_ids_exist(artifacts):
    symbols, graph = artifacts
    ids = symbol_ids(symbols)
    for edge in graph["edges"]:
        assert edge.get("caller_id") in ids, (
            f"Call graph contains caller_id not present in repository_symbols.json: {edge}"
        )


def test_all_resolved_callee_ids_exist(artifacts):
    symbols, graph = artifacts
    ids = symbol_ids(symbols)
    for edge in graph["edges"]:
        if edge["resolution_type"] != "unresolved":
            assert edge.get("callee_id") is not None and edge["callee_id"] in ids, (
                f"Resolved edge points to unknown symbol: {edge}"
            )


def test_resolution_consistency(artifacts):
    _, graph = artifacts
    for edge in graph["edges"]:
        resolution = edge.get("resolution_type")
        confidence = edge.get("confidence")
        numeric = isinstance(confidence, (int, float)) and not isinstance(confidence, bool)
        consistent = (
            isinstance(resolution, str) and bool(resolution) and numeric
            and (
                confidence != 1.0 if resolution == "unresolved"
                else edge.get("callee_id") is not None and confidence > 0
            )
        )
        assert consistent, f"Inconsistent resolution metadata detected: {edge}"


def test_unique_symbol_ids(artifacts):
    symbols, _ = artifacts
    assert len(symbols) == len(symbol_ids(symbols)), "Duplicate symbol IDs detected"


def test_graph_node_coverage(artifacts):
    symbols, graph = artifacts
    ids = symbol_ids(symbols)
    for node in graph.get("nodes", []):
        node_id = node.get("id") if isinstance(node, dict) else node
        assert isinstance(node_id, str) and node_id in ids, (
            f"Graph contains node references missing from symbol catalog: {node}"
        )
    for edge in graph["edges"]:
        for node_id in (edge.get("caller_id"), edge.get("callee_id")):
            if node_id is not None:
                assert node_id in ids, (
                    f"Graph contains node references missing from symbol catalog: {edge}"
                )


def test_dangling_edge_report_limits_and_identifies_failures():
    symbols = [{"id": "caller", "qualified_name": "app.checkout"}]
    edges = [
        {
            "caller_id": "missing" if line == 1 else "caller",
            "callee_id": None,
            "callee_name": f"target_{line}",
            "resolution_type": "direct",
            "file_path": "app.py",
            "line_number": line,
        }
        for line in range(1, 26)
    ]
    report = dangling_edge_report(symbols, edges)
    lines = report.splitlines()
    assert lines[0] == "Dangling edges: 25 (showing first 20)"
    assert len(lines) == 21
    assert "caller=<unknown: missing>; callee=target_1; file=app.py; line=1;" in lines[1]
    assert "unknown caller, missing resolved callee" in lines[1]
    assert "caller=app.checkout; callee=target_20; file=app.py; line=20;" in lines[-1]


def test_dangling_edge_report_accepts_unresolved_null_callee():
    symbols = [{"id": "caller", "qualified_name": "app.run"}]
    edge = {
        "caller_id": "caller", "callee_id": None, "callee_name": "external",
        "resolution_type": "unresolved", "file_path": "app.py", "line_number": 2,
    }
    assert dangling_edge_report(symbols, [edge]) == ""
    edge["callee_id"] = "missing"
    assert "unknown callee" in dangling_edge_report(symbols, [edge])
