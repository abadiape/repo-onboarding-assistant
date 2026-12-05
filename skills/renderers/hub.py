"""Build structured repository and Knowledge Hub artifacts."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from analyzers.resolution_gaps import resolution_gap_report
from analyzers.onboarding_experience import render_repository_overview
from artifacts.hub_data import build_knowledge_hub
from models.models import RepositoryModel
from skills.renderers.types import Analysis, ArtifactPayload


def _artifact_names(module_graph: str | None) -> list[str]:
    diagram_names = ["system_overview.mmd", "execution_flow.mmd", "subsystem_map.mmd"]
    if module_graph is not None:
        diagram_names.append("module_graph.mmd")
    return [
        "summary.md", "learning_path.md", "repository_map.json", "repository_knowledge.json", "repository_symbols.json",
        "call_graph.json", "call_graph_analysis.json", "resolution_gap_report.json", "model_relationships.json",
        "architecture_summary.md", "architecture_map.json", "business_domains.md",
        "entry_points.json", "architectural_hotspots.json", "execution_flows.json", "architectural_flows.json",
        "architectural_capabilities.json", "architectural_workflows.json", "architectural_findings.json",
        "onboarding_narrative.json", "onboarding_experience.json", "repository_overview.md",
        "repository_overview.json", "recommended_files.json", "ignore_for_now.json",
        "call_flow_report.md",
        "business_capabilities.md", "onboarding_priorities.md", "domain_map.json",
        "executive_summary.md", "critical_modules.md", "first_week_onboarding.md",
        "business_insights.md", "business_story.md", "critical_workflows.md",
        "first_week_story.md", "repository_story.md", "business_risk_story.md",
        "first_day_briefing.md", *diagram_names, "dashboard.html", "knowledge_hub.json",
        "manifest.json",
    ]


def _knowledge_payload(
    serialized: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    relationships = serialized["relationships"]
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    framework_by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    framework_relationships: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    partial: list[dict[str, Any]] = []
    for item in relationships:
        by_type[item["relationship_type"]].append(item)
        metadata = item["framework_metadata"]
        if not metadata.get("framework"):
            continue
        framework_relationships.append(item)
        framework_by_type[item["relationship_type"]].append(item)
        status = metadata.get("resolution_status")
        if (
            item["source_id"].startswith("unresolved:")
            or item["target_id"].startswith("unresolved:")
            or status in {"unresolved", "ambiguous"}
            or metadata.get("receiver_resolution_status") == "ambiguous"
        ):
            unresolved.append(item)
        if status == "partial":
            partial.append(item)
    payload = {
        "symbols": serialized["symbols"],
        "relationships": relationships,
        "framework_resolution": serialized["framework_resolution"],
        "framework_relationships": framework_relationships,
        "framework_relationships_by_type": {
            kind: framework_by_type[kind] for kind in sorted(framework_by_type)
        },
        "unresolved_framework_relationships": unresolved,
        "partial_framework_relationships": partial,
        **{
            key: by_type.get(kind, [])
            for key, kind in (
                ("imports", "IMPORTS"), ("inheritance", "INHERITS"),
                ("implementations", "IMPLEMENTS"), ("decorators", "DECORATES"),
                ("registrations", "REGISTERS"), ("tests", "TESTS"), ("exports", "EXPORTS"),
                ("framework_routes", "DECLARES_ROUTE"), ("framework_handlers", "HANDLES_ROUTE"),
                ("framework_inclusions", "INCLUDES_ROUTER"),
                ("framework_registrations", "REGISTERS_COMPONENT"),
                ("framework_bindings", "BINDS_IMPLEMENTATION"),
                ("framework_provider_dependencies", "DEPENDS_ON_PROVIDER"),
                ("framework_fixture_uses", "USES_FIXTURE"),
                ("framework_parameterized_tests", "PARAMETRIZES_TEST"),
                ("framework_urlconfig_settings", "CONFIGURES_URLCONF"),
            )
        },
    }
    return payload, by_type


def render_hub(model: RepositoryModel, analysis: Analysis) -> ArtifactPayload:
    result = analysis.result
    repository_map = model.to_dict()
    knowledge_payload, by_type = _knowledge_payload(repository_map)
    hub = build_knowledge_hub(
        model, result.architecture, result.domains, result.business_insights,
        analysis.narrative, _artifact_names(analysis.module_graph),
        result.archetype, result.architectural_insights,
    )
    experience = hub["onboarding_experience"]
    return {
        "repository_map.json": repository_map,
        "repository_knowledge.json": knowledge_payload,
        "repository_symbols.json": {"symbols": repository_map["symbols"]},
        "call_graph.json": {
            "nodes": sorted(
                {edge.caller_id for edge in model.call_edges}
                | {edge.callee_id for edge in model.call_edges if edge.callee_id is not None}
            ),
            "edges": repository_map["call_edges"],
        },
        "call_graph_analysis.json": result.call_graph_analysis,
        "resolution_gap_report.json": resolution_gap_report(model),
        "model_relationships.json": {
            "description": "Static Django model field references; not call graph edges.",
            "relationships": by_type.get("MODEL_FIELD_REFERENCE", []),
        },
        "architectural_flows.json": hub["architecture"]["architectural_flows"],
        "architectural_capabilities.json": hub["architecture"]["architectural_capabilities"],
        "architectural_workflows.json": hub["architecture"]["domain_workflows"],
        "architectural_findings.json": hub["architecture"]["architectural_findings"],
        "onboarding_narrative.json": hub["onboarding_narrative"],
        "onboarding_experience.json": experience,
        "repository_overview.json": experience["repository_overview"],
        "recommended_files.json": experience["recommended_files"],
        "ignore_for_now.json": experience["ignore_for_now"],
        "repository_overview.md": render_repository_overview(experience),
        "knowledge_hub.json": hub,
        "knowledge_hub.html": None,
        "manifest.json": None,
    }
