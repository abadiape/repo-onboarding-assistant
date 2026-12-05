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
    RELATIONSHIP_DISPLAY_LIMIT as _RELATIONSHIP_DISPLAY_LIMIT,
    api_parameters as _api_parameters,
    architecture_layer_card as _architecture_layer_card,
    architecture_learning_step as _architecture_learning_step,
    architecture_observations as _architecture_observations,
    artifact_size_cell as _artifact_size_cell,
    confidence_badge as _confidence_badge,
    diagram as _diagram,
    distinct_representative_flows as _distinct_representative_flows,
    entry_route as _entry_route,
    escape_html as _e,
    evidence_summary as _evidence_summary,
    example_locations as _example_locations,
    execution_flow_cards as _execution_flow_cards,
    framework_relationship_groups as _framework_relationship_groups,
    html_list as _list,
    large_artifact_warning as _large_artifact_warning,
    relationship_limit_notice as _relationship_limit_notice,
    representative_path as _representative_path,
    source_location_list as _source_location_list,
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
