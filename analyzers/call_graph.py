"""Indexed navigation and static analysis of discovered call sites."""
from __future__ import annotations

import json
from collections import Counter, deque
from collections.abc import Iterable
from heapq import nsmallest
from pathlib import Path
from typing import TypedDict

from analyzers.constants import TOP_K_MEDIUM
from models.models import RepositoryModel
from models.symbols import CallEdge, Symbol


class SymbolSummary(TypedDict):
    id: str
    qualified_name: str
    path: str


class RankedSymbol(SymbolSummary):
    count: int


class UnresolvedCallee(TypedDict):
    callee_name: str
    count: int


class CallGraphAnalysis(TypedDict):
    total_nodes: int
    total_edges: int
    resolved_edges: int
    resolution_rate: float
    edges_by_resolution_type: dict[str, int]
    top_unresolved_callees: list[UnresolvedCallee]
    top_fan_in: list[RankedSymbol]
    top_fan_out: list[RankedSymbol]
    isolated_symbols: list[SymbolSummary]
    root_symbols: list[SymbolSummary]
    leaf_symbols: list[SymbolSummary]
    isolated_symbol_count: int
    root_symbol_count: int
    leaf_symbol_count: int
    resolved_dependency_symbol_count: int
    resolved_dependency_coverage: float
    reachable_symbol_count: int
    reachable_symbol_coverage: float
    largest_connected_components: list[int]
    largest_component_coverage: float


