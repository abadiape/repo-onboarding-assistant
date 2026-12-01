"""Explainable evidence records and architectural findings."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class EvidenceSource:
    type: str
    name: str
    contribution: float
    confidence: float
    concept: str
    origins: list[str] = field(default_factory=list)


@dataclass
class ReasoningStep:
    action: str
    evidence: list[dict[str, str]] = field(default_factory=list)


@dataclass
class ReasoningChain:
    target: str
    supporting_evidence: list[dict[str, str]]
    reasoning_steps: list[ReasoningStep]
    confidence: float


@dataclass
class EvidenceLink:
    source: dict[str, str]
    target: dict[str, str]
    relation: str


@dataclass
class ArchitecturalFinding:
    id: str
    title: str
    description: str
    confidence: float
    evidence_score: float
    evidence_sources: list[EvidenceSource]
    related_capabilities: list[str]
    related_workflows: list[str]
    related_flows: list[str]
    reasoning_chain: ReasoningChain
    evidence_links: list[EvidenceLink] = field(default_factory=list)
