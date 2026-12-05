"""Skill entrypoint: scan a repository and generate onboarding artifacts.

Usage:
    python skills/onboarding_skill.py /path/to/repository [--output-dir outputs]
    python skills/onboarding_skill.py /path/to/repository -o /tmp/my-output

Produces (in the output dir):
    summary.md, learning_path.md, repository_map.json, architecture artifacts,
    dashboard.html, and manifest.json

Returns a harness SkillResult with registered Artifacts.
"""
# Explicit aliases preserve the original import paths.
# ruff: noqa: PLC0414
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, NamedTuple

from analyzers.constants import TOP_K, TOP_K_SMALL
from analyzers.architecture_analyzer import (
    extract_architecture,
    render_architecture_map_json,
    render_architecture_summary_markdown,
    render_execution_flow_mermaid,
    render_module_graph_mermaid,
    render_subsystem_map_mermaid,
    render_system_overview_mermaid,
)
from analyzers.architectural_insights import (
    ArchitecturalInsights,
    analyze_architectural_insights,
    render_call_flow_report,
    render_repository_architecture_story,
)
from analyzers.business_insights import (
    analyze_business_insights,
    render_business_insights_markdown,
    render_critical_modules_markdown,
    render_executive_summary_markdown,
    render_first_week_onboarding_markdown,
)
from analyzers.call_graph import CallGraphAnalysis, CallGraphIndex
from analyzers.domain_discovery import (
    analyze_domains,
    domain_learning_steps,
    render_business_capabilities_markdown,
    render_business_domains_markdown,
    render_onboarding_priorities_markdown,
)
from analyzers.narrative_generation import (
    generate_business_narrative,
    render_business_risk_story_markdown,
    render_business_story_markdown,
    render_critical_workflows_markdown,
    render_first_day_briefing_markdown,
    render_first_week_story_markdown,
    render_repository_story_markdown,
)
from analyzers.onboarding_analyzer import (
    OnboardingInsights,
    analyze_inventory,
    render_learning_path_markdown,
    render_summary_markdown,
)
from analyzers.onboarding_experience import render_repository_overview
from analyzers.repository_archetype import analyze_repository_archetype
from analyzers.repository_scan import scan_repository
from analyzers.resolution_gaps import resolution_gap_report
from analyzers.technical_onboarding import technical_markdown, technical_topics
from artifacts.dashboard import render_dashboard_html
from artifacts.knowledge_hub import build_knowledge_hub, render_knowledge_hub_html
from models.models import RepositoryModel
from models.architecture_model import ArchitectureModel
from models.business_insights import BusinessInsights
from models.domain_discovery import DomainDiscovery
from models.repository_archetype import ArchetypeResult, RepositoryArchetype
from skills.artifact_registry import (
    Artifact as Artifact,
)
from skills.artifact_registry import (
    ArtifactRegistry as ArtifactRegistry,
)
from skills.artifact_registry import (
    ArtifactType as ArtifactType,
)
from skills.artifact_registry import (
    SkillResult as SkillResult,
)
from skills.artifact_registry import (
    register_artifacts,
)

logger = logging.getLogger(__name__)



class AnalysisResult(NamedTuple):
    """Everything the render phase needs from the analysis phase."""

    archetype: ArchetypeResult
    architecture: ArchitectureModel
    call_graph_analysis: CallGraphAnalysis
    architectural_insights: ArchitecturalInsights
    domains: DomainDiscovery
    business_insights: BusinessInsights
    insights: OnboardingInsights
    top_domain_names: list[str]
    top_module_names: list[str]
    top_capability_names: list[str]


def scan_phase(repo_path: str | Path) -> RepositoryModel:
    """Scan the repository into its normalized model."""
    return scan_repository(repo_path)


