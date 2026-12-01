"""Framework-independent models for synthesized domain workflows."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class WorkflowEvidence:
    type: str
    source: str
    contribution: float
    confidence: float


@dataclass
class WorkflowStage:
    order: int
    title: str
    description: str
    contributing_capabilities: list[str] = field(default_factory=list)
    contributing_flows: list[str] = field(default_factory=list)


@dataclass
class DomainWorkflow:
    id: str
    name: str
    description: str
    confidence: float
    stages: list[WorkflowStage] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    source_flows: list[str] = field(default_factory=list)
    source_modules: list[str] = field(default_factory=list)
    source_artifacts: list[str] = field(default_factory=list)
    evidence_score: float = 0.0
    evidence: list[WorkflowEvidence] = field(default_factory=list)
