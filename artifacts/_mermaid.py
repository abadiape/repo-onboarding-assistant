"""Shared internal helpers for Mermaid diagram rendering."""
from __future__ import annotations

from analyzers.constants import DIAGRAM_MAX_GROUPS
from models.architecture_model import ArchitectureModel, ArchitectureRelationship

def _mermaid_text(text: str) -> str:
    return text.replace(";", "#59;").replace('"', "#quot;").replace("\n", " ").replace("|", "#124;")

def _diagram_relationships(
    relationships: list[ArchitectureRelationship],
) -> list[ArchitectureRelationship]:
    priority = {
        "executes": 10,
        "produces": 10,
        "contains": 10,
        "tracks": 10,
        "handles": 9,
        "returns": 9,
        "delegates to": 9,
        "dispatches to": 9,
        "routes to": 9,
        "invokes": 9,
        "registers with": 8,
        "registers": 8,
        "makes available": 8,
        "uses": 7,
        "imports": 6,
        "re-exports": 6,
        "constructs": 5,
        "depends on": 4,
        "extends": 4,
        "implements": 4,
        "references": 3,
    }
    primary: dict[tuple[str, str], ArchitectureRelationship] = {}
    for relation in relationships:
        key = (relation.source, relation.target)
        current = primary.get(key)
        relation_rank = (relation.confidence, priority.get(relation.type, 0))
        current_rank = (
            current.confidence,
            priority.get(current.type, 0),
        ) if current else (-1, -1.0)
        if relation_rank > current_rank:
            primary[key] = relation
    return sorted(primary.values(), key=lambda item: (item.source, item.target))

def _needs_aggregation(model: ArchitectureModel) -> bool:
    return bool(model.repository_relevance.areas) or len(model.components) + len(model.subsystems) + 1 > 15

def _label(value: str) -> str:
    """Escape text for use inside a quoted Mermaid label."""
    return (
        str(value)
        .replace("&", "#amp;")
        .replace('"', "#quot;")
        .replace("|", "#124;")
        .replace("<", "#lt;")
        .replace(">", "#gt;")
        .replace("\r", " ")
        .replace("\n", " ")
    )

def _path_parts(path: str) -> list[str]:
    return [part for part in path.split("/") if part and part != "."]

def _cap_diagram_groups(groups: list[tuple[str, list[str]]]) -> list[tuple[str, list[str]]]:
    omitted_groups = max(0, len(groups) - 13)
    if omitted_groups:
        return groups[:DIAGRAM_MAX_GROUPS] + [(f"Other groups ({omitted_groups})", [])]
    return groups


def _cap_diagram_nodes(
    candidates: list[tuple[int, str]], available: int
) -> tuple[list[tuple[int, str]], int]:
    shown = candidates[:available] if len(candidates) <= available else candidates[:max(0, available - 1)]
    return shown, len(candidates) - len(shown)

