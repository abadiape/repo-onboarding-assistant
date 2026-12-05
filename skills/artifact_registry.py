"""Harness compatibility and onboarding artifact registration."""
from __future__ import annotations

import json
from pathlib import Path

__all__ = [
    "Artifact",
    "ArtifactRegistry",
    "ArtifactType",
    "SKILL_NAME",
    "SKILL_VERSION",
    "SkillResult",
    "declared_artifact_names",
    "minimal_artifact_names",
    "register_artifacts",
]

SKILL_NAME = "repo-onboarding-assistant"
SKILL_VERSION = "0.1.0"


try:
    from llm_harness_lite import Artifact, ArtifactRegistry, ArtifactType, SkillResult
except ImportError:  # Fallback so the skill logic stays testable without the harness
    from enum import Enum

    class ArtifactType(str, Enum):  # type: ignore[no-redef]  # preserve the no-harness fallback
        MARKDOWN = "markdown"
        JSON = "json"
        MERMAID = "mermaid"
        HTML = "html"

    class Artifact:  # type: ignore[no-redef]
        def __init__(self, name, type, path, description="", metadata=None):
            self.name = name
            self.type = type
            self.path = path
            self.description = description
            self.metadata = metadata or {}

        def to_dict(self):
            t = self.type.value if isinstance(self.type, ArtifactType) else self.type
            return {"name": self.name, "type": t, "path": str(self.path),
                    "description": self.description, "metadata": self.metadata}

    class SkillResult:  # type: ignore[no-redef]
        def __init__(self, summary, artifacts=None):
            self.summary = summary
            self.artifacts = artifacts or []

    class ArtifactRegistry:  # type: ignore[no-redef]
        def __init__(self):
            self._artifacts = []

        def register(self, artifact):
            self._artifacts.append(artifact)
            return artifact

        def list_artifacts(self):
            return list(self._artifacts)

        def export_manifest(self, path="outputs/manifest.json"):
            from datetime import datetime, timezone

            manifest_path = Path(path)
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest = {
                # timezone.utc also works on Python 3.10.
                "generated_at": datetime.now(timezone.utc).isoformat(),  # noqa: UP017
                "artifacts": [a.to_dict() for a in self._artifacts],
            }
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            return manifest_path


