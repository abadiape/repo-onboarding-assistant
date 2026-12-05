"""Render architecture reports, maps, and diagrams."""
from __future__ import annotations

from typing import Any

from analyzers.architecture_analyzer import (
    render_architecture_map_json,
    render_architecture_summary_markdown,
    render_execution_flow_mermaid,
    render_module_graph_mermaid,
    render_subsystem_map_mermaid,
    render_system_overview_mermaid,
)
from analyzers.architectural_insights import render_call_flow_report
from artifacts.dashboard import render_dashboard_html
from models.models import RepositoryModel
from skills.renderers.types import Analysis, ArtifactPayload


def render_architecture(model: RepositoryModel, analysis: Analysis) -> ArtifactPayload:
    result = analysis.result
    architecture_summary = render_architecture_summary_markdown(result.architecture)
    diagrams = {
        "system_overview.mmd": render_system_overview_mermaid(result.architecture),
        "execution_flow.mmd": render_execution_flow_mermaid(result.architecture),
        "subsystem_map.mmd": render_subsystem_map_mermaid(result.architecture),
    }
    if analysis.module_graph is not None:
        diagrams["module_graph.mmd"] = render_module_graph_mermaid(
            result.architecture, analysis.module_graph
        )
    payload: dict[str, Any] = {
        "architecture_summary.md": architecture_summary,
        "architecture_map.json": render_architecture_map_json(result.architecture),
        "entry_points.json": {"entry_points": result.architectural_insights.entry_points},
        "architectural_hotspots.json": {
            "hotspots": result.architectural_insights.hotspots,
        },
        "execution_flows.json": {
            "flows": result.architectural_insights.execution_flows,
        },
        "call_flow_report.md": render_call_flow_report(
            result.architectural_insights, model.repository_name
        ),
        **diagrams,
        "dashboard.html": render_dashboard_html(
            model, result.insights, architecture_summary, diagrams,
            result.architecture, result.call_graph_analysis,
        ),
    }
    return payload
