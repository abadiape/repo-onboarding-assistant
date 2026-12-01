"""Deterministic evidence collection and synthesis for domain workflows."""
from __future__ import annotations

from dataclasses import asdict
import re
from typing import Iterable

from analyzers.workflow_catalog import (
    WORKFLOW_CATALOG,
    WorkflowDefinition,
    WorkflowStageDefinition,
    normalize_workflow_name,
)
from models.architecture_model import ArchitectureModel
from models.architectural_capability import ArchitecturalCapability
from models.domain_workflow import DomainWorkflow, WorkflowEvidence, WorkflowStage
from models.models import RepositoryModel
from models.repository_archetype import ArchetypeResult


_EVIDENCE_WEIGHTS = {
    "capability": 0.20,
    "flow": 0.18,
    "artifact": 0.20,
    "module": 0.12,
    "archetype": 0.10,
}


def _unique(values: Iterable[str]) -> list[str]:
    return sorted({value.strip() for value in values if value and value.strip()})


def _evidence(
    kind: str, source: str, confidence: float,
) -> WorkflowEvidence:
    bounded_confidence = max(0.0, min(1.0, confidence))
    return WorkflowEvidence(
        type=kind,
        source=source,
        contribution=round(_EVIDENCE_WEIGHTS[kind] * bounded_confidence, 3),
        confidence=round(bounded_confidence, 3),
    )


def collect_workflow_evidence(
    model: RepositoryModel,
    architecture: ArchitectureModel,
    capabilities: list[ArchitecturalCapability],
    architectural_flows: list[dict],
    archetype: ArchetypeResult | None = None,
    artifact_names: list[str] | None = None,
    entry_points: list[dict] | None = None,
    hotspots: list[dict] | None = None,
) -> list[WorkflowEvidence]:
    """Normalize workflow-relevant repository signals into stable evidence records."""
    inventory: dict[tuple[str, str], WorkflowEvidence] = {}

    def add(kind: str, source: str, confidence: float) -> None:
        if not source or not source.strip():
            return
        item = _evidence(kind, source.strip(), confidence)
        key = (item.type, item.source)
        previous = inventory.get(key)
        if previous is None or item.confidence > previous.confidence:
            inventory[key] = item

    for capability in capabilities:
        add("capability", capability.name, capability.confidence)

    module_paths = [
        item.path for item in model.files if item.kind == "source"
    ] + model.directories + architecture.entry_points
    module_paths.extend(
        location
        for component in architecture.components
        for location in component.locations
    )
    module_paths.extend(
        item.get("file", "")
        for item in (entry_points or [])
        if isinstance(item, dict)
    )
    module_paths.extend(
        item.get("file", "")
        for item in (hotspots or [])
        if isinstance(item, dict)
    )
    for path in _unique(module_paths):
        confidence = 0.82 if path in architecture.entry_points else 0.72
        add("module", path, confidence)

    for name in _unique(artifact_names or []):
        if name != "architectural_workflows.json":
            add("artifact", name, 0.86)

    for flow in architectural_flows:
        if not isinstance(flow, dict):
            continue
        title = str(flow.get("title", "")).strip()
        if not title:
            continue
        confidence = float(flow.get("confidence", 0.75))
        add("flow", title, confidence)
        for activity in _unique(flow.get("activities", [])):
            add("flow", f"{title} :: activity: {activity}", confidence)
        for path in _unique(flow.get("representative_path", [])):
            add("flow", f"{title} :: representative path: {path}", confidence)

    for item in (entry_points or []):
        if isinstance(item, dict) and item.get("file"):
            add("module", str(item["file"]), 0.82)
    for item in (hotspots or []):
        if isinstance(item, dict) and item.get("file"):
            add("module", str(item["file"]), 0.84)

    if archetype and archetype.archetype.value != "unknown":
        add(
            "archetype",
            archetype.archetype.value,
            max(0.0, min(archetype.confidence, 1.0)),
        )

    return sorted(inventory.values(), key=lambda item: (item.type, item.source))


