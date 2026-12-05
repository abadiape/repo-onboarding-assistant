"""Compress resolved static call paths into deterministic architectural families."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Sequence

from models.architectural_flow import ArchitecturalFlow, FlowFamily

DEFAULT_UTILITY_SYMBOLS = frozenset({
    "add", "append", "extend", "update", "remove", "pop", "insert",
    "keys", "values", "items",
})
_WRAPPERS = frozenset({"main", "run", "start", "execute", "cli", "app"})
_ACTIONS = {
    "scan": "Scanning", "discover": "Discovery", "resolve": "Resolution",
    "build": "Construction", "generate": "Generation", "detect": "Detection",
    "analyze": "Analysis", "analyse": "Analysis", "classify": "Classification",
    "validate": "Validation", "persist": "Persistence", "load": "Loading",
    "parse": "Parsing", "render": "Rendering", "write": "Writing",
    "create": "Creation", "process": "Processing", "collect": "Collection",
    "extract": "Extraction", "index": "Indexing", "export": "Export",
}
_SINGULAR = {
    "symbols": "symbol", "relationships": "relationship", "frameworks": "framework",
    "dependencies": "dependency", "files": "file", "modules": "module",
}


class CommonPrefix:
    """Find the longest prefix shared by all supplied paths."""

    @staticmethod
    def find(paths: Sequence[Sequence[str]]) -> list[str]:
        if not paths:
            return []
        prefix = []
        for values in zip(*paths):
            if any(value != values[0] for value in values[1:]):
                break
            prefix.append(values[0])
        return prefix


def _words(symbol: str) -> list[str]:
    name = symbol.rsplit(".", 1)[-1].strip("_")
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return [word.lower() for word in re.split(r"[^a-zA-Z0-9]+", name) if word]


def _is_wrapper(symbol: str) -> bool:
    words = _words(symbol)
    return bool(words) and words[0] in _WRAPPERS


def activity_label(symbol: str) -> str | None:
    words = _words(symbol)
    if len(words) < 2 or words[0] not in _ACTIONS:
        return None
    subject = words[1:]
    subject[-1] = _SINGULAR.get(subject[-1], subject[-1])
    return " ".join(word.capitalize() for word in subject) + " " + _ACTIONS[words[0]]


def extract_activities(path: Sequence[str]) -> list[str]:
    activities: list[str] = []
    for symbol in path:
        label = activity_label(symbol)
        if label and label not in activities:
            activities.append(label)
    return activities


@dataclass(frozen=True)
class _Path:
    keys: tuple[str, ...]
    symbols: tuple[str, ...]
    original: dict[str, Any]
    utility_count: int


class FlowSynthesizer:
    """Synthesize families from the ``flows`` in execution_flows.json.

    Utility names match exact final symbol names; the entry point is retained.
    Pass an explicit set to replace the defaults, including an empty set to
    disable filtering.
    """

    def __init__(self, utility_symbols: set[str] | frozenset[str] | None = None):
        self.utility_symbols = frozenset(
            DEFAULT_UTILITY_SYMBOLS if utility_symbols is None else utility_symbols
        )

    def _normalize(self, flow: dict[str, Any]) -> _Path:
        keys: list[str] = []
        symbols: list[str] = []
        utility_count = 0
        for step in flow["steps"]:
            symbol = step["symbol"].strip()
            key = step.get("symbol_id") or symbol
            if symbols and symbol.rsplit(".", 1)[-1] in self.utility_symbols:
                utility_count += 1
                continue
            if keys and keys[-1] == key:
                continue
            keys.append(key)
            symbols.append(symbol)
        return _Path(tuple(keys), tuple(symbols), flow, utility_count)

    def build_families(self, flows: Sequence[dict[str, Any]]) -> list[FlowFamily]:
        groups: dict[tuple[str, ...], list[_Path]] = {}
        for flow in flows:
            path = self._normalize(flow)
            if not path.keys:
                raise ValueError("Execution flow must contain at least one step")
            anchor_index = next(
                (index for index, symbol in enumerate(path.symbols) if not _is_wrapper(symbol)),
                len(path.keys) - 1,
            )
            groups.setdefault(path.keys[:anchor_index + 1], []).append(path)

        families: list[FlowFamily] = []
        for anchor_path, members in sorted(groups.items()):
            members.sort(key=lambda path: (
                path.keys, path.symbols, path.utility_count,
                json.dumps(path.original, sort_keys=True, ensure_ascii=False),
            ))
            prefix_keys = CommonPrefix.find([path.keys for path in members])
            prefix = list(members[0].symbols[:len(prefix_keys)])
            representative = min(members, key=lambda path: (
                -len(extract_activities(path.symbols)),
                -sum(not _is_wrapper(symbol) for symbol in path.symbols),
                path.utility_count,
                path.keys,
                path.symbols,
            ))
            label = activity_label(prefix[-1]) or " ".join(
                word.capitalize() for word in _words(prefix[-1])
            ) or "Execution"
            suffixes = sorted({path.symbols[len(prefix_keys):] for path in members})
            digest = hashlib.sha256("\0".join(anchor_path).encode("utf-8")).hexdigest()[:16]
            families.append(FlowFamily(
                id=f"flow-{digest}",
                name=f"{label} Flow",
                common_prefix=prefix,
                representative_path=list(representative.symbols),
                member_paths=[path.original for path in members],
                unique_suffixes=[list(suffix) for suffix in suffixes],
                path_count=len(members),
                confidence=round(len(prefix_keys) / max(len(path.keys) for path in members), 3),
            ))
        return families

    def generate_flows(self, families: Sequence[FlowFamily]) -> list[ArchitecturalFlow]:
        return [
            ArchitecturalFlow(
                title=family.name,
                purpose=f"Summarizes static call paths sharing {family.common_prefix[-1]}.",
                representative_path=family.representative_path,
                activities=extract_activities(family.representative_path),
                evidence_paths=family.member_paths,
                flow_family_id=family.id,
                family_size=family.path_count,
                common_prefix=family.common_prefix,
                unique_suffixes=family.unique_suffixes,
                confidence=family.confidence,
            )
            for family in families
        ]
