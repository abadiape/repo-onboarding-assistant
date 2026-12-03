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
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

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
from analyzers.call_graph import CallGraphIndex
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
from models.repository_archetype import RepositoryArchetype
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


def run_onboarding(
    repo_path: str | Path, output_dir: str | Path = "outputs", *, module_graph: str | None = None
) -> SkillResult:
    """Run the full onboarding skill and return a harness SkillResult."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    model: RepositoryModel = scan_repository(repo_path)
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
    ][:5]
    top_module_names = [
        item.name for item in business_insights.ranked_modules
        if item.tier != "Supporting"
    ][:3]
    top_capability_names = [
        item.name for item in business_insights.capabilities
        if item.priority != "low"
    ][:5]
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

    summary_path = out / "summary.md"
    learning_path_path = out / "learning_path.md"
    repo_map_path = out / "repository_map.json"
    knowledge_path = out / "repository_knowledge.json"
    symbols_path = out / "repository_symbols.json"
    call_graph_path = out / "call_graph.json"
    call_graph_analysis_path = out / "call_graph_analysis.json"
    resolution_gap_path = out / "resolution_gap_report.json"
    model_relationships_path = out / "model_relationships.json"
    architecture_summary_path = out / "architecture_summary.md"
    architecture_map_path = out / "architecture_map.json"
    entry_points_path = out / "entry_points.json"
    architectural_hotspots_path = out / "architectural_hotspots.json"
    execution_flows_path = out / "execution_flows.json"
    architectural_flows_path = out / "architectural_flows.json"
    architectural_capabilities_path = out / "architectural_capabilities.json"
    architectural_workflows_path = out / "architectural_workflows.json"
    architectural_findings_path = out / "architectural_findings.json"
    onboarding_narrative_path = out / "onboarding_narrative.json"
    call_flow_report_path = out / "call_flow_report.md"
    business_domains_path = out / "business_domains.md"
    business_capabilities_path = out / "business_capabilities.md"
    onboarding_priorities_path = out / "onboarding_priorities.md"
    executive_summary_path = out / "executive_summary.md"
    critical_modules_path = out / "critical_modules.md"
    first_week_onboarding_path = out / "first_week_onboarding.md"
    business_insights_path = out / "business_insights.md"
    business_story_path = out / "business_story.md"
    critical_workflows_path = out / "critical_workflows.md"
    first_week_story_path = out / "first_week_story.md"
    repository_story_path = out / "repository_story.md"
    business_risk_story_path = out / "business_risk_story.md"
    first_day_briefing_path = out / "first_day_briefing.md"
    domain_map_path = out / "domain_map.json"
    dashboard_path = out / "dashboard.html"
    knowledge_hub_path = out / "knowledge_hub.json"
    knowledge_hub_html_path = out / "knowledge_hub.html"

    summary_path.write_text(summary_md, encoding="utf-8")
    learning_path_path.write_text(learning_md, encoding="utf-8")
    repo_map_path.write_text(
        json.dumps(model.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    serialized_model = model.to_dict()
    repository_knowledge = json.dumps(
        {
            "symbols": serialized_model["symbols"],
            "relationships": serialized_model["relationships"],
            "framework_resolution": serialized_model["framework_resolution"],
            "framework_relationships": [
                item for item in serialized_model["relationships"]
                if item["framework_metadata"].get("framework")
            ],
            "framework_relationships_by_type": {
                kind: [
                    item for item in serialized_model["relationships"]
                    if item["framework_metadata"].get("framework")
                    and item["relationship_type"] == kind
                ]
                for kind in sorted({
                    item["relationship_type"] for item in serialized_model["relationships"]
                    if item["framework_metadata"].get("framework")
                })
            },
            "unresolved_framework_relationships": [
                item for item in serialized_model["relationships"]
                if item["framework_metadata"].get("framework")
                and (
                    item["source_id"].startswith("unresolved:")
                    or item["target_id"].startswith("unresolved:")
                    or item["framework_metadata"].get("resolution_status") in {"unresolved", "ambiguous"}
                    or item["framework_metadata"].get("receiver_resolution_status") == "ambiguous"
                )
            ],
            "partial_framework_relationships": [
                item for item in serialized_model["relationships"]
                if item["framework_metadata"].get("framework")
                and item["framework_metadata"].get("resolution_status") == "partial"
            ],
            **{
                key: [item for item in serialized_model["relationships"] if item["relationship_type"] == kind]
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
        },
        ensure_ascii=False, indent=2,
    ) + "\n"
    knowledge_path.write_text(repository_knowledge, encoding="utf-8")
    symbols_path.write_text(
        json.dumps({"symbols": serialized_model["symbols"]}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    call_graph_path.write_text(
        json.dumps({
            "nodes": sorted(
                {edge.caller_id for edge in model.call_edges}
                | {edge.callee_id for edge in model.call_edges if edge.callee_id is not None}
            ),
            "edges": serialized_model["call_edges"],
        }, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    call_graph_analysis_path.write_text(
        json.dumps(call_graph_analysis, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    resolution_gap_path.write_text(
        json.dumps(resolution_gap_report(model), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    model_relationships_path.write_text(
        json.dumps({
            "description": "Static Django model field references; not call graph edges.",
            "relationships": [
                item for item in serialized_model["relationships"]
                if item["relationship_type"] == "MODEL_FIELD_REFERENCE"
            ],
        }, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    architecture_summary_path.write_text(architecture_summary_md, encoding="utf-8")
    architecture_map_path.write_text(
        render_architecture_map_json(architecture), encoding="utf-8"
    )
    entry_points_path.write_text(
        json.dumps({"entry_points": architectural_insights.entry_points}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    architectural_hotspots_path.write_text(
        json.dumps({"hotspots": architectural_insights.hotspots}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    execution_flows_path.write_text(
        json.dumps({"flows": architectural_insights.execution_flows}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    call_flow_report_path.write_text(call_flow_report_md, encoding="utf-8")
    business_domains_path.write_text(business_domains_md, encoding="utf-8")
    business_capabilities_path.write_text(business_capabilities_md, encoding="utf-8")
    onboarding_priorities_path.write_text(onboarding_priorities_md, encoding="utf-8")
    executive_summary_path.write_text(executive_summary_md, encoding="utf-8")
    critical_modules_path.write_text(critical_modules_md, encoding="utf-8")
    first_week_onboarding_path.write_text(first_week_onboarding_md, encoding="utf-8")
    business_insights_path.write_text(business_insights_md, encoding="utf-8")
    business_story_path.write_text(business_story_md, encoding="utf-8")
    critical_workflows_path.write_text(critical_workflows_md, encoding="utf-8")
    first_week_story_path.write_text(first_week_story_md, encoding="utf-8")
    repository_story_path.write_text(repository_story_md, encoding="utf-8")
    business_risk_story_path.write_text(business_risk_story_md, encoding="utf-8")
    first_day_briefing_path.write_text(first_day_briefing_md, encoding="utf-8")
    domain_map_path.write_text(
        json.dumps(
            {
                "repository_name": model.repository_name,
                "repository_archetype": archetype.to_dict(),
                **domains.to_dict(),
                "business_insights": business_insights.to_dict(),
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    diagram_paths = {}
    for name, content in diagrams.items():
        diagram_path = out / name
        diagram_path.write_text(content, encoding="utf-8")
        diagram_paths[name] = diagram_path
    dashboard_path.write_text(
        render_dashboard_html(
            model, insights, architecture_summary_md, diagrams, architecture, call_graph_analysis,
        ),
        encoding="utf-8",
    )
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
    architectural_flows_path.write_text(
        json.dumps(hub["architecture"]["architectural_flows"], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    architectural_capabilities_path.write_text(
        json.dumps(
            hub["architecture"]["architectural_capabilities"],
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    architectural_workflows_path.write_text(
        json.dumps(
            hub["architecture"]["domain_workflows"],
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    architectural_findings_path.write_text(
        json.dumps(hub["architecture"]["architectural_findings"], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    onboarding_narrative_path.write_text(
        json.dumps(hub["onboarding_narrative"], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    experience = hub["onboarding_experience"]
    for name, data in (
        ("onboarding_experience.json", experience),
        ("repository_overview.json", experience["repository_overview"]),
        ("recommended_files.json", experience["recommended_files"]),
        ("ignore_for_now.json", experience["ignore_for_now"]),
    ):
        (out / name).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
    (out / "repository_overview.md").write_text(
        render_repository_overview(experience), encoding="utf-8",
    )
    registry = register_artifacts(out, diagram_paths)
    hub["artifact_descriptions"] = {
        artifact.name: artifact.description for artifact in registry.list_artifacts()
    }
    hub["artifact_sizes"] = {
        name: (out / name).stat().st_size
        for name in artifact_names if name != "knowledge_hub.json"
    }
    knowledge_hub_path.write_text(
        json.dumps(hub, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # Its own size is known only after the JSON snapshot is written.
    hub["artifact_sizes"]["knowledge_hub.json"] = knowledge_hub_path.stat().st_size
    knowledge_hub_html_path.write_text(render_knowledge_hub_html(hub), encoding="utf-8")

    result = SkillResult(
        summary="Repository onboarding analysis completed",
        artifacts=registry.list_artifacts(),
    )

    print(f"Repository: {model.repository_name}")
    print(f"Languages: {', '.join(model.languages) or 'none detected'}")
    print(f"Frameworks: {', '.join(model.frameworks) or 'none detected'}")
    print(f"Start with: {knowledge_hub_html_path.resolve()}")
    print(f"Artifacts written to {out.resolve()}:")
    for artifact in result.artifacts:
        print(f"  - {artifact.name} ({artifact.path})")

    return result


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
    args = parser.parse_args(argv)

    try:
        run_onboarding(args.repository, args.output_dir, module_graph=args.module_graph)
    except (FileNotFoundError, NotADirectoryError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
