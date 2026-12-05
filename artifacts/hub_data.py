"""Build structured knowledge-hub data from analysis results."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import PurePosixPath
from typing import Any

from analyzers.constants import TOP_K, TOP_K_LARGE, TOP_K_MEDIUM
from analyzers.architectural_insights import (
    ArchitecturalInsights,
    analyze_architectural_insights,
)
from analyzers.architectural_capabilities import (
    capabilities_to_dict,
    discover_architectural_capabilities,
)
from analyzers.domain_workflows import discover_domain_workflows, workflows_to_dict
from analyzers.evidence_fusion import (
    capability_reasoning_chains, collect_evidence, findings_to_dict, generate_findings,
)
from analyzers.business_insights import first_week_onboarding_plan
from analyzers.flow_synthesis import FlowSynthesizer
from analyzers.onboarding_experience import generate_onboarding_experience
from analyzers.onboarding_prioritization import build_candidate_inventory, generate_onboarding_narrative
from analyzers.readme_features import readme_features
from analyzers.repository_relevance import classify_path
from analyzers.technical_onboarding import repository_purpose, technical_topics
from models.architecture_model import ArchitectureModel
from models.business_insights import BusinessInsights
from models.business_narrative import BusinessNarrative
from models.domain_discovery import DomainDiscovery
from models.models import RepositoryModel
from models.repository_archetype import ArchetypeResult, RepositoryArchetype
from models.symbols import Relationship


_SCOPE_LABELS = {
    "primary_source": "Primary source",
    "test": "Tests",
    "test_fixture": "Test fixtures",
    "example": "Examples",
    "documentation": "Documentation",
    "other": "Other",
}


def _evidence_scope(path: str) -> str:
    """Refine the existing relevance origin into presentation scopes."""
    if not path:
        return "other"
    parts = PurePosixPath(path.replace("\\", "/")).parts
    if not parts or ".." in parts or PurePosixPath(path.replace("\\", "/")).is_absolute():
        return "other"
    parts = tuple(part.lower() for part in parts)
    _, origin = classify_path(path)
    if origin in {"vendor", "generated"}:
        return "other"
    directories, filename = parts[:-1], parts[-1]
    if any(part in {"fixture", "fixtures"} for part in directories):
        return "test_fixture" if any(part in {"test", "tests"} for part in directories) else "other"
    if "docs" in directories:
        return "documentation"
    if any(part in {
        "example", "examples", "sample", "samples", "demo", "demos", "tutorial", "tutorials",
    } for part in directories):
        return "example"
    if (any(part in {"test", "tests"} for part in directories)
            or filename.startswith("test_") or filename.endswith("_test.py")):
        return "test"
    if origin == "application":
        return "primary_source"
    return "other"


evidence_scope = _evidence_scope


def evidence_scope_counts(relationships: list[Relationship]) -> dict[str, int]:
    """Count relationships once per distinct evidence scope; counts may overlap."""
    counts = dict.fromkeys(_SCOPE_LABELS, 0)
    for relationship in relationships:
        scopes = {_evidence_scope(item.path) for item in relationship.evidence} or {"other"}
        for scope in scopes:
            counts[scope] += 1
    return {scope: count for scope, count in counts.items() if count}


def format_evidence_scope(counts: dict[str, int]) -> str:
    """Format nonzero scope counts for the hub and dashboard."""
    parts = [(label, counts.get(scope, 0)) for scope, label in _SCOPE_LABELS.items() if counts.get(scope, 0)]
    if len(parts) == 1:
        return f"{parts[0][0]} only"
    return "Mixed: " + " · ".join(f"{label} {count}" for label, count in parts)


def build_knowledge_hub(
    model: RepositoryModel,
    architecture: ArchitectureModel,
    domains: DomainDiscovery,
    insights: BusinessInsights,
    narrative: BusinessNarrative,
    artifact_names: list[str],
    archetype: ArchetypeResult | None = None,
    architectural_insights: ArchitecturalInsights | None = None,
) -> dict[str, Any]:
    """Aggregate analyzer results without reading generated Markdown."""
    architectural_insights = architectural_insights or analyze_architectural_insights(
        model, architecture, archetype,
    )
    synthesizer = FlowSynthesizer()
    architectural_flows = synthesizer.generate_flows(
        synthesizer.build_families(architectural_insights.execution_flows)
    )
    architectural_capabilities = discover_architectural_capabilities(
        model,
        architecture,
        archetype,
        architectural_flows=[asdict(flow) for flow in architectural_flows],
        entry_points=architectural_insights.entry_points,
        hotspots=architectural_insights.hotspots,
        execution_flows=architectural_insights.execution_flows,
    )
    domain_workflows = discover_domain_workflows(
        model,
        architecture,
        architectural_capabilities,
        architectural_flows=[asdict(flow) for flow in architectural_flows],
        archetype=archetype,
        entry_points=architectural_insights.entry_points,
        hotspots=architectural_insights.hotspots,
    )
    evidence_inventory = collect_evidence(
        model, architecture, architectural_capabilities, domain_workflows,
        [asdict(flow) for flow in architectural_flows], archetype, artifact_names,
        architectural_insights.entry_points, architectural_insights.hotspots,
        architectural_insights.dependency_overview, architectural_insights.execution_flows,
    )
    findings = generate_findings(evidence_inventory, architectural_capabilities, domain_workflows)
    capability_chains = capability_reasoning_chains(evidence_inventory, architectural_capabilities)
    capability_data = capabilities_to_dict(architectural_capabilities)
    for capability in capability_data:
        chain = capability_chains.get(capability["name"])
        if chain is not None:
            capability["reasoning_chain"] = asdict(chain)
    components = {item.id: item.name for item in architecture.components}
    relationships = [
        {"source": components[item.source], "target": components[item.target], "label": item.type,
         **({"evidence": item.evidence} if item.evidence else {})}
        for item in architecture.relationships
        if item.source in components and item.target in components
    ]
    flow_edges = []
    for flow in architecture.execution_flows:
        for path in flow.get("paths", []):
            ids = path["component_ids"]
            evidence = path.get("relationship_evidence", [])
            for index, (source, target, label) in enumerate(zip(ids, ids[1:], path["relationship_types"])):
                if source in components and target in components:
                    flow_edges.append({
                        "source": components[source], "target": components[target],
                        "label": label + (" (optional)" if path.get("kind") == "optional" else ""),
                        **({"evidence": evidence[index]} if index < len(evidence) and evidence[index] else {}),
                    })
    actionable = [
        item for item in insights.domain_impacts
        if item.onboarding_importance in {"Very High", "High"}
    ]
    starting_domains = actionable or [
        item for item in insights.domain_impacts if item.onboarding_importance == "Medium"
    ]
    purpose = narrative.system_purpose
    if archetype is None and not narrative.primary_domains and architecture.description.strip():
        purpose = architecture.description.strip()
    elif archetype and archetype.archetype == RepositoryArchetype.BUSINESS_APPLICATION and not narrative.primary_domains:
        purpose = repository_purpose(model, purpose)
    workflow_data = workflows_to_dict(domain_workflows)
    finding_data = findings_to_dict(findings)
    inventory = build_candidate_inventory(
        finding_data, workflow_data, capability_data,
        [asdict(flow) for flow in architectural_flows],
        architectural_insights.entry_points, architectural_insights.hotspots, artifact_names,
    )
    onboarding_narrative = generate_onboarding_narrative(model.repository_name, purpose, inventory)
    experience = generate_onboarding_experience(
        model, repository_purpose(model, purpose), onboarding_narrative,
        workflow_data, capability_data, finding_data,
        architectural_insights=architectural_insights, business_insights=insights,
    )
    workflow_edges = [
        {"source": workflow.name, "target": domain, "label": "associated with"}
        for workflow in narrative.workflows for domain in workflow.domains
    ]
    technical = archetype is not None and archetype.archetype != RepositoryArchetype.BUSINESS_APPLICATION
    topics = technical_topics(model, archetype.archetype) if technical and archetype else []
    observations = []
    for domain in domains.domains:
        paths = [module.path for module in domains.custom_modules if module.name in domain.modules]
        if paths:
            observations.append(f"{domain.name}: matched module paths include {', '.join(paths[:3])}.")
        if len(observations) == 5:
            break
    if architecture.entry_points:
        observations.append("Potential entry points: " + ", ".join(architecture.entry_points[:3]) + ".")
    if architecture.external_dependencies or architecture.data_stores:
        observations.append(
            "Detected external technology signals: "
            + ", ".join((architecture.external_dependencies + architecture.data_stores)[:6])
            + ". Confirm runtime configuration."
        )
    if architecture.optional_integrations:
        observations.append(
            "Optional integrations (not proof of activation or deployment): "
            + "; ".join(architecture.optional_integrations) + "."
        )
    if architecture.relationships and not architecture.execution_flows:
        observations.append(
            "The available relationships do not establish an execution sequence; "
            "inspect their evidence in the visualizations."
        )
    symbols = {symbol.id: symbol for symbol in model.symbols}
    framework_relationships: dict[str, Any] = {
        "detected_frameworks": model.framework_resolution.get("detected_frameworks", []),
        "detected_conventions": model.framework_resolution.get("detected_conventions", []),
        "frameworks": {},
    }
    for framework, summary in model.framework_resolution.get("frameworks", {}).items():
        matches = sorted(
            (
                item for item in model.relationships
                if item.framework_metadata.get("framework") == framework
            ),
            key=lambda item: (
                0 if (
                    item.source_id.startswith("unresolved:")
                    or item.target_id.startswith("unresolved:")
                    or item.framework_metadata.get("resolution_status") in {"unresolved", "ambiguous"}
                    or item.framework_metadata.get("receiver_resolution_status") == "ambiguous"
                ) else 1,
                item.relationship_type, item.source_id, item.target_id,
                item.evidence[0].path if item.evidence else "",
                item.evidence[0].line if item.evidence else 0,
            ),
        )
        framework_relationships["frameworks"][framework] = {
            **summary,
            "scope_counts": evidence_scope_counts(matches),
            "items": [
                {
                    **asdict(item),
                    "source_name": symbols[item.source_id].qualified_name if item.source_id in symbols else item.source_id,
                    "target_name": symbols[item.target_id].qualified_name if item.target_id in symbols else item.target_id,
                }
                for item in matches
            ],
        }
    symbol_relationships = {}
    for key, kind in (
        ("imports", "IMPORTS"), ("exports", "EXPORTS"), ("inheritance", "INHERITS"), ("implementations", "IMPLEMENTS"),
        ("decorators", "DECORATES"), ("registrations", "REGISTERS"), ("tests", "TESTS"),
    ):
        matches = [item for item in model.relationships if item.relationship_type == kind]
        symbol_relationships[key] = {
            "count": len(matches),
            "items": [
                {
                    **asdict(item),
                    "source_name": symbols[item.source_id].qualified_name if item.source_id in symbols else item.source_id,
                    "target_name": symbols[item.target_id].qualified_name if item.target_id in symbols else item.target_id,
                }
                for item in matches
            ],
        }
    return {
        "schema_version": 1,
        "onboarding_narrative": asdict(onboarding_narrative),
        "onboarding_experience": asdict(experience),
        **({"repository_archetype": archetype.to_dict()} if archetype else {}),
        "technical_topics": [asdict(item) for item in topics],
        "readme_features": readme_features(model),
        "api_inventory": model.api_inventory,
        "symbol_relationships": symbol_relationships,
        "framework_relationships": framework_relationships,
        "overview": {
            "repository_name": model.repository_name,
            "purpose": purpose,
            "business_focus": [item.name for item in actionable[:TOP_K]],
            "starting_areas": [item.name for item in starting_domains[:4]],
            "defer": domains.deferred_areas,
            "defer_guidance": (
                "Defer framework internals and vendor or generated code initially, where present; "
                "revisit them when a task requires it."
            ),
        },
        "business_domains": [asdict(item) for item in insights.domain_impacts],
        "critical_modules": [asdict(item) for item in insights.ranked_modules[:TOP_K_MEDIUM]],
        "architecture": {
            "description": architecture.description,
            "system_type": architecture.system_type,
            "frameworks": architecture.frameworks,
            "languages": model.languages,
            "layers": [asdict(item) for item in architecture.layers],
            "components": [asdict(item) for item in architecture.components],
            "execution_flows": architecture.execution_flows,
            "entry_points": architectural_insights.entry_points,
            "critical_components": [
                item for item in architectural_insights.hotspots
                if item["kind"] == "architectural_component"
            ],
            "architectural_hotspots": architectural_insights.hotspots,
            "resolved_execution_flows": architectural_insights.execution_flows,
            "architectural_flows": [asdict(flow) for flow in architectural_flows],
            "architectural_capabilities": capability_data,
            "domain_workflows": workflow_data,
            "evidence_inventory": [asdict(item) for item in evidence_inventory],
            "architectural_findings": finding_data,
            "dependency_overview": architectural_insights.dependency_overview,
            "suggested_learning_path": architectural_insights.learning_path,
            "observations": observations,
            "observation_entry_points": architecture.entry_points[:3],
            "optional_integrations": architecture.optional_integrations,
        },
        "learning_path": first_week_onboarding_plan(insights),
        "workflows": [asdict(item) for item in narrative.workflows],
        "visualizations": [
            {"title": "Architecture relationships", "edges": relationships[:TOP_K_LARGE],
             "omitted": max(0, len(relationships) - 20)},
            {"title": "Conceptual execution flow", "edges": flow_edges, "omitted": 0},
            {"title": "Workflow associations", "edges": workflow_edges[:TOP_K_LARGE],
             "omitted": max(0, len(workflow_edges) - 20)},
        ],
        "artifacts": artifact_names,
    }