class CallGraphIndex:
    """Snapshot indexes over a symbol catalog and its call-site edges.

    Dependency views return unique symbol IDs in discovery order. Call-site
    views retain duplicates and unresolved calls.
    """

    def __init__(self, symbols: Iterable[Symbol], edges: Iterable[CallEdge]) -> None:
        self.symbol_index: dict[str, Symbol] = {}
        self.outgoing_index: dict[str, list[CallEdge]] = {}
        self.incoming_index: dict[str, list[CallEdge]] = {}
        for symbol in symbols:
            if symbol.id in self.symbol_index:
                raise ValueError(f"Duplicate symbol ID: {symbol.id}")
            self.symbol_index[symbol.id] = symbol
        self.edges = list(edges)
        for edge in self.edges:
            if edge.caller_id not in self.symbol_index:
                raise ValueError(f"Unknown caller ID: {edge.caller_id}")
            if edge.callee_id is not None and edge.callee_id not in self.symbol_index:
                raise ValueError(f"Unknown callee ID: {edge.callee_id}")
            self.outgoing_index.setdefault(edge.caller_id, []).append(edge)
            if edge.callee_id is not None:
                self.incoming_index.setdefault(edge.callee_id, []).append(edge)

    @classmethod
    def from_files(cls, symbols_path: str | Path, graph_path: str | Path) -> CallGraphIndex:
        """Load the generated repository symbol catalog and call graph."""
        with Path(symbols_path).open(encoding="utf-8") as file:
            symbols = json.load(file)["symbols"]
        with Path(graph_path).open(encoding="utf-8") as file:
            edges = json.load(file)["edges"]
        model = RepositoryModel.from_dict({
            "repository_name": "", "symbols": symbols, "call_edges": edges,
        })
        return cls(model.symbols, model.call_edges)

    def _require_symbol(self, symbol_id: str) -> None:
        if symbol_id not in self.symbol_index:
            raise KeyError(f"Unknown symbol ID: {symbol_id}")

    @staticmethod
    def _check_depth(max_depth: int | None) -> None:
        if max_depth is not None and (not isinstance(max_depth, int) or isinstance(max_depth, bool) or max_depth < 0):
            raise ValueError("max_depth must be a non-negative integer or None")

    def incoming_call_sites(self, symbol_id: str) -> list[CallEdge]:
        self._require_symbol(symbol_id)
        return list(self.incoming_index.get(symbol_id, ()))

    def outgoing_call_sites(self, symbol_id: str) -> list[CallEdge]:
        self._require_symbol(symbol_id)
        return list(self.outgoing_index.get(symbol_id, ()))

    def incoming_calls(self, symbol_id: str) -> list[str]:
        return list(dict.fromkeys(edge.caller_id for edge in self.incoming_call_sites(symbol_id)))

    def outgoing_calls(self, symbol_id: str) -> list[str]:
        return list(dict.fromkeys(
            edge.callee_id for edge in self.outgoing_call_sites(symbol_id) if edge.callee_id is not None
        ))

    def _reachable(self, symbol_id: str, max_depth: int | None, *, upstream: bool) -> list[str]:
        self._require_symbol(symbol_id)
        self._check_depth(max_depth)
        seen = {symbol_id}
        result: list[str] = []
        queue = deque([(symbol_id, 0)])
        index = self.incoming_index if upstream else self.outgoing_index
        while queue:
            current, depth = queue.popleft()
            if max_depth is not None and depth >= max_depth:
                continue
            for edge in index.get(current, ()):
                neighbor = edge.caller_id if upstream else edge.callee_id
                if neighbor is not None and neighbor not in seen:
                    seen.add(neighbor)
                    result.append(neighbor)
                    queue.append((neighbor, depth + 1))
        return result

    def upstream_dependencies(self, symbol_id: str, max_depth: int | None = None) -> list[str]:
        return self._reachable(symbol_id, max_depth, upstream=True)

    def downstream_dependencies(self, symbol_id: str, max_depth: int | None = None) -> list[str]:
        return self._reachable(symbol_id, max_depth, upstream=False)

    def find_path(
        self, source_symbol: str, target_symbol: str, max_depth: int | None = None,
    ) -> list[str] | None:
        """Return a shortest resolved path, including endpoints, or None."""
        self._require_symbol(source_symbol)
        self._require_symbol(target_symbol)
        self._check_depth(max_depth)
        parents: dict[str, str | None] = {source_symbol: None}
        queue = deque([(source_symbol, 0)])
        while queue:
            current, depth = queue.popleft()
            if current == target_symbol:
                path = []
                path_current: str | None = current
                while path_current is not None:
                    path.append(path_current)
                    path_current = parents[path_current]
                return path[::-1]
            if max_depth is not None and depth >= max_depth:
                continue
            for edge in self.outgoing_index.get(current, ()):
                neighbor = edge.callee_id
                if neighbor is not None and neighbor not in parents:
                    parents[neighbor] = current
                    queue.append((neighbor, depth + 1))
        return None

    def analyze(self, top_n: int = 10) -> CallGraphAnalysis:
        """Summarize call sites and distinct resolved neighbors."""
        if not isinstance(top_n, int) or isinstance(top_n, bool) or top_n < 0:
            raise ValueError("top_n must be a non-negative integer")
        resolution = Counter(edge.resolution_type for edge in self.edges)
        unresolved = Counter(edge.callee_name for edge in self.edges if edge.callee_id is None)
        resolved = sum(edge.callee_id is not None for edge in self.edges)
        fan_in = {
            symbol_id: len({edge.caller_id for edge in edges})
            for symbol_id, edges in self.incoming_index.items()
        }
        fan_out = {
            symbol_id: len({edge.callee_id for edge in edges if edge.callee_id is not None})
            for symbol_id, edges in self.outgoing_index.items()
        }

        def summary(symbol_id: str) -> SymbolSummary:
            symbol = self.symbol_index[symbol_id]
            return {"id": symbol.id, "qualified_name": symbol.qualified_name, "path": symbol.path}

        def ranked(counts: dict[str, int]) -> list[RankedSymbol]:
            return [
                {**summary(symbol_id), "count": count}
                for symbol_id, count in nsmallest(
                    top_n, ((key, value) for key, value in counts.items() if value),
                    key=lambda item: (-item[1], item[0]),
                )
            ]

        roots = [summary(key) for key in sorted(self.symbol_index) if not fan_in.get(key)]
        leaves = [summary(key) for key in sorted(self.symbol_index) if not self.outgoing_index.get(key)]
        isolated = [item for item in leaves if not fan_in.get(item["id"])]
        participating = set(fan_in) | {key for key, count in fan_out.items() if count}
        unseen = set(participating)
        components: list[int] = []
        while unseen:
            start = unseen.pop()
            queue = deque([start])
            size = 0
            while queue:
                current = queue.popleft()
                size += 1
                for edge in self.incoming_index.get(current, ()):
                    if edge.caller_id in unseen:
                        unseen.remove(edge.caller_id)
                        queue.append(edge.caller_id)
                for edge in self.outgoing_index.get(current, ()):
                    if edge.callee_id is not None and edge.callee_id in unseen:
                        unseen.remove(edge.callee_id)
                        queue.append(edge.callee_id)
            components.append(size)
        components.sort(reverse=True)
        node_count = len(self.symbol_index)
        return {
            "total_nodes": node_count,
            "total_edges": len(self.edges),
            "resolved_edges": resolved,
            "resolution_rate": resolved / len(self.edges) if self.edges else 0.0,
            "edges_by_resolution_type": dict(sorted(resolution.items())),
            "top_unresolved_callees": [
                {"callee_name": name, "count": count}
                for name, count in nsmallest(top_n, unresolved.items(), key=lambda item: (-item[1], item[0]))
            ],
            "top_fan_in": ranked(fan_in),
            "top_fan_out": ranked(fan_out),
            "isolated_symbols": isolated,
            "root_symbols": roots,
            "leaf_symbols": leaves,
            "isolated_symbol_count": len(isolated),
            "root_symbol_count": len(roots),
            "leaf_symbol_count": len(leaves),
            "resolved_dependency_symbol_count": len(participating),
            "resolved_dependency_coverage": len(participating) / node_count if node_count else 0.0,
            "reachable_symbol_count": len(fan_in),
            "reachable_symbol_coverage": len(fan_in) / node_count if node_count else 0.0,
            "largest_connected_components": components[:TOP_K_MEDIUM],
            "largest_component_coverage": components[0] / node_count if components and node_count else 0.0,
        }
