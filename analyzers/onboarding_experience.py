"""Translate synthesized repository knowledge into practical onboarding guidance."""
from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any

from analyzers.constants import TOKEN_PREFIX_CHARS, TOP_K, TOP_K_SMALL, TOP_K_WIDE
from analyzers.architectural_insights import ArchitecturalInsights
from analyzers.repository_relevance import classify_path
from analyzers.route_display import is_django_regex_route, readable_django_pattern
from analyzers.route_facts import is_route_entry
from analyzers.technical_onboarding import local_import_paths
from models.business_insights import BusinessInsights
from models.models import RepositoryModel
from models.onboarding_experience import (
    CoreConcept, DeferredArea, LearningStep, OnboardingExperience, Recommendation,
    RecommendedFile, RepositoryOverview, StartHereGuide,
)
from models.onboarding_narrative import OnboardingNarrative


def _safe_path(path: str) -> bool:
    parsed = PurePosixPath(path.replace("\\", "/"))
    return bool(path and not parsed.is_absolute() and ".." not in parsed.parts)


def _defer_reason(path: str) -> str:
    parts = PurePosixPath(path.lower()).parts
    name = parts[-1] if parts else ""
    if "fixture" in parts or "fixtures" in parts:
        return "Test fixtures are useful when investigating a specific test."
    if classify_path(path)[1] in {"generated", "vendor"} or "outputs" in parts:
        return "Generated or third-party material can be explored when needed."
    if "test" in parts or "tests" in parts or name.startswith("test_") or name.endswith("_test.py"):
        return "Tests are useful after you understand the main behavior."
    if "dashboard" in name or "visualization" in name:
        return "Presentation details can wait until you understand the underlying behavior."
    if "serializ" in name:
        return "Serialization details can wait until you need to change an output format."
    return ""


def _application_source(path: str) -> bool:
    parsed = PurePosixPath(path)
    parts = parsed.parts
    name = parsed.name.casefold()
    return (
        _safe_path(path) and not any(part.startswith(".") for part in parts)
        and not {part.casefold() for part in parts} & {"migrations", "__tests__"}
        and not name.startswith("test_") and not parsed.stem.casefold().endswith("_test")
        and ".test." not in name and ".spec." not in name and name != "conftest.py"
        and classify_path(path)[1] == "application" and not _defer_reason(path)
    )


