"""Collect and relate existing evidence without inventing new conclusions."""
from __future__ import annotations

from dataclasses import asdict
import re
from typing import Any

from models.architectural_capability import ArchitecturalCapability
from models.architectural_finding import (
    ArchitecturalFinding, EvidenceLink, EvidenceSource, ReasoningChain, ReasoningStep,
)
from models.architecture_model import ArchitectureModel
from models.domain_workflow import DomainWorkflow
from models.models import RepositoryModel
from models.repository_archetype import ArchetypeResult


WEIGHTS = {
    "module": 0.12, "symbol": 0.12, "artifact": 0.12,
    "capability": 0.14, "workflow": 0.14, "flow": 0.12,
    "hotspot": 0.08, "entry_point": 0.08, "archetype": 0.08,
}


def normalize_concept(name: str) -> str:
    """Normalize names for discovery, without merging distinct source identities."""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"\.(py|json|md|html|mmd)$", "", name, flags=re.IGNORECASE)
    name = name.rsplit(".", 1)[-1]
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    words = re.findall(r"[a-z0-9]+", name.casefold())
    aliases = {"scanner": "scan", "scanning": "scan", "analysis": "analyze"}
    return " ".join(sorted(
        aliases.get(word, word) for word in words
        if word not in {"the", "a", "flow", "workflow", "capability", "pipeline"}
    ))


def collect_evidence(
    model: RepositoryModel,
    architecture: ArchitectureModel,
    capabilities: list[ArchitecturalCapability],
    workflows: list[DomainWorkflow],
    flows: list[dict[str, Any]],
    archetype: ArchetypeResult | None = None,
    artifact_names: list[str] | None = None,
    entry_points: list[dict[str, Any]] | None = None,
    hotspots: list[dict[str, Any]] | None = None,
    dependency_overview: dict[str, Any] | None = None,
    execution_flows: list[dict[str, Any]] | None = None,
) -> list[EvidenceSource]:
    """Build a stable inventory of observed and synthesized source identities."""
    records: dict[tuple[str, str], EvidenceSource] = {}

    def add(kind: str, name: str, confidence: float, origin: str) -> None:
        name = name.strip()
        if not name:
            return
        confidence = round(max(0.0, min(1.0, confidence)), 3)
        key = (kind, name)
        previous = records.get(key)
        if previous:
            previous.confidence = max(previous.confidence, confidence)
            previous.contribution = round(WEIGHTS[kind] * previous.confidence, 3)
            previous.origins = sorted(set(previous.origins + [origin]))
        else:
            records[key] = EvidenceSource(
                kind, name, round(WEIGHTS[kind] * confidence, 3),
                confidence, normalize_concept(name), [origin],
            )

    for item in model.files:
        if item.kind == "source":
            add("module", item.path, 0.72, "repository files")
    for path in model.directories:
        add("module", path, 0.72, "directory structure")
    for component in architecture.components:
        add("module", component.name, 0.72, "architecture components")
        for path in component.locations:
            add("module", path, 0.72, "architecture components")
    for symbol in model.symbols:
        add("symbol", symbol.qualified_name, 0.78, f"{symbol.path}:{symbol.start_line}")
    for dependency in model.dependencies:
        if dependency.source:
            add("artifact", dependency.source, 0.8, f"dependency: {dependency.name}")
    for name in artifact_names or []:
        if name not in {"architectural_findings.json", "manifest.json"}:
            add("artifact", name, 0.86, "generated artifact")
    for capability in capabilities:
        add("capability", capability.name, capability.confidence, capability.id)
    for workflow in workflows:
        add("workflow", workflow.name, workflow.confidence, workflow.id)
    for flow in flows:
        title = str(flow.get("title", ""))
        add("flow", title, float(flow.get("confidence", 0.75)), str(flow.get("flow_family_id", "architectural flow")))
        for symbol in flow.get("representative_path", []):
            add("symbol", str(symbol), 0.75, f"representative path: {title}")
    for flow in execution_flows or []:
        add("flow", str(flow.get("name", "")), 0.75, "resolved execution flow")
        for step in flow.get("steps", []):
            if isinstance(step, dict):
                add("symbol", str(step.get("symbol", "")), 0.75, f"execution flow: {flow.get('name', '')}")
    for path in architecture.entry_points:
        add("entry_point", path, 0.82, "architecture entry points")
        add("module", path, 0.82, "architecture entry points")
    for entry_point in entry_points or []:
        name = str(entry_point.get("symbol") or entry_point.get("file") or "")
        add("entry_point", name, 0.82, str(entry_point.get("file") or "entry points"))
        add("module", str(entry_point.get("file") or ""), 0.82, "entry points")
    for hotspot in hotspots or []:
        name = str(hotspot.get("symbol") or hotspot.get("file") or "")
        add("hotspot", name, 0.84, str(hotspot.get("file") or "architectural hotspots"))
        add("module", str(hotspot.get("file") or ""), 0.84, "architectural hotspots")
    if archetype and archetype.archetype.value != "unknown":
        add("archetype", archetype.archetype.value, archetype.confidence, "repository archetype")
    overview_names = set((dependency_overview or {}).get("external_dependencies", []))
    for dependency in model.dependencies:
        if dependency.name in overview_names and dependency.source:
            add("artifact", dependency.source, 0.8, "dependency overview")
    return [records[key] for key in sorted(records)]


