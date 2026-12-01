"""Deterministic onboarding candidates and recommendations."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class OnboardingCandidate:
    type: str
    name: str
    confidence: float = 0.0
    evidence: list[dict[str, str]] = field(default_factory=list)
    related: list[str] = field(default_factory=list)
    centrality: float = 0.0
    entry_point: bool = False


@dataclass
class RankedInsight:
    type: str
    name: str
    score: float
    justification: str
    evidence: list[dict[str, str]] = field(default_factory=list)


@dataclass
class LearningStage:
    order: int
    title: str
    description: str
    related_items: list[RankedInsight] = field(default_factory=list)


@dataclass
class OnboardingNarrative:
    title: str
    summary: str
    start_here: list[RankedInsight]
    critical_components: list[RankedInsight]
    priority_workflows: list[RankedInsight]
    priority_capabilities: list[RankedInsight]
    priority_findings: list[RankedInsight]
    learning_path: list[LearningStage]
