"""Rank existing architectural evidence for a new contributor."""
from __future__ import annotations

from collections import Counter
from pathlib import PurePosixPath
from typing import Any

from analyzers.constants import TOP_K_MEDIUM
from analyzers.repository_relevance import classify_path
from models.onboarding_narrative import (
    LearningStage, OnboardingCandidate, OnboardingNarrative, RankedInsight,
)


def _records(items: list[dict[str, Any]], name_key: str) -> list[dict[str, str]]:
    records = {
        (str(item.get("type", "")), str(item.get(name_key, "")))
        for item in items if item.get("type") and item.get(name_key)
    }
    return [{"type": kind, "name": name} for kind, name in sorted(records)]


def build_candidate_inventory(
    findings: list[dict[str, Any]],
    workflows: list[dict[str, Any]],
    capabilities: list[dict[str, Any]],
    flows: list[dict[str, Any]],
    entry_points: list[dict[str, Any]],
    hotspots: list[dict[str, Any]],
    artifacts: list[str],
) -> list[OnboardingCandidate]:
    """Normalize eligible inputs without assigning onboarding scores."""
    inventory = []
    for kind, items, name_key, evidence_key, evidence_name in (
        ("finding", findings, "title", "evidence_sources", "name"),
        ("workflow", workflows, "name", "evidence", "source"),
        ("capability", capabilities, "name", "evidence", "source"),
    ):
        for item in items:
            related = sorted(set(
                item.get("capabilities", []) + item.get("related_capabilities", [])
                + item.get("related_workflows", []) + item.get("source_flows", [])
                + item.get("source_artifacts", [])
            ))
            inventory.append(OnboardingCandidate(
                type=kind, name=item[name_key], confidence=item.get("confidence", 0.0),
                evidence=_records(item.get(evidence_key, []), evidence_name)
                + [{"type": "module", "name": path} for path in sorted(set(item.get("source_modules", [])))],
                related=related,
            ))
    for item in flows:
        inventory.append(OnboardingCandidate(
            type="flow", name=item["title"], confidence=item.get("confidence", 0.0),
            evidence=[{"type": "flow_path", "name": " -> ".join(item.get("representative_path", []))}]
            if item.get("representative_path") else [],
            related=sorted(set(item.get("representative_path", []))),
        ))
    for item in entry_points:
        name = item.get("file", "")
        if name:
            inventory.append(OnboardingCandidate(
                type="entry_point", name=name, entry_point=True,
                evidence=[{"type": "entry_point", "name": item.get("symbol", name)}],
            ))
    for item in hotspots:
        name = item.get("file", "")
        if name:
            inventory.append(OnboardingCandidate(
                type="component" if item.get("kind") == "architectural_component" else "hotspot",
                name=name, centrality=float(item.get("centrality_approximation", 0))
                + float(item.get("significance", 0)),
                evidence=[{"type": item.get("kind", "hotspot"), "name": item.get("symbol", name)}],
            ))
    inventory.extend(
        OnboardingCandidate(type="artifact", name=name, evidence=[{"type": "artifact", "name": name}])
        for name in sorted(set(artifacts))
    )
    return sorted(inventory, key=lambda item: (item.type, item.name, str(item.evidence)))


def _phase(name: str) -> int:
    text = name.casefold()
    if any(word in text for word in ("generation", "generating", "report", "output", "artifact", "publishing")):
        return 2
    if any(word in text for word in ("dependency", "graph", "relationship", "resolution", "hotspot", "architecture analysis", "architectural analysis", "static code")):
        return 1
    return 0


