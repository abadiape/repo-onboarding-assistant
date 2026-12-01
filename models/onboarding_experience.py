"""Human-facing onboarding guidance."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RepositoryOverview:
    summary: str
    purpose: str
    primary_workflow: str
    primary_capability: str


@dataclass
class Recommendation:
    title: str
    explanation: str


@dataclass
class StartHereGuide:
    recommendations: list[Recommendation]
    rationale: str


@dataclass
class CoreConcept:
    name: str
    explanation: str
    importance: str


@dataclass
class LearningStep:
    title: str
    objective: str
    recommended_files: list[str]
    expected_outcome: str


@dataclass
class RecommendedFile:
    path: str
    reason: str
    priority: str


@dataclass
class DeferredArea:
    path: str
    reason: str


@dataclass
class OnboardingExperience:
    repository_overview: RepositoryOverview
    start_here: StartHereGuide
    core_concepts: list[CoreConcept]
    learning_path: list[LearningStep]
    recommended_files: list[RecommendedFile]
    ignore_for_now: list[DeferredArea]
    important_findings: list[Recommendation]
