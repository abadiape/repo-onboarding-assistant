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
from pathlib import Path
from typing import Any, NamedTuple

from analyzers.constants import TOP_K, TOP_K_SMALL
from analyzers.architecture_analyzer import (
    extract_architecture,
)
from analyzers.architectural_insights import (
    ArchitecturalInsights,
    analyze_architectural_insights,
)
from analyzers.business_insights import analyze_business_insights
from analyzers.call_graph import CallGraphAnalysis, CallGraphIndex
from analyzers.domain_discovery import (
    analyze_domains,
    domain_learning_steps,
)
from analyzers.narrative_generation import generate_business_narrative
from analyzers.onboarding_analyzer import (
    OnboardingInsights,
    analyze_inventory,
)
from analyzers.repository_archetype import analyze_repository_archetype
from analyzers.repository_scan import scan_repository
from analyzers.scan_io import DEFAULT_CACHE_MB
from artifacts.redaction import redact_artifact_content, redact_payload
from artifacts.knowledge_hub import render_knowledge_hub_html
from skills.renderers import Analysis, RENDERERS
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
from skills.artifact_registry import SKILL_NAME, SKILL_VERSION
from skills.artifact_registry import (
    SkillResult as SkillResult,
)
from skills.artifact_registry import (
    register_artifacts,
)
from skills.artifact_registry import (
    register_minimal_artifacts,
)
from skills.schema_validation import validate_json_artifact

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


def scan_phase(
    repo_path: str | Path, *, max_cache_mb: int = DEFAULT_CACHE_MB
) -> RepositoryModel:
    """Scan the repository into its normalized model."""
    if max_cache_mb < 0:
        raise ValueError("max_cache_mb must be non-negative")
    return scan_repository(
        repo_path, max_cache_bytes=max_cache_mb * 1024 * 1024
    )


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
    narrative = generate_business_narrative(
        analysis.architecture,
        analysis.domains,
        analysis.business_insights,
        analysis.archetype,
        model,
    )
    context = Analysis(analysis, narrative, module_graph)
    rendered: dict[str, Any] = {}
    for renderer in RENDERERS.values():
        rendered.update(renderer(model, context))
    return rendered


def _prepare_artifact_content(name: str, content: Any) -> tuple[Any, int]:
    content, redactions = redact_artifact_content(name, content)
    validate_json_artifact(name, content)
    return content, redactions


def _write_raw_artifact(path: Path, content: Any) -> None:
    text = content if isinstance(content, str) else (
        json.dumps(content, ensure_ascii=False, indent=2) + "\n"
    )
    path.write_text(text, encoding="utf-8")


def _add_manifest_redactions(path: Path, redactions: int) -> None:
    original = path.read_text(encoding="utf-8")
    manifest = json.loads(original)
    manifest, replacements = redact_payload(manifest)
    manifest["generator"] = SKILL_NAME
    manifest["skill_version"] = SKILL_VERSION
    manifest["redactions"] = redactions + replacements
    if replacements:
        path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return
    trimmed = original.rstrip()
    if not trimmed.endswith("}"):
        raise ValueError(f"Invalid manifest object in {path}")
    path.write_text(
        trimmed[:-1].rstrip()
        + ',\n  "generator": '
        + json.dumps(SKILL_NAME)
        + ',\n  "skill_version": '
        + json.dumps(SKILL_VERSION)
        + ',\n  "redactions": '
        + str(redactions)
        + "\n}\n",
        encoding="utf-8",
    )


