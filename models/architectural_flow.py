"""Framework-independent models for synthesized execution-flow families."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class FlowFamily:
    id: str
    name: str
    common_prefix: list[str]
    representative_path: list[str]
    member_paths: list[dict[str, Any]]
    unique_suffixes: list[list[str]]
    path_count: int
    confidence: float


@dataclass
class ArchitecturalFlow:
    title: str
    purpose: str
    representative_path: list[str]
    activities: list[str]
    evidence_paths: list[dict[str, Any]]
    flow_family_id: str
    family_size: int
    common_prefix: list[str]
    unique_suffixes: list[list[str]]
    confidence: float