def _reference(item: EvidenceSource) -> dict[str, str]:
    return {"type": item.type, "name": item.name}


def _source_key(kind: str, source: str, *, capability: bool = False) -> tuple[str, str]:
    if kind == "flow_family" or (capability and kind == "workflow"):
        kind = "flow"
    if kind == "flow":
        source = source.split(" ::", 1)[0]
    return kind, source


def capability_reasoning_chains(
    inventory: list[EvidenceSource],
    capabilities: list[ArchitecturalCapability],
) -> dict[str, ReasoningChain]:
    """Expose the evidence already used to infer each capability."""
    available = {(item.type, item.name): item for item in inventory}
    chains = {}
    for capability in capabilities:
        target = ("capability", capability.name)
        if target not in available:
            continue
        keys = {
            _source_key(item.type, item.source, capability=True)
            for item in capability.evidence
        }
        sources = [available[key] for key in sorted(keys) if key in available]
        refs = [_reference(item) for item in sources]
        chains[capability.name] = ReasoningChain(
            target=capability.name,
            supporting_evidence=refs,
            reasoning_steps=[
                ReasoningStep("collect_linked_evidence", refs),
                ReasoningStep("identify_capability", [_reference(available[target])]),
            ],
            confidence=capability.confidence,
        )
    return chains


def generate_findings(
    inventory: list[EvidenceSource],
    capabilities: list[ArchitecturalCapability],
    workflows: list[DomainWorkflow],
) -> list[ArchitecturalFinding]:
    """Explain workflows using their explicit links and their capabilities' evidence."""
    available = {(item.type, item.name): item for item in inventory}
    capabilities_by_name = {item.name: item for item in capabilities}
    findings = []
    seen_workflows: dict[str, DomainWorkflow] = {}
    for workflow in sorted(workflows, key=lambda item: (item.id, item.name)):
        if workflow.id in seen_workflows:
            if seen_workflows[workflow.id] != workflow:
                raise ValueError(f"Conflicting workflows share ID: {workflow.id}")
            continue
        seen_workflows[workflow.id] = workflow
        workflow_key = ("workflow", workflow.name)
        if workflow_key not in available:
            continue
        names = sorted(
            name for name in set(workflow.capabilities) & capabilities_by_name.keys()
            if ("capability", name) in available
        )
        keys = {workflow_key}
        keys.update(("capability", name) for name in names)
        links: set[tuple[tuple[str, str], tuple[str, str], str]] = set()
        for name in names:
            links.add((("capability", name), workflow_key, "contributes_to"))
        for workflow_evidence in workflow.evidence:
            source_key = _source_key(workflow_evidence.type, workflow_evidence.source)
            keys.add(source_key)
            if source_key != workflow_key:
                links.add((source_key, workflow_key, "supports"))
        for name in names:
            for capability_evidence in capabilities_by_name[name].evidence:
                source_key = _source_key(
                    capability_evidence.type, capability_evidence.source, capability=True
                )
                keys.add(source_key)
                links.add((source_key, ("capability", name), "supports"))
        linked_keys = {key for key in keys if key in available and key[0] in {"module", "symbol"}}
        for source in inventory:
            if source.type not in {"entry_point", "hotspot"}:
                continue
            for linked_key in sorted(linked_keys):
                if linked_key[1] == source.name or linked_key[1] in source.origins:
                    source_key = (source.type, source.name)
                    keys.add(source_key)
                    links.add((source_key, linked_key, "same_source_as"))
        sources = [available[key] for key in sorted(keys) if key in available]
        direct = [item for item in sources if item.type not in {"capability", "workflow"}]
        if not names or len({
            item.type for item in direct
            if item.type in {"module", "symbol", "artifact", "flow", "archetype"}
        }) < 2:
            continue
        strongest = {
            kind: max(item.contribution for item in sources if item.type == kind)
            for kind in {item.type for item in sources}
        }
        score = round(sum(strongest.values()), 3)
        confidence = round(score, 3)
        refs = [_reference(item) for item in sources]
        steps = [
            ReasoningStep("collect_linked_evidence", [_reference(item) for item in direct]),
            ReasoningStep("identify_capabilities", [
                _reference(item) for item in sources if item.type == "capability"
            ]),
            ReasoningStep("identify_workflow", [
                _reference(item) for item in sources if item.type == "workflow"
            ]),
            ReasoningStep("sum_strongest_contribution_per_type", [
                _reference(next(
                    item for item in sources
                    if item.type == kind and item.contribution == strongest[kind]
                ))
                for kind in sorted(strongest)
            ]),
        ]
        title = workflow.name
        findings.append(ArchitecturalFinding(
            id=f"finding-{workflow.id.removeprefix('workflow-')}",
            title=title,
            description=workflow.description,
            confidence=confidence,
            evidence_score=score,
            evidence_sources=sources,
            related_capabilities=names,
            related_workflows=[workflow.name],
            related_flows=sorted(item.name for item in sources if item.type == "flow"),
            reasoning_chain=ReasoningChain(title, refs, steps, confidence),
            evidence_links=[
                EvidenceLink(_reference(available[source]), _reference(available[target]), relation)
                for source, target, relation in sorted(links)
                if source in available and target in available
            ],
        ))
    return findings


def findings_to_dict(findings: list[ArchitecturalFinding]) -> list[dict[str, Any]]:
    return [asdict(item) for item in findings]
