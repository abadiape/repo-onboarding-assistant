"""Knowledge Hub HTML template assembly."""

# ruff: noqa: F403, F405
from __future__ import annotations

from typing import Any

from artifacts.hub_sections._shared import *


def render_hub_template(state: Any) -> str:
    state.template = Template(
        (Path(__file__).parent.parent / "knowledge_hub_template.html").read_text(
            encoding="utf-8"
        )
    )
    return state.template.substitute(
        title=_e(state.overview["repository_name"]),
        notice=state.notice,
        overview_cards=state.overview_cards,
        overview_section=state.overview_section,
        capabilities_workflows_section=state.capabilities_workflows_section,
        learning_path_section=state.learning_path_section,
        overview_extra=state.overview_extra,
        business_nav=state.business_nav,
        business_section=state.business_section,
        modules_nav=state.modules_nav,
        modules_section=state.modules_section,
        visual_nav=state.visual_nav,
        visual_section=state.visual_section,
        api_nav=state.api_nav,
        api_section=state.api_section,
        defer_section=f"""<div class="card defer"><h3>Defer initially</h3><p>{_e(state.overview["defer_guidance"])}</p><details><summary>Detected lower-priority paths</summary>{_list(state.overview["defer"][:8], "")}</details></div>"""
        if state.overview["defer"]
        else "",
        architecture_description=_e(
            state.architecture["description"]
            or "No architecture overview was inferred."
        ),
        architecture_guide=state.architecture_guide,
        architecture_observations='<div class="block" id="arch-observations"><h2>Repository-specific evidence</h2><p class="notice">Path and name matches suggest investigation points, not verified responsibilities.</p>'
        + _architecture_observations(
            state.architecture.get("observations", []),
            state.architecture.get("observation_entry_points", []),
        )
        + "</div>"
        if state.architecture.get("observations")
        else "",
        framework_nav=state.framework_nav,
        framework_section=state.framework_section,
        technologies=_e(
            ", ".join(
                state.architecture["languages"] + state.architecture["frameworks"]
            )
            or "Not detected"
        ),
        architectural_insights_section=state.architectural_insights_section,
        layers_section=state.layers_section,
        components_section=state.components_section,
        flow_section=state.flow_section,
        symbol_relationships_section=state.symbol_relationships_section,
        week=state.week,
        artifacts=state.artifacts,
        week_notice="Follow these suggested steps at your own pace; small repositories may need less than a week."
        if state.technical
        else "Build understanding one step at a time. Treat these days as a suggested sequence, and check assumptions with your team as you go.",
    )
