"""Framework-independent models for inferred architectural capabilities."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class CapabilityEvidence:
    type: str
    source: str
    contribution: float
    confidence: float
    reason: str


@dataclass
class ArchitecturalCapability:
    id: str
    name: str
    description: str
    confidence: float
    evidence_score: float
    source_modules: list[str] = field(default_factory=list)
    source_symbols: list[str] = field(default_factory=list)
    source_artifacts: list[str] = field(default_factory=list)
    source_flows: list[str] = field(default_factory=list)
    inferred_from: list[str] = field(default_factory=list)
    evidence: list[CapabilityEvidence] = field(default_factory=list)
