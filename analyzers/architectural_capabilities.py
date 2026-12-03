"""Deterministic architectural capability evidence collection and synthesis."""
from __future__ import annotations

from dataclasses import asdict
import re
from typing import Iterable

from analyzers.capability_catalog import (
    CAPABILITY_CATALOG,
    CapabilityDefinition,
    normalize_capability_name,
)
from models.architectural_capability import ArchitecturalCapability, CapabilityEvidence
from models.architecture_model import ArchitectureModel
from models.models import RepositoryModel
from models.repository_archetype import ArchetypeResult

_TYPE_WEIGHTS = {
    "module": 0.12,
    "symbol": 0.16,
    "artifact": 0.20,
    "workflow": 0.18,
    "flow_family": 0.18,
    "archetype": 0.10,
}


def _unique(values: Iterable[str]) -> list[str]:
    return sorted({value.strip() for value in values if value and value.strip()})


def collect_capability_evidence(
    model: RepositoryModel,
    architecture: ArchitectureModel,
    archetype: ArchetypeResult | None = None,
    architectural_flows: list[dict] | None = None,
    artifact_names: list[str] | None = None,
    entry_points: list[dict] | None = None,
    hotspots: list[dict] | None = None,
    execution_flows: list[dict] | None = None,
) -> list[CapabilityEvidence]:
    """Normalize repository structures into stable module/symbol/artifact/flow signals."""
    inventory: list[tuple[str, str, str, float]] = []
    module_paths = _unique(
        [item.path for item in model.files if item.kind == "source"]
        + model.directories
        + [item.name for item in architecture.components]
    )
    inventory.extend(("module", source, source, 0.72) for source in module_paths)
    inventory.extend(
        ("symbol", symbol.qualified_name, symbol.qualified_name, 0.78)
        for symbol in model.symbols
    )
    inventory.extend(
        ("symbol", name, name, 0.78)
        for name in architecture.entry_points
    )
    inventory.extend(
        ("symbol", item["symbol"], item.get("reason", item["symbol"]), 0.78)
        for item in (entry_points or [])
        if isinstance(item, dict) and item.get("symbol")
    )
    inventory.extend(
        ("symbol", item["symbol"], item.get("reason", item["symbol"]), 0.78)
        for item in (hotspots or [])
        if item.get("symbol")
    )
    inventory.extend(
        ("artifact", name, name, 0.86)
        for name in _unique(artifact_names or [])
    )
    flow_items = architectural_flows or []
    for flow in flow_items:
        title = str(flow.get("title", "")).strip()
        if not title:
            continue
        inventory.append(("flow_family", title, title, 0.84))
        for activity in _unique(flow.get("activities", [])):
            inventory.append(("flow_family", title, activity, 0.84))
        for symbol in _unique(flow.get("representative_path", [])):
            inventory.append(("flow_family", title, symbol, 0.84))
    for flow in execution_flows or []:
        title = str(flow.get("name", "")).strip()
        if title:
            inventory.append(("workflow", title, title, 0.82))
            for step in flow.get("steps", []):
                symbol = step.get("symbol", "") if isinstance(step, dict) else ""
                if symbol:
                    inventory.append(("workflow", title, symbol, 0.82))
    if archetype and archetype.archetype.value != "unknown":
        inventory.append((
            "archetype", archetype.archetype.value, archetype.archetype.value,
            max(0.55, min(archetype.confidence, 0.9)),
        ))

    evidence = {
        (kind, source, reason): CapabilityEvidence(
            type=kind,
            source=source,
            contribution=round(_TYPE_WEIGHTS[kind] * confidence, 3),
            confidence=round(confidence, 3),
            reason=reason,
        )
        for kind, source, reason, confidence in inventory
        if kind in _TYPE_WEIGHTS
    }
    return [evidence[key] for key in sorted(evidence)]


def _matching_reason(definition: CapabilityDefinition, evidence: CapabilityEvidence) -> str | None:
    for pattern in definition.patterns.get(evidence.type, ()):
        if re.search(pattern, f"{evidence.source} {evidence.reason}", re.IGNORECASE):
            return f"Matched {evidence.type} signal: {evidence.reason}"
    return None