def _matches(patterns: Iterable[str], value: str) -> bool:
    return any(re.search(pattern, value, re.IGNORECASE) for pattern in patterns)


def _matching_evidence(
    definition: WorkflowDefinition,
    inventory: list[WorkflowEvidence],
) -> tuple[list[WorkflowEvidence], list[str]]:
    capabilities = sorted({
        item.source
        for item in inventory
        if item.type == "capability" and item.source in definition.capabilities
    })
    matched = []
    for item in inventory:
        if item.type == "capability":
            if item.source in definition.capabilities:
                matched.append(item)
            continue
        patterns = definition.evidence_patterns.get(item.type, ())
        if _matches(patterns, item.source):
            matched.append(item)
    return matched, capabilities


def _natural_join(values: list[str]) -> str:
    if len(values) < 2:
        return values[0] if values else "repository analysis"
    if len(values) == 2:
        return f"{values[0]} and {values[1]}"
    return f"{', '.join(values[:-1])}, and {values[-1]}"


def _stage_matches(
    definition: WorkflowStageDefinition,
    evidence: list[WorkflowEvidence],
    capability_names: set[str],
) -> WorkflowStage | None:
    contributing_capabilities = sorted(
        capability_names.intersection(definition.capabilities)
    )
    flow_patterns = definition.evidence_patterns.get("flow", ())
    contributing_flows = sorted({
        item.source.split(" ::", 1)[0]
        for item in evidence
        if item.type == "flow" and _matches(flow_patterns, item.source)
    })
    has_supporting_signal = any(
        item.type != "capability"
        and _matches(definition.evidence_patterns.get(item.type, ()), item.source)
        for item in evidence
    )
    if not contributing_capabilities and not contributing_flows and not has_supporting_signal:
        return None
    return WorkflowStage(
        order=0,
        title=definition.title,
        description=definition.description,
        contributing_capabilities=contributing_capabilities,
        contributing_flows=contributing_flows,
    )


def _workflow_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")
    return f"workflow-{slug}"


def _build_workflow(
    definition: WorkflowDefinition,
    evidence: list[WorkflowEvidence],
    capability_names: list[str],
) -> DomainWorkflow:
    stages = [
        stage
        for stage_definition in definition.stages
        if (stage := _stage_matches(
            stage_definition, evidence, set(capability_names),
        )) is not None
    ]
    for order, stage in enumerate(stages, 1):
        stage.order = order
    types = {item.type for item in evidence}
    independent_sources = len({(item.type, item.source) for item in evidence})
    confidence = min(
        0.98,
        0.40
        + 0.08 * min(4, max(0, len(types) - 1))
        + 0.05 * min(5, max(0, len(capability_names) - 2))
        + 0.01 * min(5, max(0, independent_sources - 3)),
    )
    strongest_by_type = {
        kind: max(item.contribution for item in evidence if item.type == kind)
        for kind in types
    }
    stage_names = [stage.title for stage in stages]
    description = definition.description_template.format(
        stages=_natural_join(stage_names),
    )
    source_flows = _unique(
        item.source.split(" ::", 1)[0]
        for item in evidence
        if item.type == "flow"
    )
    source_modules = _unique(
        item.source for item in evidence if item.type == "module"
    )
    source_artifacts = _unique(
        item.source for item in evidence if item.type == "artifact"
    )
    return DomainWorkflow(
        id=_workflow_id(definition.name),
        name=definition.name,
        description=description,
        confidence=round(confidence, 2),
        stages=stages,
        capabilities=capability_names,
        source_flows=source_flows,
        source_modules=source_modules,
        source_artifacts=source_artifacts,
        evidence_score=round(sum(strongest_by_type.values()), 3),
        evidence=sorted(evidence, key=lambda item: (item.type, item.source)),
    )


def _capability_overlap(left: DomainWorkflow, right: DomainWorkflow) -> float:
    left_capabilities = set(left.capabilities)
    right_capabilities = set(right.capabilities)
    smaller = min(len(left_capabilities), len(right_capabilities))
    if not smaller:
        return 0.0
    return len(left_capabilities.intersection(right_capabilities)) / smaller