def generate_onboarding_experience(
    model: RepositoryModel,
    purpose: str,
    narrative: OnboardingNarrative,
    workflows: list[dict[str, Any]],
    capabilities: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    *,
    architectural_insights: ArchitecturalInsights | None = None,
    business_insights: BusinessInsights | None = None,
) -> OnboardingExperience:
    """Build bounded, deterministic guidance; rankings are used only for selection."""
    paths = {item.path for item in model.files if _safe_path(item.path)}
    documents = sorted(
        (path for path in paths if PurePosixPath(path).name.lower() in {
            "readme", "readme.md", "readme.rst", "skill.md",
        } and not any(part.startswith(".") for part in PurePosixPath(path).parts)
         and not _defer_reason(path)),
        key=lambda path: (PurePosixPath(path).name.lower() == "skill.md", path.count("/"), path),
    )[:2]
    if documents and "/" not in documents[0]:
        documents = documents[:1]
    source_paths = {
        item.path for item in model.files
        if item.kind == "source" and _application_source(item.path)
    }
    workflow_by_name = {item["name"]: item for item in workflows}
    capability_by_name = {item["name"]: item for item in capabilities}
    finding_by_name = {item["title"]: item for item in findings}
    workflow = next((workflow_by_name[item.name] for item in narrative.priority_workflows
                     if item.name in workflow_by_name), None)
    ranked_capabilities = [capability_by_name[item.name] for item in narrative.priority_capabilities
                           if item.name in capability_by_name]
    # Keep the leading capability, then prefer broad synthesis and output concepts
    # over lower-level mechanisms when those capabilities were actually discovered.
    if ranked_capabilities:
        first, rest = ranked_capabilities[0], ranked_capabilities[1:]
        def concept_order(item: dict[str, Any]) -> int:
            name = item["name"].casefold()
            if "architectural analysis" in name:
                return 0
            if "knowledge generation" in name:
                return 1
            return 2
        ranked_capabilities = [first, *sorted(rest, key=concept_order)]
    summary = purpose.strip() or "The repository's purpose could not be inferred; ask a maintainer."
    readme = model.readme_summary.strip()
    overview = RepositoryOverview(
        summary=summary,
        purpose=readme if readme and "<" not in readme and "![" not in readme else summary,
        primary_workflow=workflow["name"] if workflow else "Not identified",
        primary_capability=ranked_capabilities[0]["name"] if ranked_capabilities else "Not identified",
    )
    files: list[RecommendedFile] = [
        RecommendedFile(path, "Introduces the repository and how to use it.", "High")
        for path in documents
    ]
    steps = [LearningStep(
        "Understand the repository purpose",
        ("Read the introduction and identify the problem the repository addresses."
         if documents else "Review the overview and confirm the purpose with a maintainer."),
        documents,
        "Explain what the repository does and why it is useful.",
    )]
    available = paths - set(documents)
    candidates = [
        item for item in narrative.critical_components
        if item.name in source_paths and _application_source(item.name)
    ]
    entry_paths = {item.name for item in narrative.start_here if item.type == "entry_point"}
    entry_paths.update(path for path in model.entry_points if path in available)
    entry_paths.update(item.name for item in candidates if any(
        evidence["type"] == "entry_point" for evidence in item.evidence
    ))
    entry_evidence: dict[str, Any] | None = None
    chosen_flow: dict[str, Any] | None = None
    if architectural_insights:
        entries = [
            item for item in architectural_insights.entry_points
            if item.get("file") in source_paths and item.get("symbol")
        ]
        flows = []
        for flow in architectural_insights.execution_flows:
            flow_entry = flow.get("entry_point", {})
            flow_steps = flow.get("steps", [])[:4]
            if (
                len(flow_steps) >= 2
                and all(step.get("file") in source_paths and step.get("symbol") for step in flow_steps)
                and any(item.get("symbol_id") == flow_entry.get("symbol_id")
                        and item.get("file") == flow_entry.get("file")
                        and item.get("symbol") == flow_entry.get("symbol")
                        for item in entries)
            ):
                flows.append(flow)
        chosen_flow = next(
            (flow for flow in flows if is_route_entry(flow["entry_point"])),
            flows[0] if flows else None,
        )
        if chosen_flow:
            entry_evidence = chosen_flow["entry_point"]
        elif entries:
            entry_evidence = next((item for item in entries if is_route_entry(item)), entries[0])
    entry = (
        entry_evidence["file"] if entry_evidence
        else next((item.name for item in candidates if item.name in entry_paths), None)
    )
    if entry:
        files.append(RecommendedFile(entry, "A detected entry point for following execution.", "High"))
        objective = "Trace how an invocation reaches the main work."
        if entry_evidence:
            methods = entry_evidence.get("http_methods", [])
            route = entry_evidence.get("route")
            label = "route declaration"
            note = ""
            if route and is_django_regex_route(entry_evidence):
                readable = readable_django_pattern(route)
                if readable is not None:
                    route = readable
                    label = "route pattern"
                    note = (" This simplified pattern omits matching constraints and parent prefixes;"
                            " square brackets indicate an optional segment.")
                else:
                    label = "route regular expression"
            declaration = " ".join(part for part in (", ".join(methods), str(route) if route else "") if part)
            objective = (
                (f"Inspect the static {label} `{declaration}`.{note} " if declaration else "")
                + f"Read `{entry_evidence['symbol']}` and investigate how it begins the work."
            )
        steps.append(LearningStep(
            "Follow an entry point", objective,
            [entry], "Understand how execution starts and where to explore next.",
        ))
    if chosen_flow:
        flow_steps = chosen_flow["steps"][:4]
        flow_files = list(dict.fromkeys(
            item["file"] for item in flow_steps if item["file"] != entry
        ))
        files.extend(RecommendedFile(path, "A source file in the representative static call path.", "High")
                     for path in flow_files)
        steps.append(LearningStep(
            "Trace a local call path",
            "Follow these resolved static calls: "
            + " → ".join(f"`{item['symbol']}`" for item in flow_steps)
            + ". This is not a runtime trace.",
            flow_files,
            "Explain how the entry point connects to local code and verify the behavior.",
        ))
    if entry:
        used_paths = {item.path for item in files}
        imports = [path for path in local_import_paths(model, entry, source_paths)
                   if path not in used_paths][:TOP_K_SMALL]
        if imports:
            files.extend(RecommendedFile(path, "A local import of the selected entry-point file.", "Medium")
                         for path in imports)
            steps.append(LearningStep(
                "Inspect local dependencies",
                "Review these local imports of the entry-point file and confirm their roles.",
                imports, "Identify supporting code used by the entry-point module.",
            ))
    if business_insights:
        domain_count = 0
        for domain in business_insights.domain_impacts:
            if domain_count >= 3:
                break
            used_paths = {item.path for item in files}
            location = next((path for path in domain.source_locations
                             if path in source_paths and path not in used_paths), None)
            if location:
                files.append(RecommendedFile(location, f"Path-name match for the {domain.name} domain.", "Medium"))
                steps.append(LearningStep(
                    f"Explore the {domain.name} domain",
                    f"{domain.rationale} This source path matched the domain by name; confirm its role.",
                    [location], f"Explain how the selected code relates to {domain.name}.",
                ))
                domain_count += 1
    concepts: list[CoreConcept] = []
    for capability in ranked_capabilities[:TOP_K]:
        name = capability["name"]
        description = capability.get("description", "").strip()
        concepts.append(CoreConcept(
            name, description or f"Explore how the repository supports {name.lower()}.",
            "A foundational capability to understand early." if not concepts
            else "Helps explain a significant part of the repository.",
        ))
        source_paths = set(capability.get("source_modules", []))
        candidate_order = {item.name: index for index, item in enumerate(candidates)}
        tokens = [word[:TOKEN_PREFIX_CHARS] for word in re.findall(r"[a-z]+", name.lower()) if len(word) >= 4]
        possible = [
            path for path in source_paths & available
            if path not in {item.path for item in files}
            and path in source_paths
            and PurePosixPath(path).name != "__init__.py"
        ]
        possible.sort(key=lambda path: (
            -sum(token in PurePosixPath(path).stem.lower() for token in tokens),
            candidate_order.get(path, len(candidates)), path,
        ))
        chosen = possible[0] if possible else None
        if chosen and len(steps) < 9:
            files.append(RecommendedFile(chosen, f"Explore the implementation of {name}.", "High" if len(files) < 3 else "Medium"))
            steps.append(LearningStep(
                f"Explore {name}", description or f"Understand {name.lower()}.", [chosen],
                f"Explain how {name.lower()} contributes to the repository.",
            ))
    if architectural_insights:
        dependencies = list(dict.fromkeys(
            architectural_insights.dependency_overview.get("data_stores", [])
            + architectural_insights.dependency_overview.get("external_dependencies", [])
        ))[:TOP_K]
        if dependencies:
            steps.append(LearningStep(
                "Review persistence and integrations",
                "Investigate the detected technology signals: " + ", ".join(dependencies)
                + ". Confirm their actual configuration and use.",
                [], "Identify the relevant persistence and integration boundaries.",
            ))
    if not concepts and workflow:
        concepts.append(CoreConcept(
            workflow["name"], workflow.get("description") or "Explore this workflow.",
            "A useful starting point for understanding the repository.",
        ))
    if len(steps) == 1 and not documents and not files:
        steps = []
    recommendations = []
    if workflow:
        recommendations.append(Recommendation(
            f"Explore {workflow['name']}",
            workflow.get("description") or "Follow this workflow to understand the main activities.",
        ))
    if documents:
        recommendations.append(Recommendation(f"Read {documents[0]}", "Start with the repository's own introduction."))
    if entry:
        recommendations.append(Recommendation(f"Follow {entry}", "Use this entry point to trace the main execution."))
    if ranked_capabilities:
        cap = ranked_capabilities[0]
        recommendations.append(Recommendation(
            f"Learn {cap['name']}", cap.get("description") or "Explore this core capability.",
        ))
    deferred: list[DeferredArea] = []
    for path in sorted(paths | {p for p in model.directories if _safe_path(p)}):
        reason = _defer_reason(path)
        if reason and not any(path.startswith(item.path + "/") for item in deferred):
            deferred.append(DeferredArea(path, reason))
    selected_findings = [
        Recommendation(item.name, finding_by_name[item.name].get("description", ""))
        for item in narrative.priority_findings[:TOP_K_SMALL] if item.name in finding_by_name
    ]
    return OnboardingExperience(
        overview,
        StartHereGuide(recommendations, "Begin with the purpose and main workflow before exploring supporting details."),
        concepts, steps, files, deferred[:TOP_K_WIDE], selected_findings,
    )


def render_repository_overview(experience: dict[str, Any]) -> str:
    overview = experience["repository_overview"]
    start = experience["start_here"]
    lines = [
        "# Repository Overview", "", overview["summary"], "", "## Purpose", "", overview["purpose"],
        "", "## Primary workflow", "", overview["primary_workflow"], "",
        "## Primary capability", "", overview["primary_capability"], "",
        "## Start here", "", start["rationale"], "",
    ]
    for recommendation in start["recommendations"]:
        lines.append(f'- **{recommendation["title"]}:** {recommendation["explanation"]}')
    return "\n".join(lines) + "\n"