def write_phase(
    out: Path, rendered: dict[str, Any], *, minimal: bool = False
) -> ArtifactRegistry:
    """Write rendered artifacts to out and return the artifact registry."""
    out.mkdir(parents=True, exist_ok=True)
    stale_names: set[str] = set()
    if minimal:
        minimal_names = {
            "summary.md",
            "architecture_map.json",
            "domain_map.json",
            "knowledge_hub.json",
        }
        stale_names = (set(rendered) | {"module_graph.mmd"}) - minimal_names
        rendered = {
            name: rendered[name]
            for name in minimal_names
            if name in rendered
        }
    redactions = 0
    hub, found = _prepare_artifact_content(
        "knowledge_hub.json", rendered["knowledge_hub.json"]
    )
    redactions += found
    if minimal:
        hub["artifacts"] = [
            "summary.md",
            "architecture_map.json",
            "domain_map.json",
            "knowledge_hub.json",
        ]
        validate_json_artifact("knowledge_hub.json", hub)
    prepared: dict[str, Any] = {}
    for name, content in rendered.items():
        if name in {"knowledge_hub.json", "knowledge_hub.html", "manifest.json"}:
            continue
        prepared[name], found = _prepare_artifact_content(name, content)
        redactions += found

    for name in stale_names:
        stale_path = out / name
        if stale_path.is_file() or stale_path.is_symlink():
            stale_path.unlink()
    diagram_paths: dict[str, Path] = {}
    for name, content in prepared.items():
        _write_raw_artifact(out / name, content)
        if name.endswith(".mmd"):
            diagram_paths[name] = out / name
    registry = (
        register_minimal_artifacts(out)
        if minimal
        else register_artifacts(out, diagram_paths)
    )
    hub["artifact_descriptions"] = {
        artifact.name: artifact.description for artifact in registry.list_artifacts()
    }
    hub["artifact_sizes"] = {
        name: (out / name).stat().st_size
        for name in hub["artifacts"] if name != "knowledge_hub.json"
    }
    knowledge_hub_path = out / "knowledge_hub.json"
    hub, found = _prepare_artifact_content("knowledge_hub.json", hub)
    redactions += found
    _write_raw_artifact(knowledge_hub_path, hub)
    # Its own size is known only after the JSON snapshot is written.
    hub["artifact_sizes"]["knowledge_hub.json"] = knowledge_hub_path.stat().st_size
    hub_html, html_redactions = redact_artifact_content(
        "knowledge_hub.html", render_knowledge_hub_html(hub)
    )
    redactions += html_redactions
    _add_manifest_redactions(out / "manifest.json", redactions)
    hub["artifact_sizes"]["manifest.json"] = (out / "manifest.json").stat().st_size

    hub["artifact_sizes"].pop("knowledge_hub.json")
    _write_raw_artifact(knowledge_hub_path, hub)
    hub["artifact_sizes"]["knowledge_hub.json"] = knowledge_hub_path.stat().st_size
    final_hub_html, final_redactions = redact_artifact_content(
        "knowledge_hub.html", render_knowledge_hub_html(hub)
    )
    if final_redactions != html_redactions:
        raise RuntimeError("Knowledge Hub redactions changed after size finalization")
    _write_raw_artifact(out / "knowledge_hub.html", final_hub_html)
    return registry


def _resolve_output_dir(output_dir: str | Path, *, allow_outside: bool) -> Path:
    out = Path(output_dir)
    try:
        resolved_out = out.resolve()
        working_directory = Path.cwd().resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"Could not resolve output directory {out}: {exc}") from exc
    if not allow_outside:
        try:
            resolved_out.relative_to(working_directory)
        except ValueError as exc:
            raise ValueError(
                f"Output directory resolves outside the current working directory "
                f"({working_directory}); pass --allow-outside to permit it: "
                f"{resolved_out}"
            ) from exc
    return out


def run_onboarding(
    repo_path: str | Path,
    output_dir: str | Path = "outputs",
    *,
    module_graph: str | None = None,
    minimal: bool = False,
    max_cache_mb: int = DEFAULT_CACHE_MB,
    allow_outside: bool = False,
) -> SkillResult:
    """Run the full onboarding skill and return a harness SkillResult."""
    out = _resolve_output_dir(output_dir, allow_outside=allow_outside)
    out.mkdir(parents=True, exist_ok=True)

    model = scan_phase(repo_path, max_cache_mb=max_cache_mb)
    analysis = analyze_phase(model)
    rendered = render_phase(model, analysis, module_graph=module_graph)
    registry = write_phase(out, rendered, minimal=minimal)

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
    parser.add_argument("--minimal", action="store_true",
                        help="Write only summary, architecture/domain maps, and Knowledge Hub files")
    parser.add_argument("--max-cache-mb", type=int, default=DEFAULT_CACHE_MB,
                        help=f"Maximum scan text cache size in MiB (default: {DEFAULT_CACHE_MB})")
    parser.add_argument("--allow-outside", action="store_true",
                        help="Allow output directories outside the current working directory")
    verbosity = parser.add_mutually_exclusive_group()
    verbosity.add_argument("-q", "--quiet", action="store_true",
                           help="Suppress progress output; only errors are shown")
    verbosity.add_argument("-v", "--verbose", action="store_true",
                           help="Also show debug diagnostics on stderr")
    args = parser.parse_args(argv)
    if args.max_cache_mb < 0:
        parser.error("--max-cache-mb must be non-negative")
    configure_logging(quiet=args.quiet, verbose=args.verbose)

    try:
        run_onboarding(
            args.repository,
            args.output_dir,
            module_graph=args.module_graph,
            minimal=args.minimal,
            max_cache_mb=args.max_cache_mb,
            allow_outside=args.allow_outside,
        )
    except (FileNotFoundError, NotADirectoryError, ValueError) as exc:
        logger.error("Error: %s", exc)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
