"""Extensible deterministic vocabulary for domain workflow synthesis."""
from __future__ import annotations

from dataclasses import dataclass, field
import re


@dataclass(frozen=True)
class WorkflowStageDefinition:
    title: str
    description: str
    capabilities: tuple[str, ...] = ()
    evidence_patterns: dict[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class WorkflowDefinition:
    name: str
    description_template: str
    capabilities: tuple[str, ...]
    evidence_patterns: dict[str, tuple[str, ...]]
    stages: tuple[WorkflowStageDefinition, ...]
    aliases: tuple[str, ...] = ()


WORKFLOW_CATALOG = (
    WorkflowDefinition(
        name="Repository Understanding Workflow",
        description_template=(
            "Builds a comprehensive structural understanding of the repository "
            "by progressing through {stages}."
        ),
        capabilities=(
            "Repository Analysis", "Symbol Discovery",
            "Relationship Resolution", "Framework Detection",
        ),
        evidence_patterns={
            "module": (r"repository_scan", r"scan_files", r"scan_io", r"ast", r"symbols", r"relationship", r"framework"),
            "flow": (r"repository", r"symbol", r"relationship", r"framework"),
            "artifact": (r"repository_map", r"repository_symbols", r"repository_knowledge", r"resolution_gap", r"framework"),
            "archetype": (r"developer_tool", r"framework", r"library", r"cli_tool", r"sdk"),
        },
        stages=(
            WorkflowStageDefinition(
                "Repository Scanning",
                "Inventory source files and organize repository structure.",
                ("Repository Analysis",),
                {
                    "module": (r"repository_scan", r"scan_files", r"scan_io"),
                    "artifact": (r"repository_map",),
                    "flow": (r"repository scanning",),
                },
            ),
            WorkflowStageDefinition(
                "Symbol Discovery",
                "Find and index symbols that later analysis stages can connect.",
                ("Symbol Discovery",),
                {
                    "module": (r"ast", r"symbols"),
                    "artifact": (r"repository_symbols",),
                    "flow": (r"symbol discovery",),
                },
            ),
            WorkflowStageDefinition(
                "Relationship Resolution",
                "Connect symbols and components using static and framework-aware evidence.",
                ("Relationship Resolution",),
                {
                    "module": (r"relationship",),
                    "artifact": (r"resolution_gap",),
                    "flow": (r"relationship",),
                },
            ),
            WorkflowStageDefinition(
                "Framework Detection",
                "Identify repository frameworks and apply their structural conventions.",
                ("Framework Detection",),
                {
                    "module": (r"framework",),
                    "artifact": (r"framework",),
                    "flow": (r"framework",),
                },
            ),
        ),
        aliases=("Repository Analysis Workflow", "Repository Discovery Workflow"),
    ),
    WorkflowDefinition(
        name="Architecture Analysis Workflow",
        description_template=(
            "Analyzes repository structure and dependencies to identify important "
            "architectural insights through {stages}."
        ),
        capabilities=(
            "Call Graph Construction", "Graph Analytics",
            "Dependency Analysis", "Architectural Analysis",
        ),
        evidence_patterns={
            "module": (r"call_graph", r"architecture", r"dependency"),
            "flow": (r"graph", r"architecture", r"dependency"),
            "artifact": (r"call_graph", r"architecture_map", r"architectural_hotspots", r"dependency_graph"),
        },
        stages=(
            WorkflowStageDefinition(
                "Graph Construction",
                "Build a static relationship model for repository symbols.",
                ("Call Graph Construction",),
                {
                    "module": (r"call_graph",),
                    "artifact": (r"call_graph",),
                    "flow": (r"graph construction",),
                },
            ),
            WorkflowStageDefinition(
                "Dependency Analysis",
                "Summarize declared dependencies and their architectural relationships.",
                ("Dependency Analysis",),
                {
                    "module": (r"dependency",),
                    "artifact": (r"dependency_graph",),
                    "flow": (r"dependency analysis",),
                },
            ),
            WorkflowStageDefinition(
                "Hotspot Detection",
                "Use graph connectivity to highlight structurally significant areas.",
                ("Graph Analytics",),
                {
                    "artifact": (r"architectural_hotspots", r"call_graph_analysis"),
                    "flow": (r"hotspot detection",),
                },
            ),
            WorkflowStageDefinition(
                "Architectural Insight Generation",
                "Infer components, relationships, and representative architectural flows.",
                ("Architectural Analysis",),
                {
                    "module": (r"architectural_insights",),
                    "artifact": (r"architecture_map",),
                    "flow": (r"architectural insight",),
                },
            ),
        ),
        aliases=("Architecture Discovery Workflow",),
    ),
    WorkflowDefinition(
        name="Knowledge Generation Workflow",
        description_template=(
            "Transforms repository analysis results into onboarding artifacts and "
            "developer-facing knowledge resources through {stages}."
        ),
        capabilities=(
            "Architectural Analysis", "Knowledge Generation", "Documentation Generation",
        ),
        evidence_patterns={
            "module": (r"knowledge_hub", r"narrative", r"reports"),
            "flow": (r"knowledge", r"documentation", r"report"),
            "artifact": (r"knowledge_hub", r"repository_story", r"summary", r"learning_path", r"first_day"),
        },
        stages=(
            WorkflowStageDefinition(
                "Architectural Insight Generation",
                "Prepare structured findings from repository architecture evidence.",
                ("Architectural Analysis",),
                {
                    "module": (r"architectural_insights",),
                    "artifact": (r"architecture_map",),
                    "flow": (r"architectural analysis",),
                },
            ),
            WorkflowStageDefinition(
                "Knowledge Hub Assembly",
                "Combine analysis results into structured, reusable onboarding knowledge.",
                ("Knowledge Generation",),
                {
                    "module": (r"knowledge_hub",),
                    "artifact": (r"knowledge_hub",),
                    "flow": (r"knowledge",),
                },
            ),
            WorkflowStageDefinition(
                "Documentation Generation",
                "Produce concise reports and guides for developer onboarding.",
                ("Documentation Generation",),
                {
                    "module": (r"narrative", r"reports"),
                    "artifact": (r"repository_story", r"summary", r"learning_path"),
                    "flow": (r"documentation", r"report"),
                },
            ),
        ),
        aliases=("Knowledge Generation Pipeline",),
    ),
    WorkflowDefinition(
        name="Dependency Analysis Workflow",
        description_template=(
            "Explains how repository dependencies and relationships are identified "
            "and organized through {stages}."
        ),
        capabilities=("Dependency Analysis", "Relationship Resolution"),
        evidence_patterns={
            "module": (r"dependency", r"relationship"),
            "flow": (r"dependency", r"relationship"),
            "artifact": (r"dependency_graph", r"repository_knowledge", r"resolution_gap"),
        },
        stages=(
            WorkflowStageDefinition(
                "Dependency Inventory",
                "Collect declared dependencies and repository relationship signals.",
                ("Dependency Analysis",),
                {"module": (r"dependency",), "artifact": (r"dependency_graph",)},
            ),
            WorkflowStageDefinition(
                "Relationship Resolution",
                "Connect dependency and symbol evidence into a navigable model.",
                ("Relationship Resolution",),
                {"module": (r"relationship",), "artifact": (r"repository_knowledge", r"resolution_gap")},
            ),
        ),
    ),
    WorkflowDefinition(
        name="Framework Discovery Workflow",
        description_template=(
            "Identifies framework signals and resolves framework-specific structure "
            "through {stages}."
        ),
        capabilities=("Framework Detection", "Relationship Resolution"),
        evidence_patterns={
            "module": (r"framework", r"relationship"),
            "flow": (r"framework",),
            "artifact": (r"framework", r"repository_knowledge"),
        },
        stages=(
            WorkflowStageDefinition(
                "Framework Signal Detection",
                "Recognize frameworks from repository dependencies and conventions.",
                ("Framework Detection",),
                {"module": (r"framework",), "artifact": (r"framework",)},
            ),
            WorkflowStageDefinition(
                "Framework Relationship Resolution",
                "Resolve framework declarations into repository components and symbols.",
                ("Relationship Resolution",),
                {"module": (r"relationship",), "artifact": (r"repository_knowledge",)},
            ),
        ),
    ),
    WorkflowDefinition(
        name="Graph Construction Workflow",
        description_template=(
            "Builds a static graph and derives structural measurements through {stages}."
        ),
        capabilities=("Call Graph Construction", "Graph Analytics"),
        evidence_patterns={
            "module": (r"call_graph",),
            "flow": (r"graph",),
            "artifact": (r"call_graph",),
        },
        stages=(
            WorkflowStageDefinition(
                "Call Graph Construction",
                "Build a static graph from resolved repository calls.",
                ("Call Graph Construction",),
                {"module": (r"call_graph",), "artifact": (r"call_graph",)},
            ),
            WorkflowStageDefinition(
                "Graph Measurement",
                "Measure connectivity and explore important graph relationships.",
                ("Graph Analytics",),
                {"artifact": (r"call_graph_analysis", "architectural_hotspots")},
            ),
        ),
    ),
    WorkflowDefinition(
        name="Documentation Generation Workflow",
        description_template=(
            "Turns repository findings into developer-facing guides through {stages}."
        ),
        capabilities=("Documentation Generation", "Knowledge Generation"),
        evidence_patterns={
            "module": (r"narrative", r"reports", r"knowledge_hub"),
            "flow": (r"documentation", r"report", r"knowledge"),
            "artifact": (r"repository_story", r"summary", r"learning_path", r"first_day"),
        },
        stages=(
            WorkflowStageDefinition(
                "Knowledge Preparation",
                "Gather repository findings for onboarding materials.",
                ("Knowledge Generation",),
                {"module": (r"knowledge_hub",), "artifact": (r"knowledge_hub",)},
            ),
            WorkflowStageDefinition(
                "Guide and Report Production",
                "Generate concise documentation for repository contributors.",
                ("Documentation Generation",),
                {"module": (r"narrative", r"reports"), "artifact": (r"repository_story", r"summary", r"learning_path")},
            ),
        ),
    ),
)


def normalize_workflow_name(
    name: str,
    catalog: tuple[WorkflowDefinition, ...] = WORKFLOW_CATALOG,
) -> str:
    """Resolve canonical names and configured aliases to one stable workflow label."""
    normalized = re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip()
    for definition in catalog:
        names = (definition.name, *definition.aliases)
        if normalized in {
            re.sub(r"[^a-z0-9]+", " ", candidate.casefold()).strip()
            for candidate in names
        }:
            return definition.name
    return " ".join(word.capitalize() for word in normalized.split())
