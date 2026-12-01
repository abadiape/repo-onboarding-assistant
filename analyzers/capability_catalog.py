"""Extensible deterministic vocabulary for architectural capability detection."""
from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class CapabilityDefinition:
    name: str
    description: str
    patterns: dict[str, tuple[str, ...]]
    aliases: tuple[str, ...] = ()


CAPABILITY_CATALOG = (
    CapabilityDefinition(
        "Repository Analysis",
        "Builds a structural understanding of the repository by scanning files, discovering symbols, and organizing repository metadata.",
        {
            "module": (r"repository_scan", r"scan_files", r"scan_io"),
            "symbol": (r"scan_repository", r"analyze_inventory"),
            "artifact": (r"repository_map\.json", r"repository_knowledge\.json"),
            "workflow": (r"repository scanning", r"repository analysis"),
            "flow_family": (r"repository scanning", r"repository analysis"),
            "archetype": (r"developer_tool",),
        },
        ("Repository Scanning", "Repository Discovery"),
    ),
    CapabilityDefinition(
        "Symbol Discovery",
        "Finds and indexes source-code symbols so other analysis stages can reason about repository structure.",
        {
            "module": (r"ast/parser", r"ast/python", r"symbols"),
            "symbol": (r"parse_python", r"extract_symbols", r"discover_symbols"),
            "artifact": (r"repository_symbols\.json",),
        },
    ),
    CapabilityDefinition(
        "Relationship Resolution",
        "Connects symbols and components using imports, calls, framework conventions, and other static relationships.",
        {
            "module": (r"relationship_resolver", r"architecture_relationships", r"ast/resolver"),
            "symbol": (r"resolve_relationship", r"resolve_import", r"resolve_call"),
            "artifact": (r"repository_knowledge\.json", r"resolution_gap_report\.json"),
            "workflow": (r"relationship resolution", r"relationship analysis"),
            "flow_family": (r"relationship resolution", r"relationship analysis"),
        },
    ),
    CapabilityDefinition(
        "Framework Detection",
        "Identifies frameworks, libraries, and repository technologies to enable framework-aware analysis.",
        {
            "module": (r"framework", r"scan_tooling"),
            "symbol": (r"framework", r"resolve_routes"),
            "artifact": (r"framework", r"repository_knowledge\.json"),
            "flow_family": (r"framework detection", r"framework resolution"),
            "archetype": (r"framework",),
        },
    ),
    CapabilityDefinition(
        "Dependency Analysis",
        "Inspects declared dependencies and their relationships to summarize the repository's technology and integration structure.",
        {
            "module": (r"scan_dependencies", r"dependency"),
            "symbol": (r"analyze_dependencies", r"aggregate_dependencies"),
            "artifact": (r"dependency_graph", r"repository_map\.json"),
            "flow_family": (r"dependency analysis", r"dependency scanning"),
        },
    ),
    CapabilityDefinition(
        "Call Graph Construction",
        "Builds a static graph of resolved and unresolved calls to support path tracing and connectivity analysis.",
        {
            "module": (r"call_graph", r"call_resolver"),
            "symbol": (r"callgraphindex", r"build_call_graph", r"find_path", r"fan_in", r"fan_out"),
            "artifact": (r"call_graph\.json", r"call_graph_analysis\.json"),
            "workflow": (r"call graph construction", r"call graph analysis"),
            "flow_family": (r"call graph construction", r"call graph analysis"),
        },
    ),
    CapabilityDefinition(
        "Architectural Analysis",
        "Infers architectural components, relationships, entry points, hotspots, and representative execution flows.",
        {
            "module": (r"architecture", r"architectural_insights"),
            "symbol": (r"extract_architecture", r"analyze_architectural_insights"),
            "artifact": (r"architecture_map\.json", r"architectural_flows\.json"),
            "workflow": (r"architectural analysis", r"architecture analysis"),
            "flow_family": (r"architectural analysis", r"architecture analysis"),
        },
    ),
    CapabilityDefinition(
        "Knowledge Generation",
        "Combines repository findings into structured, reusable onboarding knowledge and reports.",
        {
            "module": (r"knowledge_hub", r"architecture_reports", r"business_reports"),
            "symbol": (r"build_knowledge_hub", r"render_knowledge_hub_html"),
            "artifact": (r"knowledge_hub\.json", r"repository_story\.md"),
            "workflow": (r"knowledge generation", r"knowledge hub generation"),
            "flow_family": (r"knowledge generation", r"knowledge hub generation"),
        },
    ),
    CapabilityDefinition(
        "Documentation Generation",
        "Produces concise written guides and reports that help developers understand and navigate the repository.",
        {
            "module": (r"narrative_generation", r"narrative_repository_reports"),
            "symbol": (r"render_.*markdown", r"render_.*report"),
            "artifact": (r"summary\.md", r"learning_path\.md"),
            "flow_family": (r"documentation generation",),
        },
    ),
    CapabilityDefinition(
        "Dashboard Generation",
        "Creates a browsable dashboard that presents repository analysis results for onboarding.",
        {
            "module": (r"dashboard",),
            "symbol": (r"render_dashboard_html",),
            "artifact": (r"dashboard\.html",),
            "flow_family": (r"dashboard generation",),
        },
    ),
    CapabilityDefinition(
        "Static Code Analysis",
        "Analyzes source syntax and relationships without executing the repository's application code.",
        {
            "module": (r"analyzers/ast", r"ast/"),
            "symbol": (r"ast", r"parse_python"),
            "artifact": (r"repository_symbols\.json", r"call_graph\.json"),
            "flow_family": (r"static analysis",),
        },
    ),
    CapabilityDefinition(
        "Graph Analytics",
        "Measures graph connectivity and explores relationships and paths across repository symbols and components.",
        {
            "module": (r"call_graph", r"architecture_scoring"),
            "symbol": (r"fan_in", r"fan_out", r"reachable", r"find_path"),
            "artifact": (r"call_graph_analysis\.json", r"architectural_hotspots\.json"),
            "flow_family": (r"graph analysis", r"graph analytics"),
        },
    ),
)


def normalize_capability_name(
    name: str,
    catalog: tuple[CapabilityDefinition, ...] = CAPABILITY_CATALOG,
) -> str:
    """Resolve canonical names and known synonyms to one stable catalog label."""
    normalized = re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip()
    for definition in catalog:
        names = (definition.name, *definition.aliases)
        if normalized in {
            re.sub(r"[^a-z0-9]+", " ", candidate.casefold()).strip()
            for candidate in names
        }:
            return definition.name
    return " ".join(word.capitalize() for word in normalized.split())