def register_artifacts(
    out: Path,
    diagram_paths: dict[str, Path],
    *,
    write_manifest: bool = True,
) -> ArtifactRegistry:
    registry = ArtifactRegistry()
    registry.register(Artifact(
        name="summary.md", type=ArtifactType.MARKDOWN, path=str(out / "summary.md"),
        description="Repository overview in Markdown.",
    ))
    registry.register(Artifact(
        name="learning_path.md", type=ArtifactType.MARKDOWN, path=str(out / "learning_path.md"),
        description="Step-by-step suggested onboarding path.",
    ))
    registry.register(Artifact(
        name="repository_map.json", type=ArtifactType.JSON, path=str(out / "repository_map.json"),
        description="Structured RepositoryModel for the scanned repository.",
    ))
    registry.register(Artifact(
        name="repository_knowledge.json", type=ArtifactType.JSON, path=str(out / "repository_knowledge.json"),
        description="Repository symbol and relationship knowledge with source evidence.",
    ))
    registry.register(Artifact(
        name="repository_symbols.json", type=ArtifactType.JSON, path=str(out / "repository_symbols.json"),
        description="Symbol catalog for call graph traversal; relationships are in repository_knowledge.json.",
    ))
    registry.register(Artifact(
        name="call_graph.json", type=ArtifactType.JSON, path=str(out / "call_graph.json"),
        description="Static Python call edges referencing repository symbol IDs.",
    ))
    registry.register(Artifact(
        name="call_graph_analysis.json", type=ArtifactType.JSON, path=str(out / "call_graph_analysis.json"),
        description="Call graph connectivity and resolution statistics.",
    ))
    registry.register(Artifact(
        name="resolution_gap_report.json", type=ArtifactType.JSON, path=str(out / "resolution_gap_report.json"),
        description="Heuristic categories and local candidates for unresolved calls.",
    ))
    registry.register(Artifact(
        name="model_relationships.json", type=ArtifactType.JSON, path=str(out / "model_relationships.json"),
        description="Static Django model field references, separate from call paths.",
    ))
    registry.register(Artifact(
        name="architecture_summary.md",
        type=ArtifactType.MARKDOWN,
        path=str(out / "architecture_summary.md"),
        description="Onboarding-focused explanation of the inferred system architecture.",
    ))
    registry.register(Artifact(
        name="architecture_map.json",
        type=ArtifactType.JSON,
        path=str(out / "architecture_map.json"),
        description="Machine-readable architecture components and relationships.",
    ))
    for name, description in (
        ("entry_points.json", "Detected framework, script, command, job, and public API entry points."),
        ("architectural_hotspots.json", "High-connectivity symbols and significant architectural components."),
        ("execution_flows.json", "Static call paths discovered from detected entry points."),
        ("architectural_flows.json", "Heuristic flow families synthesized from resolved static call paths."),
        ("architectural_capabilities.json", "Deterministic capabilities inferred from independent repository evidence."),
        ("architectural_workflows.json", "Deterministic domain workflows synthesized from multiple capabilities and repository evidence."),
        ("architectural_findings.json", "Evidence-backed architectural findings and structured reasoning chains."),
        ("onboarding_narrative.json", "Ranked onboarding recommendations and deterministic learning path."),
        ("onboarding_experience.json", "Human-facing onboarding overview, concepts, and learning path."),
        ("repository_overview.json", "Structured repository purpose and primary workflow."),
        ("recommended_files.json", "Suggested files and reasons to read them."),
        ("ignore_for_now.json", "Detected areas to defer until needed."),
    ):
        registry.register(Artifact(
            name=name,
            type=ArtifactType.JSON,
            path=str(out / name),
            description=description,
        ))
    registry.register(Artifact(
        name="repository_overview.md", type=ArtifactType.MARKDOWN,
        path=str(out / "repository_overview.md"),
        description="Human-facing repository overview and starting recommendations.",
    ))
    registry.register(Artifact(
        name="business_domains.md",
        type=ArtifactType.MARKDOWN,
        path=str(out / "business_domains.md"),
        description="Repository domains or technical concepts and their supporting evidence.",
    ))
    registry.register(Artifact(
        name="business_capabilities.md",
        type=ArtifactType.MARKDOWN,
        path=str(out / "business_capabilities.md"),
        description="Inferred business or technical capabilities and supporting evidence.",
    ))
    registry.register(Artifact(
        name="onboarding_priorities.md",
        type=ArtifactType.MARKDOWN,
        path=str(out / "onboarding_priorities.md"),
        description="Suggested onboarding priorities and learning sequence.",
    ))
    registry.register(Artifact(
        name="domain_map.json",
        type=ArtifactType.JSON,
        path=str(out / "domain_map.json"),
        description="Machine-readable domains, capabilities, integrations, and priorities.",
    ))
    for name, path, description in (
        (
            "executive_summary.md",
            (out / "executive_summary.md"),
            "Concise repository overview and recommended initial focus.",
        ),
        (
            "critical_modules.md",
            (out / "critical_modules.md"),
            "Suggested starting areas, with their roles and supporting evidence.",
        ),
        (
            "first_week_onboarding.md",
            (out / "first_week_onboarding.md"),
            "Five-day onboarding plan tailored to the repository.",
        ),
        (
            "business_insights.md",
            (out / "business_insights.md"),
            "Repository insights and evidence-based onboarding recommendations.",
        ),
        (
            "business_story.md",
            (out / "business_story.md"),
            "Narrative explanation of the repository's purpose, concepts, and priorities.",
        ),
        (
            "critical_workflows.md",
            (out / "critical_workflows.md"),
            "Guidance on important workflows or technical execution and integration.",
        ),
        (
            "first_week_story.md",
            (out / "first_week_story.md"),
            "Narrative five-day learning sequence based on repository evidence.",
        ),
        (
            "repository_story.md",
            (out / "repository_story.md"),
            "Repository-specific narrative and architectural overview.",
        ),
        (
            "call_flow_report.md",
            (out / "call_flow_report.md"),
            "Human-readable narratives for resolved static execution paths.",
        ),
        (
            "business_risk_story.md",
            (out / "business_risk_story.md"),
            "Inferred business sensitivities or technical change considerations.",
        ),
        (
            "first_day_briefing.md",
            (out / "first_day_briefing.md"),
            "Concise first-day introduction and suggested learning order.",
        ),
    ):
        registry.register(Artifact(
            name=name,
            type=ArtifactType.MARKDOWN,
            path=str(path),
            description=description,
        ))
    mermaid_type = getattr(ArtifactType, "MERMAID", "mermaid")
    diagram_descriptions = {
        "system_overview.mmd": "High-level diagram of inferred component relationships.",
        "execution_flow.mmd": "Diagram of the inferred conceptual execution flow.",
        "subsystem_map.mmd": "Diagram of components grouped by architectural boundary.",
        "module_graph.mmd": "Optional diagram focused on the selected module or area.",
    }
    for name, diagram_path in diagram_paths.items():
        registry.register(Artifact(
            name=name, type=mermaid_type, path=str(diagram_path),
            description=diagram_descriptions.get(name, "Mermaid visualization generated from the architecture model."),
        ))
    registry.register(Artifact(
        name="dashboard.html",
        type=getattr(ArtifactType, "HTML", "html"),
        path=str(out / "dashboard.html"),
        description="Standalone onboarding dashboard with embedded model artifacts.",
    ))
    registry.register(Artifact(
        name="knowledge_hub.json", type=ArtifactType.JSON, path=str(out / "knowledge_hub.json"),
        description="Aggregated structured onboarding knowledge.",
    ))
    registry.register(Artifact(
        name="knowledge_hub.html", type=getattr(ArtifactType, "HTML", "html"),
        path=str(out / "knowledge_hub.html"),
        description="Portable Knowledge Hub for repository onboarding.",
    ))

    _register_manifest(registry, out, write_manifest=write_manifest)
    return registry