def analyze_phase(model: RepositoryModel) -> AnalysisResult:
    """Run every analyzer over the scanned model."""
    archetype = analyze_repository_archetype(model)
    architecture = extract_architecture(model)
    call_graph_analysis = CallGraphIndex(model.symbols, model.call_edges).analyze()
    architectural_insights = analyze_architectural_insights(
        model, architecture, archetype,
    )
    domains = analyze_domains(model, architecture, archetype)
    business_insights = analyze_business_insights(architecture, domains, archetype, model)
    insights = analyze_inventory(model, architecture)
    top_domain_names = [
        item.name for item in business_insights.domain_impacts
        if item.onboarding_importance in {"Very High", "High"}
    ][:TOP_K]
    top_module_names = [
        item.name for item in business_insights.ranked_modules
        if item.tier != "Supporting"
    ][:TOP_K_SMALL]
    top_capability_names = [
        item.name for item in business_insights.capabilities
        if item.priority != "low"
    ][:TOP_K]
    if archetype.archetype == RepositoryArchetype.BUSINESS_APPLICATION:
        insights.learning_path = domain_learning_steps(
            domains,
            top_domain_names=top_domain_names,
            top_module_names=top_module_names,
            top_capability_names=top_capability_names,
        ) + insights.learning_path
    else:
        insights.learning_path = [
            {"step": 0, **step} for step in business_insights.learning_plan
        ] + insights.learning_path
        insights.summary = insights.summary.replace(
            "Project-owned modules and business areas", "Project-owned areas"
        )
    for step in insights.learning_path:
        if step["title"] == "Explore project-owned areas" and top_module_names:
            step["detail"] = (
                "Start with " + ", ".join(f"`{name}`" for name in top_module_names)
                + "; consult `domain_map.json` for the full area inventory."
            )
    for index, step in enumerate(insights.learning_path, 1):
        step["step"] = index
    return AnalysisResult(
        archetype=archetype, architecture=architecture,
        call_graph_analysis=call_graph_analysis,
        architectural_insights=architectural_insights, domains=domains,
        business_insights=business_insights, insights=insights,
        top_domain_names=top_domain_names, top_module_names=top_module_names,
        top_capability_names=top_capability_names,
    )


