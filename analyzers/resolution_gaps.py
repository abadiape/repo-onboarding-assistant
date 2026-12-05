"""Heuristic, evidence-limited classification of unresolved call sites."""
from __future__ import annotations

import ast
import builtins
import sys
from collections import Counter, defaultdict
from functools import lru_cache

from analyzers.constants import TOP_K
from models.models import RepositoryModel

FRAMEWORKS = frozenset({"django", "fastapi", "flask", "pytest", "graphene", "graphql"})


@lru_cache(maxsize=8192)
def _import_bindings(source: str) -> tuple[tuple[str, str], ...] | None:
    try:
        tree = ast.parse(source.strip())
    except SyntaxError:
        return None
    result: list[tuple[str, str]] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            result.extend((item.asname or item.name.split(".")[0], item.name) for item in node.names)
        elif isinstance(node, ast.ImportFrom):
            result.extend(
                (item.asname or item.name, ".".join(filter(None, (node.module, item.name))))
                for item in node.names if item.name != "*"
            )
    return tuple(result)


def resolution_gap_report(model: RepositoryModel, top_n: int = 25) -> dict[str, object]:
    """Classify unresolved calls as hints, not verified runtime ownership."""
    if not isinstance(top_n, int) or isinstance(top_n, bool) or top_n < 0:
        raise ValueError("top_n must be a non-negative integer")
    symbols = {symbol.id: symbol for symbol in model.symbols}
    by_name: dict[str, list[str]] = defaultdict(list)
    for symbol in model.symbols:
        if symbol.kind in {"class", "method", "function"}:
            by_name[symbol.qualified_name.rsplit(".", 1)[-1]].append(symbol.id)
    candidate_ids = {name: tuple(sorted(ids)) for name, ids in by_name.items()}
    imports: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    unparsed = 0
    for relation in model.relationships:
        if relation.relationship_type != "IMPORTS" or not relation.evidence:
            continue
        bindings = _import_bindings(relation.evidence[0].extract)
        if bindings is None:
            unparsed += 1
            continue
        for alias, qualified in bindings:
            imports[relation.source_id][alias].add(qualified)
    dependencies = {
        dependency.name.lower().replace("-", "_").split(".")[0]
        for dependency in (*model.dependencies, *model.locked_dependencies)
    }

    def imported_name(scope: str, root: str) -> str | None:
        current: str | None = scope
        while current:
            candidates = imports.get(current, {}).get(root, set())
            if candidates:
                return next(iter(candidates)) if len(candidates) == 1 else None
            symbol = symbols.get(current)
            current = symbol.parent_symbol_id if symbol else None
        return None

    counts: Counter[str] = Counter()
    names: Counter[str] = Counter()
    candidates: Counter[tuple[str, tuple[str, ...]]] = Counter()
    for edge in model.call_edges:
        if edge.callee_id is not None:
            continue
        name = edge.callee_name
        names[name] += 1
        root = name.split(".", 1)[0]
        imported = imported_name(edge.caller_id, root)
        imported_root = (imported or root).split(".", 1)[0].lower().replace("-", "_")
        tail = name.rsplit(".", 1)[-1]
        matches = candidate_ids.get(tail, ()) if tail.isidentifier() else ()
        if any(char in name for char in "(["):
            category = "dynamic"
        elif imported_root in FRAMEWORKS:
            category = "framework"
        elif imported and imported_root in sys.stdlib_module_names:
            category = "standard-library"
        elif imported and imported_root in dependencies:
            category = "third-party"
        elif name.isidentifier() and hasattr(builtins, name) and not imported:
            category = "builtin"
        elif matches and (not imported or any(
            ("." + imported.rpartition(".")[0] + ".") in ("." + symbols[item].qualified_name + ".")
            for item in matches
        )):
            category = "repository-local"
            candidates[name, matches] += 1
        else:
            category = "unknown"
        counts[category] += 1
    return {
        "classification": "heuristic; repository-local matches are name-based candidates, not resolved targets",
        "unresolved_edges": sum(counts.values()),
        "categories": {key: counts[key] for key in (
            "framework", "third-party", "standard-library", "builtin", "dynamic", "repository-local", "unknown",
        )},
        "unparsed_import_evidence": unparsed,
        "top_unresolved_callees": [
            {"callee_name": name, "count": count}
            for name, count in sorted(names.items(), key=lambda item: (-item[1], item[0]))[:top_n]
        ],
        "top_unresolved_repository_symbols": [
            {"callee_name": name, "count": count, "candidate_count": len(ids), "candidate_ids": list(ids[:TOP_K])}
            for (name, ids), count in sorted(candidates.items(), key=lambda item: (-item[1], item[0]))[:top_n]
        ],
    }
