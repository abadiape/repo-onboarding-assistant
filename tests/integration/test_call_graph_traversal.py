"""Integration tests for call graph navigation and analysis."""
import json
from pathlib import Path
from time import perf_counter

import pytest

from analyzers.call_graph import CallGraphIndex
from analyzers.repository_scan import scan_repository
from models.symbols import CallEdge, Symbol
from skills.onboarding_skill import run_onboarding


@pytest.fixture
def graph_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text(
        "def a():\n"
        "    b(); b(); c(); missing()\n"
        "def b(): c()\n"
        "def c(): a()\n"
        "def orphan(): pass\n"
        "def sink(): pass\n"
        "def external(): missing()\n",
        encoding="utf-8",
    )
    return repo


def test_traversal_and_generated_analysis(graph_repo, tmp_path):
    out = tmp_path / "output"
    run_onboarding(graph_repo, out, allow_outside=True)
    graph = CallGraphIndex.from_files(out / "repository_symbols.json", out / "call_graph.json")
    ids = {symbol.qualified_name: symbol.id for symbol in graph.symbol_index.values()}
    a, b, c = (ids[f"app.{name}"] for name in ("a", "b", "c"))
    external, orphan = ids["app.external"], ids["app.orphan"]

    assert graph.incoming_calls(b) == [a]
    assert graph.outgoing_calls(a) == [b, c]
    assert [edge.caller_id for edge in graph.incoming_call_sites(b)] == [a, a]
    assert [edge.callee_id for edge in graph.outgoing_call_sites(a)] == [b, b, c, None]
    assert graph.downstream_dependencies(a) == [b, c]
    assert graph.upstream_dependencies(c) == [a, b]
    assert graph.downstream_dependencies(b, max_depth=1) == [c]
    assert graph.downstream_dependencies(b, max_depth=2) == [c, a]
    assert graph.upstream_dependencies(c, max_depth=0) == []
    assert graph.find_path(a, c) == [a, c]
    assert graph.find_path(b, a, max_depth=1) is None
    assert graph.find_path(b, a, max_depth=2) == [b, c, a]
    assert graph.find_path(a, a, max_depth=0) == [a]
    assert graph.find_path(a, orphan) is None
    with pytest.raises(KeyError):
        graph.incoming_calls("unknown")
    with pytest.raises(KeyError):
        graph.find_path(a, "unknown")
    with pytest.raises(ValueError):
        graph.downstream_dependencies(a, max_depth=-1)

    analysis = json.loads((out / "call_graph_analysis.json").read_text())
    assert analysis == graph.analyze()
    assert (analysis["total_nodes"], analysis["total_edges"], analysis["resolved_edges"]) == (7, 7, 5)
    assert analysis["resolution_rate"] == 5 / 7
    assert analysis["resolved_dependency_symbol_count"] == 3
    assert analysis["resolved_dependency_coverage"] == 3 / 7
    assert analysis["largest_connected_components"] == [3]
    assert analysis["largest_component_coverage"] == 3 / 7
    assert analysis["edges_by_resolution_type"] == {"direct": 5, "unresolved": 2}
    assert analysis["top_unresolved_callees"] == [{"callee_name": "missing", "count": 2}]
    assert [(item["id"], item["count"]) for item in analysis["top_fan_in"]] == [
        (c, 2), *sorted([(a, 1), (b, 1)])
    ]
    assert [(item["id"], item["count"]) for item in analysis["top_fan_out"]] == [
        (a, 2), *sorted([(b, 1), (c, 1)])
    ]
    assert {item["id"] for item in analysis["isolated_symbols"]} == {
        ids["app"], orphan, ids["app.sink"],
    }
    assert {item["id"] for item in analysis["root_symbols"]} == {
        ids["app"], orphan, ids["app.sink"], external,
    }
    assert {item["id"] for item in analysis["leaf_symbols"]} == {
        ids["app"], orphan, ids["app.sink"],
    }
    assert (analysis["isolated_symbol_count"], analysis["root_symbol_count"],
            analysis["leaf_symbol_count"]) == (3, 4, 3)
    dashboard = (out / "dashboard.html").read_text()
    for expected in (
        "Total nodes: 7", "Total call edges: 7", "Resolution rate: 71.4%",
        "Isolated symbols: 3", "Root symbols: 4", "Leaf symbols: 3",
        "Top Fan-In Symbols", "Top Fan-Out Symbols", "app.a", "app.c",
    ):
        assert expected in dashboard
    manifest = json.loads((out / "manifest.json").read_text())
    assert "call_graph_analysis.json" in {item["name"] for item in manifest["artifacts"]}
    hub = json.loads((out / "knowledge_hub.json").read_text())
    assert "call_graph_analysis.json" in json.dumps(hub)