def render_phase(
    model: RepositoryModel, analysis: AnalysisResult, *, module_graph: str | None = None
) -> dict[str, Any]:
    """Build every artifact in memory.

    Values are text (written verbatim) or JSON-serializable data. The
    knowledge hub JSON, HTML, and manifest are finalized during writing.
    """
    archetype, architecture = analysis.archetype, analysis.architecture
    call_graph_analysis = analysis.call_graph_analysis
    architectural_insights = analysis.architectural_insights
    domains, business_insights = analysis.domains, analysis.business_insights
    insights = analysis.insights
    top_domain_names = analysis.top_domain_names
    top_module_names = analysis.top_module_names
    top_capability_names = analysis.top_capability_names
    summary_md = render_summary_markdown(model, insights)
    learning_md = render_learning_path_markdown(model, insights)
    business_domains_md = render_business_domains_markdown(domains, insights=business_insights)
    business_capabilities_md = render_business_capabilities_markdown(domains)
    onboarding_priorities_md = render_onboarding_priorities_markdown(
        domains,
        top_domain_names=top_domain_names,
        top_module_names=top_module_names,
        top_capability_names=top_capability_names,
    )
    executive_summary_md = render_executive_summary_markdown(
        architecture, business_insights
    )
    critical_modules_md = render_critical_modules_markdown(business_insights)
    first_week_onboarding_md = render_first_week_onboarding_markdown(business_insights)
    business_insights_md = render_business_insights_markdown(business_insights)
    narrative = generate_business_narrative(architecture, domains, business_insights, archetype, model)
    business_story_md = render_business_story_markdown(narrative)
    critical_workflows_md = render_critical_workflows_markdown(narrative)
    first_week_story_md = render_first_week_story_markdown(narrative)
    repository_story_md = render_repository_story_markdown(narrative)
    business_risk_story_md = render_business_risk_story_markdown(narrative)
    first_day_briefing_md = render_first_day_briefing_markdown(narrative)
    if archetype.archetype != RepositoryArchetype.BUSINESS_APPLICATION:
        topics = technical_topics(model, archetype.archetype)
        plan = business_insights.learning_plan
        purpose = narrative.system_purpose
        def technical(title: str, *, selected_topics=topics, selected_plan=plan) -> str:
            return technical_markdown(title, purpose, selected_topics, selected_plan)

        business_domains_md = technical("Repository Concepts", selected_plan=[])
        business_capabilities_md = technical("Repository Capabilities", selected_plan=[])
        onboarding_priorities_md = technical("Onboarding Priorities", selected_topics=[])
        executive_summary_md = technical("Repository Overview", selected_topics=topics[:3], selected_plan=plan[:2])
        critical_modules_md = technical("Starting Points", selected_plan=[])
        first_week_onboarding_md = technical("First-Week Onboarding", selected_topics=[])
        business_insights_md = technical("Repository Insights", selected_plan=[])
        business_story_md = technical("Repository Story")
        critical_workflows_md = technical("Execution and Integration", selected_plan=[])
        first_week_story_md = technical("First-Week Story", selected_topics=[])
        repository_story_md = technical("Repository Story")
        business_risk_story_md = technical("Change Considerations", selected_plan=[])
        first_day_briefing_md = technical("First-Day Briefing", selected_topics=topics[:2], selected_plan=plan[:1])
    repository_story_md += "\n" + render_repository_architecture_story(
        model, architecture, archetype, architectural_insights,
    )
    call_flow_report_md = render_call_flow_report(architectural_insights, model.repository_name)
    architecture_summary_md = render_architecture_summary_markdown(architecture)
    diagrams = {
        "system_overview.mmd": render_system_overview_mermaid(architecture),
        "execution_flow.mmd": render_execution_flow_mermaid(architecture),
        "subsystem_map.mmd": render_subsystem_map_mermaid(architecture),
    }
    if module_graph is not None:
        diagrams["module_graph.mmd"] = render_module_graph_mermaid(architecture, module_graph)

    repo_map_payload = model.to_dict()
    serialized_model = repo_map_payload
    relationships = serialized_model["relationships"]
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    framework_by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    framework_relationships: list[dict[str, Any]] = []
    unresolved_framework: list[dict[str, Any]] = []
    partial_framework: list[dict[str, Any]] = []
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
            unresolved_framework.append(item)
        if status == "partial":
            partial_framework.append(item)
    knowledge_payload = {
        "symbols": serialized_model["symbols"],
        "relationships": relationships,
        "framework_resolution": serialized_model["framework_resolution"],
        "framework_relationships": framework_relationships,
        "framework_relationships_by_type": {
            kind: framework_by_type[kind] for kind in sorted(framework_by_type)
        },
        "unresolved_framework_relationships": unresolved_framework,
        "partial_framework_relationships": partial_framework,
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
    artifact_names = [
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
        "first_day_briefing.md", *diagrams, "dashboard.html", "knowledge_hub.json",
        "manifest.json",
    ]
    hub = build_knowledge_hub(
        model, architecture, domains, business_insights, narrative, artifact_names,
        archetype, architectural_insights,
    )
    experience = hub["onboarding_experience"]
    rendered: dict[str, Any] = {
        "summary.md": summary_md,
        "learning_path.md": learning_md,
        "repository_map.json": repo_map_payload,
        "repository_knowledge.json": knowledge_payload,
        "repository_symbols.json": {"symbols": serialized_model["symbols"]},
        "call_graph.json": {
            "nodes": sorted(
                {edge.caller_id for edge in model.call_edges}
                | {edge.callee_id for edge in model.call_edges if edge.callee_id is not None}
            ),
            "edges": serialized_model["call_edges"],
        },
        "call_graph_analysis.json": call_graph_analysis,
        "resolution_gap_report.json": resolution_gap_report(model),
        "model_relationships.json": {
            "description": "Static Django model field references; not call graph edges.",
            "relationships": by_type.get("MODEL_FIELD_REFERENCE", []),
        },
        "architecture_summary.md": architecture_summary_md,
        "architecture_map.json": render_architecture_map_json(architecture),
        "entry_points.json": {"entry_points": architectural_insights.entry_points},
        "architectural_hotspots.json": {"hotspots": architectural_insights.hotspots},
        "execution_flows.json": {"flows": architectural_insights.execution_flows},
        "call_flow_report.md": call_flow_report_md,
        "business_domains.md": business_domains_md,
        "business_capabilities.md": business_capabilities_md,
        "onboarding_priorities.md": onboarding_priorities_md,
        "executive_summary.md": executive_summary_md,
        "critical_modules.md": critical_modules_md,
        "first_week_onboarding.md": first_week_onboarding_md,
        "business_insights.md": business_insights_md,
        "business_story.md": business_story_md,
        "critical_workflows.md": critical_workflows_md,
        "first_week_story.md": first_week_story_md,
        "repository_story.md": repository_story_md,
        "business_risk_story.md": business_risk_story_md,
        "first_day_briefing.md": first_day_briefing_md,
        "domain_map.json": {
            "repository_name": model.repository_name,
            "repository_archetype": archetype.to_dict(),
            **domains.to_dict(),
            "business_insights": business_insights.to_dict(),
        },
        **diagrams,
        "dashboard.html": render_dashboard_html(
            model, insights, architecture_summary_md, diagrams, architecture, call_graph_analysis,
        ),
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
    return rendered


def _write_artifact(path: Path, content: Any) -> None:
    text = content if isinstance(content, str) else (
        json.dumps(content, ensure_ascii=False, indent=2) + "\n"
    )
    path.write_text(text, encoding="utf-8")


def write_phase(out: Path, rendered: dict[str, Any]) -> ArtifactRegistry:
    """Write rendered artifacts to out and return the artifact registry."""
    out.mkdir(parents=True, exist_ok=True)
    hub = rendered["knowledge_hub.json"]
    diagram_paths: dict[str, Path] = {}
    for name, content in rendered.items():
        if name in {"knowledge_hub.json", "knowledge_hub.html", "manifest.json"}:
            continue
        _write_artifact(out / name, content)
        if name.endswith(".mmd"):
            diagram_paths[name] = out / name
    registry = register_artifacts(out, diagram_paths)
    hub["artifact_descriptions"] = {
        artifact.name: artifact.description for artifact in registry.list_artifacts()
    }
    hub["artifact_sizes"] = {
        name: (out / name).stat().st_size
        for name in hub["artifacts"] if name != "knowledge_hub.json"
    }
    knowledge_hub_path = out / "knowledge_hub.json"
    _write_artifact(knowledge_hub_path, hub)
    # Its own size is known only after the JSON snapshot is written.
    hub["artifact_sizes"]["knowledge_hub.json"] = knowledge_hub_path.stat().st_size
    (out / "knowledge_hub.html").write_text(render_knowledge_hub_html(hub), encoding="utf-8")
    return registry


def run_onboarding(
    repo_path: str | Path, output_dir: str | Path = "outputs", *, module_graph: str | None = None
) -> SkillResult:
    """Run the full onboarding skill and return a harness SkillResult."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    model = scan_phase(repo_path)
    analysis = analyze_phase(model)
    rendered = render_phase(model, analysis, module_graph=module_graph)
    registry = write_phase(out, rendered)

    result = SkillResult(
        summary="Repository onboarding analysis completed",
        artifacts=registry.list_artifacts(),
    )

    logger.info("Repository: %s", model.repository_name)
    logger.info("Languages: %s", ", ".join(model.languages) or "none detected")
    logger.info("Frameworks: %s", ", ".join(model.frameworks) or "none detected")
    logger.info("Start with: %s", (out / "knowledge_hub.html").resolve())
    logger.info("Artifacts written to %s:", out.resolve())
    for artifact in result.artifacts:
        logger.info("  - %s (%s)", artifact.name, artifact.path)

    return result


class _CliFormatter(logging.Formatter):
    """Plain messages, except labelled debug diagnostics."""

    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        if record.levelno > logging.DEBUG:
            return message
        return f"DEBUG {record.name}: {message}"


class _InfoOnly(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno == logging.INFO


def configure_logging(*, quiet: bool = False, verbose: bool = False) -> None:
    """Send info lines to stdout and everything else to stderr."""
    level = logging.ERROR if quiet else logging.DEBUG if verbose else logging.INFO
    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.addFilter(_InfoOnly())
    stderr_handler = logging.StreamHandler(sys.stderr)
    stderr_handler.addFilter(lambda record: record.levelno != logging.INFO)
    for handler in (stdout_handler, stderr_handler):
        handler.setFormatter(_CliFormatter("%(message)s"))
    logging.basicConfig(level=level, handlers=[stdout_handler, stderr_handler], force=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="repo-onboarding-assistant",
        description="Analyze a source repository and generate onboarding artifacts.",
    )
    parser.add_argument("repository", help="Path to the repository to analyze")
    parser.add_argument("-o", "--output-dir", default="outputs",
                        help="Directory for generated artifacts (default: outputs)")
    parser.add_argument("--module-graph", metavar="PATH",
                        help="Also generate a module graph for a detected repository-relative area")
    verbosity = parser.add_mutually_exclusive_group()
    verbosity.add_argument("-q", "--quiet", action="store_true",
                           help="Suppress progress output; only errors are shown")
    verbosity.add_argument("-v", "--verbose", action="store_true",
                           help="Also show debug diagnostics on stderr")
    args = parser.parse_args(argv)
    configure_logging(quiet=args.quiet, verbose=args.verbose)

    try:
        run_onboarding(args.repository, args.output_dir, module_graph=args.module_graph)
    except (FileNotFoundError, NotADirectoryError, ValueError) as exc:
        logger.error("Error: %s", exc)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