def consolidate_workflows(
    workflows: list[DomainWorkflow],
    catalog: tuple[WorkflowDefinition, ...] = WORKFLOW_CATALOG,
) -> list[DomainWorkflow]:
    """Merge highly overlapping workflow candidates into the broader canonical workflow."""
    catalog_order = {item.name: index for index, item in enumerate(catalog)}
    ordered = sorted(
        workflows,
        key=lambda item: (
            -len(item.capabilities),
            -item.evidence_score,
            catalog_order.get(item.name, len(catalog)),
            item.name,
        ),
    )
    consolidated: list[DomainWorkflow] = []
    for candidate in ordered:
        match = next(
            (
                item for item in consolidated
                if len(set(item.capabilities).intersection(candidate.capabilities)) >= 2
                and _capability_overlap(item, candidate) >= 0.75
                and len({
                    (record.type, record.source)
                    for record in item.evidence
                }.intersection({
                    (record.type, record.source)
                    for record in candidate.evidence
                })) >= 2
            ),
            None,
        )
        if match is None:
            consolidated.append(candidate)
            continue
        match.capabilities = _unique([*match.capabilities, *candidate.capabilities])
        evidence = {
            (item.type, item.source): item
            for item in [*match.evidence, *candidate.evidence]
        }
        match.evidence = sorted(evidence.values(), key=lambda item: (item.type, item.source))
        match.source_flows = _unique([*match.source_flows, *candidate.source_flows])
        match.source_modules = _unique([*match.source_modules, *candidate.source_modules])
        match.source_artifacts = _unique([*match.source_artifacts, *candidate.source_artifacts])
        match.evidence_score = round(
            sum(
                max(item.contribution for item in match.evidence if item.type == kind)
                for kind in {item.type for item in match.evidence}
            ),
            3,
        )
        match.confidence = max(match.confidence, candidate.confidence)
    return sorted(
        consolidated,
        key=lambda item: (catalog_order.get(item.name, len(catalog)), item.name),
    )


def synthesize_domain_workflows(
    evidence_inventory: list[WorkflowEvidence],
    catalog: tuple[WorkflowDefinition, ...] = WORKFLOW_CATALOG,
) -> list[DomainWorkflow]:
    """Synthesize and consolidate workflows, requiring multiple capabilities and evidence."""
    workflows = []
    canonical_definitions: dict[str, WorkflowDefinition] = {}
    for definition in catalog:
        canonical_name = normalize_workflow_name(definition.name, catalog)
        canonical_definitions.setdefault(canonical_name, definition)

    for definition in sorted(
        canonical_definitions.values(),
        key=lambda item: next(
            index for index, candidate in enumerate(catalog)
            if candidate.name == item.name
        ),
    ):
        evidence, capability_names = _matching_evidence(definition, evidence_inventory)
        if len(capability_names) < 2 or len({item.type for item in evidence}) < 2 or len(evidence) < 3:
            continue
        workflows.append(_build_workflow(definition, evidence, capability_names))
    return consolidate_workflows(workflows, catalog)


def discover_domain_workflows(
    model: RepositoryModel,
    architecture: ArchitectureModel,
    capabilities: list[ArchitecturalCapability],
    architectural_flows: list[dict],
    archetype: ArchetypeResult | None = None,
    artifact_names: list[str] | None = None,
    entry_points: list[dict] | None = None,
    hotspots: list[dict] | None = None,
    catalog: tuple[WorkflowDefinition, ...] = WORKFLOW_CATALOG,
) -> list[DomainWorkflow]:
    evidence = collect_workflow_evidence(
        model, architecture, capabilities, architectural_flows,
        archetype, artifact_names, entry_points, hotspots,
    )
    return synthesize_domain_workflows(evidence, catalog)


def workflows_to_dict(workflows: list[DomainWorkflow]) -> list[dict]:
    """Serialize workflows as deterministic JSON-ready dictionaries."""
    return [asdict(item) for item in workflows]