def register_minimal_artifacts(
    out: Path, *, write_manifest: bool = True
) -> ArtifactRegistry:
    registry = ArtifactRegistry()
    for name, artifact_type, description in (
        ("summary.md", ArtifactType.MARKDOWN, "Repository overview in Markdown."),
        (
            "architecture_map.json",
            ArtifactType.JSON,
            "Machine-readable architecture components and relationships.",
        ),
        (
            "domain_map.json",
            ArtifactType.JSON,
            "Machine-readable domains, capabilities, integrations, and priorities.",
        ),
        (
            "knowledge_hub.json",
            ArtifactType.JSON,
            "Aggregated structured onboarding knowledge.",
        ),
        (
            "knowledge_hub.html",
            getattr(ArtifactType, "HTML", "html"),
            "Portable Knowledge Hub for repository onboarding.",
        ),
    ):
        registry.register(Artifact(
            name=name,
            type=artifact_type,
            path=str(out / name),
            description=description,
        ))
    _register_manifest(registry, out, write_manifest=write_manifest)
    return registry


def declared_artifact_names() -> list[str]:
    """Return all registered output names, including the optional module graph."""
    out = Path(".")
    diagrams = (
        "system_overview.mmd",
        "execution_flow.mmd",
        "subsystem_map.mmd",
        "module_graph.mmd",
    )
    registry = register_artifacts(
        out,
        {name: out / name for name in diagrams},
        write_manifest=False,
    )
    return [artifact.name for artifact in registry.list_artifacts()]


def minimal_artifact_names() -> list[str]:
    """Return the output names written by minimal mode."""
    registry = register_minimal_artifacts(Path("."), write_manifest=False)
    return [artifact.name for artifact in registry.list_artifacts()]


def _register_manifest(
    registry: ArtifactRegistry, out: Path, *, write_manifest: bool
) -> None:
    manifest_path = out / "manifest.json"
    if write_manifest:
        registry.export_manifest(manifest_path)
    registry.register(Artifact(
        name="manifest.json", type=ArtifactType.JSON, path=str(manifest_path),
        description="Artifact manifest generated by ArtifactRegistry.",
    ))
    if write_manifest:
        registry.export_manifest(manifest_path)