def rank_candidates(inventory: list[OnboardingCandidate]) -> list[RankedInsight]:
    """Score breadth, confidence, cross-references, and foundational relevance."""
    references = Counter(
        name for item in inventory if item.type in {"workflow", "finding"} for name in set(item.related)
    )
    ranked = []
    for item in inventory:
        breadth = min(len({record["type"] for record in item.evidence}) / 4, 1)
        coverage = min((len(item.related) + references[item.name]) / 6, 1)
        foundational = (1.0, 0.35, 0.5)[_phase(item.name)]
        if item.type not in {"workflow", "capability", "finding"}:
            foundational = 0.0
        centrality = min(item.centrality / 30, 1)
        score = round(
            0.22 * foundational + 0.15 * min(max(item.confidence, 0), 1)
            + 0.13 * breadth + 0.15 * coverage + 0.05 * centrality
            + 0.30 * item.entry_point, 3,
        )
        justification = (
            f"Foundational relevance {foundational:.2f}; confidence {item.confidence:.2f}; "
            f"evidence breadth {breadth:.2f}; linked coverage {coverage:.2f}; "
            f"static centrality {centrality:.2f}; entry point {'yes' if item.entry_point else 'no'}."
        )
        ranked.append(RankedInsight(item.type, item.name, score, justification, item.evidence))
    return sorted(ranked, key=lambda item: (-item.score, item.type, item.name))


def _component_candidates(inventory: list[OnboardingCandidate]) -> list[OnboardingCandidate]:
    """Combine file-level signals without recommending test or generated paths."""
    grouped: dict[str, OnboardingCandidate] = {}

    def file_candidate(path: str) -> OnboardingCandidate | None:
        normalized = PurePosixPath(path.replace("\\", "/"))
        if (
            not path or normalized.is_absolute() or ".." in normalized.parts
            or not normalized.suffix or classify_path(path)[1] != "application"
            or normalized.name.startswith("test_") or normalized.stem.endswith("_test")
        ):
            return None
        return grouped.setdefault(path, OnboardingCandidate(type="component", name=path))

    for item in inventory:
        if item.type in {"entry_point", "component", "hotspot"}:
            target = file_candidate(item.name)
            if target:
                target.entry_point |= item.entry_point
                target.centrality = max(target.centrality, item.centrality)
                target.evidence.extend(item.evidence)
        if item.type in {"workflow", "capability"}:
            for path in {record["name"] for record in item.evidence if record["type"] == "module"}:
                target = file_candidate(path)
                if target:
                    target.related.append(item.name)
                    target.evidence.append({"type": item.type, "name": item.name})
    for item in grouped.values():
        item.related = sorted(set(item.related))
        item.evidence = _records(item.evidence, "name")
    return list(grouped.values())


def generate_onboarding_narrative(
    repository_name: str, purpose: str, inventory: list[OnboardingCandidate],
) -> OnboardingNarrative:
    ranked = rank_candidates(inventory)
    by_type = {
        kind: [item for item in ranked if item.type == kind]
        for kind in ("workflow", "capability", "finding", "flow", "entry_point", "artifact")
    }
    components = rank_candidates(_component_candidates(inventory))[:TOP_K_MEDIUM]
    # Present different kinds of evidence before filling the remaining slots by score.
    starts: list[RankedInsight] = []
    for kind in ("workflow", "capability", "finding"):
        existing_names = {item.name.casefold() for item in starts}
        choice = next((item for item in by_type[kind] if item.name.casefold() not in existing_names), None)
        if choice:
            starts.append(choice)
    if not starts:
        fallback = sorted(
            by_type["flow"] + by_type["entry_point"],
            key=lambda item: (-item.score, item.type, item.name),
        )
        for item in fallback:
            if item.name not in {start.name for start in starts}:
                starts.append(item)
            if len(starts) == 3:
                break
    stages: list[LearningStage] = []
    stage_templates = (
        ("Understand the repository", "Start with the broad purpose and foundational concepts."),
        ("Explore the architecture", "Follow the relationships and analysis behind the system."),
        ("Explore outputs and knowledge", "See how the system produces or exposes its results."),
    )
    learning_items = sorted(
        by_type["workflow"] + by_type["capability"],
        key=lambda item: (-item.score, item.type, item.name),
    )
    if not learning_items:
        learning_items = starts
    for phase, (title, description) in enumerate(stage_templates):
        items = [item for item in learning_items if _phase(item.name) == phase]
        if items:
            stages.append(LearningStage(len(stages) + 1, title, description, items))
    return OnboardingNarrative(
        title=f"{repository_name} onboarding",
        summary=purpose.strip() or "No repository purpose was inferred from the available evidence.",
        start_here=starts, critical_components=components,
        priority_workflows=by_type["workflow"], priority_capabilities=by_type["capability"],
        priority_findings=by_type["finding"], learning_path=stages,
    )