@pytest.mark.parametrize("framework_import", [
    "from fastapi import FastAPI\napp = FastAPI()\n",
    "from flask import Flask\napp = Flask(__name__)\n",
    "from django.urls import path\nurlpatterns = [path('', handler)]\n",
])
def test_framework_repository_calls_remain_navigable(tmp_path, framework_import):
    (tmp_path / "app.py").write_text(
        "def target(): pass\n"
        "def handler(): target()\n" + framework_import,
        encoding="utf-8",
    )
    model = scan_repository(tmp_path)
    index = CallGraphIndex(model.symbols, model.call_edges)
    ids = {symbol.qualified_name: symbol.id for symbol in model.symbols}
    assert index.find_path(ids["app.handler"], ids["app.target"]) == [
        ids["app.handler"], ids["app.target"],
    ]
    assert index.incoming_calls(ids["app.target"]) == [ids["app.handler"]]
    assert any(edge.callee_id is None for edge in model.call_edges)


def test_existing_framework_fixture_has_cross_module_paths():
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "framework_repo"
    model = scan_repository(fixture)
    graph = CallGraphIndex(model.symbols, model.call_edges)
    ids = {symbol.qualified_name: symbol.id for symbol in model.symbols}
    assert graph.find_path(ids["registry"], ids["services.Service"]) == [
        ids["registry"], ids["services.factory"], ids["services.Service"],
    ]
    assert ids["registry"] in graph.upstream_dependencies(ids["services.Service"])
    assert graph.analyze()["edges_by_resolution_type"]["imported"] > 0


def test_empty_graph_and_invalid_input():
    graph = CallGraphIndex([], [])
    analysis = graph.analyze()
    assert analysis["resolution_rate"] == 0.0
    assert analysis["top_fan_in"] == analysis["top_fan_out"] == []
    assert analysis["root_symbols"] == analysis["leaf_symbols"] == analysis["isolated_symbols"] == []
    assert analysis["resolved_dependency_coverage"] == analysis["largest_component_coverage"] == 0
    with pytest.raises(ValueError):
        graph.analyze(top_n=-1)
    with pytest.raises(ValueError, match="Unknown caller"):
        CallGraphIndex([], [CallEdge("missing", None, "x", "app.py", 1, 0.0, "unresolved")])


def test_weak_components_ignore_unresolved_calls():
    symbols = [
        Symbol(str(i), f"f{i}", "function", "python", "app.py", 1, 1, None, "public")
        for i in range(6)
    ]
    edges = [
        CallEdge("0", "1", "f1", "app.py", 1, 1.0, "direct"),
        CallEdge("2", "1", "f1", "app.py", 2, 1.0, "direct"),
        CallEdge("3", "3", "f3", "app.py", 3, 1.0, "direct"),
        CallEdge("4", None, "external", "app.py", 4, 0.0, "unresolved"),
    ]
    analysis = CallGraphIndex(symbols, edges).analyze()
    assert analysis["largest_connected_components"] == [3, 1]
    assert analysis["resolved_dependency_symbol_count"] == 4
    assert analysis["resolved_dependency_coverage"] == 4 / 6
    assert analysis["reachable_symbol_count"] == 2
    assert analysis["reachable_symbol_coverage"] == 2 / 6
    assert analysis["largest_component_coverage"] == 3 / 6


def test_large_graph_traversal_performance():
    # 24,000 nodes and 216,000 edges, including cycles.
    size = 24_000
    symbols = [
        Symbol(str(i), f"module.f{i}", "function", "python", "module.py", 1, 1, None, "public")
        for i in range(size)
    ]
    edges = [
        CallEdge(str(i), str((i + offset) % size), "call", "module.py", 1, 1.0, "direct")
        for i in range(size) for offset in range(1, 10)
    ]
    start = perf_counter()
    graph = CallGraphIndex(symbols, edges)
    assert len(graph.downstream_dependencies("0")) == size - 1
    assert len(graph.upstream_dependencies("0")) == size - 1
    path = graph.find_path("0", str(size // 2))
    assert path is not None and len(path) == (size // 2 + 8) // 9 + 1
    analysis = graph.analyze()
    assert (analysis["total_nodes"], analysis["total_edges"]) == (size, size * 9)
    assert analysis["top_fan_in"][0]["count"] == analysis["top_fan_out"][0]["count"] == 9
    assert perf_counter() - start < 15
