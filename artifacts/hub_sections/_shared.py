"""Shared rendering names for the Knowledge Hub section modules."""

from __future__ import annotations

import re
from pathlib import Path
from string import Template
from typing import Any
from urllib.parse import quote

from analyzers.constants import TOP_K, TOP_K_MEDIUM, TOP_K_WIDE
from analyzers.route_facts import is_route_entry
from artifacts.escaping import inline_code
from artifacts.hub_data import format_evidence_scope
from artifacts.labels import framework_label
from artifacts.knowledge_hub import (
    _RELATIONSHIP_DISPLAY_LIMIT,
    _api_parameters,
    _architecture_layer_card,
    _architecture_learning_step,
    _architecture_observations,
    _artifact_size_cell,
    _confidence_badge,
    _diagram,
    _distinct_representative_flows,
    _e,
    _entry_route,
    _evidence_summary,
    _example_locations,
    _execution_flow_cards,
    _framework_relationship_groups,
    _large_artifact_warning,
    _list,
    _relationship_limit_notice,
    _representative_path,
    _source_location_list,
)
from models.repository_archetype import RepositoryArchetype

__all__ = [
    "Any",
    "Path",
    "RepositoryArchetype",
    "TOP_K",
    "TOP_K_MEDIUM",
    "TOP_K_WIDE",
    "Template",
    "_RELATIONSHIP_DISPLAY_LIMIT",
    "_api_parameters",
    "_architecture_layer_card",
    "_architecture_learning_step",
    "_architecture_observations",
    "_artifact_size_cell",
    "_confidence_badge",
    "_diagram",
    "_distinct_representative_flows",
    "_e",
    "_entry_route",
    "_evidence_summary",
    "_example_locations",
    "_execution_flow_cards",
    "_framework_relationship_groups",
    "_large_artifact_warning",
    "_list",
    "_relationship_limit_notice",
    "_representative_path",
    "_source_location_list",
    "format_evidence_scope",
    "framework_label",
    "inline_code",
    "is_route_entry",
    "quote",
    "re",
]
