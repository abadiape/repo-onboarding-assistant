"""Orchestration for Knowledge Hub HTML sections."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from artifacts.hub_sections.api import (
    prepare_module_and_api_navigation,
    render_api_inventory,
)
from artifacts.hub_sections.architecture import (
    prepare_architecture_insight_metadata,
    prepare_architecture_navigation,
    prepare_architectural_flows,
    prepare_dependency_sections,
    prepare_layer_component_sections,
    prepare_relationship_artifact,
    render_architecture_base_sections,
    render_architecture_cards,
    render_architectural_insight_sections,
    render_visualizations,
)
from artifacts.hub_sections.artifacts import render_week_and_artifacts
from artifacts.hub_sections.business import (
    build_business_cards,
    prepare_business_overview,
    prepare_classification,
    render_mode_overview,
)
from artifacts.hub_sections.capabilities import (
    prepare_workflow_sections,
    render_capabilities_workflows_section,
    render_capability_section,
    render_workflow_subsections,
)
from artifacts.hub_sections.frameworks import (
    render_framework_groups,
    render_framework_section,
)
from artifacts.hub_sections.learning_path import (
    prepare_learning_guidance,
    render_learning_path_section,
)
from artifacts.hub_sections.overview import (
    render_readme_feature_claims,
    render_repository_guide,
)
from artifacts.hub_sections.relationships import render_symbol_relationship_section
from artifacts.hub_sections.template import render_hub_template


def render_hub_html(hub: dict[str, Any]) -> str:
    state = SimpleNamespace(hub=hub)
    render_repository_guide(state)
    render_readme_feature_claims(state)
    render_capability_section(state)
    prepare_learning_guidance(state)
    render_learning_path_section(state)
    prepare_workflow_sections(state)
    render_workflow_subsections(state)
    render_capabilities_workflows_section(state)
    prepare_business_overview(state)
    build_business_cards(state)
    render_week_and_artifacts(state)
    prepare_classification(state)
    render_mode_overview(state)
    prepare_module_and_api_navigation(state)
    render_api_inventory(state)
    render_architecture_base_sections(state)
    prepare_architectural_flows(state)
    render_architecture_cards(state)
    prepare_dependency_sections(state)
    prepare_architecture_insight_metadata(state)
    render_architectural_insight_sections(state)
    prepare_layer_component_sections(state)
    prepare_relationship_artifact(state)
    render_symbol_relationship_section(state)
    render_framework_groups(state)
    render_framework_section(state)
    prepare_architecture_navigation(state)
    render_visualizations(state)
    return render_hub_template(state)