def _score(evidence: list[CapabilityEvidence]) -> tuple[float, float]:
    strongest_by_type = {
        kind: max(item.contribution for item in evidence if item.type == kind)
        for kind in {item.type for item in evidence}
    }
    score = sum(strongest_by_type.values())
    independent_sources = len({(item.type, item.source) for item in evidence})
    confidence = (
        0.35
        + 0.13 * len(strongest_by_type)
        + min(0.08, 0.01 * max(0, independent_sources - len(strongest_by_type)))
    )
    return round(score, 3), round(min(0.98, confidence), 2)


def _capability_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")
    return f"capability-{slug}"


def extract_architectural_capabilities(
    evidence_inventory: list[CapabilityEvidence],
    catalog: tuple[CapabilityDefinition, ...] = CAPABILITY_CATALOG,
) -> list[ArchitecturalCapability]:
    """Match and consolidate evidence; require independent evidence types per capability."""
    capabilities = []
    groups: dict[str, list[CapabilityDefinition]] = {}
    for definition in catalog:
        canonical_name = normalize_capability_name(definition.name, catalog)
        groups.setdefault(canonical_name, []).append(definition)
    for canonical_name, definitions in sorted(groups.items()):
        description = next(
            (item.description for item in definitions if item.name == canonical_name),
            definitions[0].description,
        )
        merged_patterns = {
            kind: tuple(dict.fromkeys(
                pattern
                for item in definitions
                for pattern in item.patterns.get(kind, ())
            ))
            for kind in _TYPE_WEIGHTS
        }
        definition = CapabilityDefinition(canonical_name, description, merged_patterns)
        matched: dict[tuple[str, str, str], CapabilityEvidence] = {}
        for item in evidence_inventory:
            reason = _matching_reason(definition, item)
            if reason:
                record = CapabilityEvidence(
                    type=item.type,
                    source=item.source,
                    contribution=item.contribution,
                    confidence=item.confidence,
                    reason=reason,
                )
                matched[(record.type, record.source, record.reason)] = record
        records = sorted(matched.values(), key=lambda item: (item.type, item.source, item.reason))
        kinds = {item.type for item in records}
        if len(kinds) < 2 or not kinds.intersection({"module", "symbol", "workflow", "flow_family"}):
            continue
        score, confidence = _score(records)
        source_by_type = {
            kind: sorted({item.source for item in records if item.type == kind})
            for kind in _TYPE_WEIGHTS
        }
        capabilities.append(ArchitecturalCapability(
            id=_capability_id(definition.name),
            name=definition.name,
            description=definition.description,
            confidence=confidence,
            evidence_score=score,
            source_modules=source_by_type["module"],
            source_symbols=source_by_type["symbol"],
            source_artifacts=source_by_type["artifact"],
            source_flows=sorted(
                set(source_by_type["flow_family"] + source_by_type["workflow"])
            ),
            inferred_from=sorted(kinds),
            evidence=records,
        ))
    return sorted(capabilities, key=lambda item: (-item.confidence, item.name))


def discover_architectural_capabilities(
    model: RepositoryModel,
    architecture: ArchitectureModel,
    archetype: ArchetypeResult | None = None,
    architectural_flows: list[dict] | None = None,
    artifact_names: list[str] | None = None,
    entry_points: list[dict] | None = None,
    hotspots: list[dict] | None = None,
    execution_flows: list[dict] | None = None,
) -> list[ArchitecturalCapability]:
    evidence = collect_capability_evidence(
        model, architecture, archetype, architectural_flows, artifact_names,
        entry_points, hotspots, execution_flows,
    )
    return extract_architectural_capabilities(evidence)


def capabilities_to_dict(capabilities: list[ArchitecturalCapability]) -> list[dict]:
    """Serialize capabilities in a deterministic JSON-ready shape."""
    return [asdict(item) for item in capabilities]
