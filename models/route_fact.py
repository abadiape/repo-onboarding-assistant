"""Canonical facts observed in a framework route relationship."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RouteFact:
    framework: str
    route_path: str | None
    http_methods: tuple[str, ...]
    handler_name: str
    source_file: str
    confidence: float
    direct_observation: bool
    route_type: str
