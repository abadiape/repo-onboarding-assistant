"""Knowledge Hub HTML section rendering."""

# ruff: noqa: F403, F405
from __future__ import annotations

from typing import Any

from artifacts.hub_sections._shared import *


def _render_module_and_flow_sections(state: Any) -> None:
    state.modules_section = (
        f'<section id="modules"><h2>{state.modules_title}</h2><p class="notice">{state.modules_notice}</p><div class="stack">{state.module_cards}</div></section>'
        if state.modules
        else ""
    )
    state.flow_section = (
        f"""<div class="block" id="arch-execution-flow"><h2>Execution Flow</h2><p class="notice">A conceptual path based on inferred relationships, not a runtime trace. Open the legend to inspect role definitions and evidence.</p>{_diagram(state.hub["visualizations"][1], 10, state.component_details)}</div>"""
        if state.hub["visualizations"][1]["edges"]
        else ""
    )


def _render_entry_point_cards(state: Any) -> None:
    state.entry_point_cards = "".join(
        (
            '<article class="card"><h3>'
            + _e(item["type"])
            + f"</h3><p><strong>Symbol:</strong> {_e(item['symbol'])}</p><p><strong>File:</strong> {_e(item['file'])}</p>"
            + _entry_route(item)
            + (
                f"<p><strong>Methods:</strong> {_e(', '.join(item['http_methods']))}</p>"
                if item.get("http_methods")
                else ""
            )
            + (
                f"<p><strong>Framework:</strong> {_e(item['framework'])}</p>"
                if item.get("framework")
                else ""
            )
            + "</article>"
            for item in state.architecture.get("entry_points", [])[:TOP_K_WIDE]
        )
    )


def _render_critical_component_cards(state: Any) -> None:
    state.critical_component_cards = "".join(
        (
            '<article class="card"><h3>'
            + _e(item["symbol"])
            + "</h3>"
            + (
                f"<p><strong>File:</strong> {_e(item['file'])}</p>"
                if item.get("file")
                else ""
            )
            + f"<p>{_e(item['reason'])}</p></article>"
            for item in state.architecture.get("critical_components", [])[:TOP_K_MEDIUM]
        )
    )


def _render_hotspot_cards(state: Any) -> None:
    state.hotspot_cards = "".join(
        (
            '<article class="card"><h3>'
            + _e(item["symbol"])
            + "</h3>"
            + (
                f"<p><strong>File:</strong> {_e(item['file'])}</p>"
                if item.get("file")
                else ""
            )
            + f"<p>{_e(item['reason'])}</p>"
            + f"<p><strong>Fan-in:</strong> {_e(item.get('fan_in', 0))}; <strong>Fan-out:</strong> {_e(item.get('fan_out', 0))}; <strong>Reachable:</strong> {_e(item.get('upstream_reachability', 0))} upstream, {_e(item.get('downstream_reachability', 0))} downstream.</p></article>"
            for item in state.architecture.get("architectural_hotspots", [])
            if item.get("kind") == "symbol"
        )
    )


def render_architecture_base_sections(state: Any) -> None:
    _render_module_and_flow_sections(state)
    _render_entry_point_cards(state)
    _render_critical_component_cards(state)
    _render_hotspot_cards(state)
    state.resolved_flow_cards = _execution_flow_cards(
        state.architecture.get("resolved_execution_flows", [])[:TOP_K_WIDE]
    )


def prepare_architectural_flows(state: Any) -> None:
    state.all_architectural_flows = state.architecture.get("architectural_flows", [])
    state.displayed_architectural_flows = _distinct_representative_flows(
        state.all_architectural_flows, match_details=True
    )
    state.architectural_flow_notice = ""
    if len(state.displayed_architectural_flows) < len(state.all_architectural_flows):
        state.architectural_flow_notice = (
            ' Similar summaries are omitted. Full flow-family evidence is in <a href="architectural_flows.json"><code>architectural_flows.json</code></a>.'
            + _large_artifact_warning("architectural_flows.json", state.artifact_sizes)
            if "architectural_flows.json" in state.hub.get("artifacts", [])
            else " Similar summaries are omitted; full flow-family evidence is not available in this report."
        )
    state.architectural_flow_cards = "".join(
        (
            f"""<article class="card"><h3>{_e(item["title"])}</h3><p>{_e(item["purpose"])}</p><p><strong>Activities:</strong> {_e(", ".join(item["activities"]) or "None identified")}</p><p><strong>Evidence:</strong> {_e(item["family_size"])} execution paths</p>"""
            + _representative_path(item["representative_path"], "Representative path")
            + "</article>"
            for item in state.displayed_architectural_flows
        )
    )


def render_capability_cards(state: Any) -> None:
    state.capability_cards = "".join(
        (
            f"""<article class="card"><h3>{_e(item["name"])}</h3><p>{_e(item["description"])}</p><p>{_confidence_badge(item["confidence"])}</p>"""
            + (
                "<p><strong>Evidence sources:</strong> "
                + _e(
                    ", ".join(
                        (
                            f"{record['type']}: {record['source']}"
                            for record in item.get("evidence", [])[:4]
                        )
                    )
                    or ", ".join(item.get("inferred_from", []))
                )
                + "</p>"
            )
            + (
                "<p><strong>Modules:</strong> "
                + _e(", ".join(item.get("source_modules", [])[:3]))
                + "</p>"
                if item.get("source_modules")
                else ""
            )
            + (
                "<p><strong>Related architectural flows:</strong> "
                + _e(", ".join(item.get("source_flows", [])[:3]))
                + "</p>"
                if item.get("source_flows")
                else ""
            )
            + "</article>"
            for item in state.architecture.get("architectural_capabilities", [])
        )
    )


def render_domain_workflow_cards(state: Any) -> None:
    state.workflow_cards = "".join(
        (
            f"""<article class="card"><h3>{_e(item["name"])}</h3><p>{_e(item["description"])}</p>"""
            + (
                "<ol>"
                + "".join(
                    (
                        f"<li><strong>{_e(stage['title'])}</strong> — {_e(stage['description'])}</li>"
                        for stage in item.get("stages", [])
                    )
                )
                + "</ol>"
                if item.get("stages")
                else '<p class="empty">No ordered stages were inferred.</p>'
            )
            + "<p><strong>Contributing capabilities:</strong> "
            + _e(", ".join(item.get("capabilities", [])) or "Not inferred")
            + "</p>"
            + (
                "<p><strong>Supporting evidence:</strong> "
                + _e(_evidence_summary(item["evidence"], "source"))
                + "</p>"
                if item.get("evidence")
                else ""
            )
            + f"<p>{_confidence_badge(item['confidence'])}</p>"
            + "</article>"
            for item in state.architecture.get("domain_workflows", [])
        )
    )


def render_finding_cards(state: Any) -> None:
    state.finding_cards = "".join(
        (
            f"""<article class="card"><h3>{_e(item["title"])}</h3><p>{_e(item["description"])}</p><p>{_confidence_badge(item["confidence"])}</p><p><strong>Supporting evidence:</strong> """
            + _e(_evidence_summary(item.get("evidence_sources", []), "name"))
            + "</p><p><strong>Related capabilities:</strong> "
            + _e(", ".join(item.get("related_capabilities", [])) or "None")
            + "</p><p><strong>Related workflows:</strong> "
            + _e(", ".join(item.get("related_workflows", [])) or "None")
            + "</p></article>"
            for item in state.architecture.get("architectural_findings", [])
        )
    )


def render_architecture_cards(state: Any) -> None:
    render_capability_cards(state)
    render_domain_workflow_cards(state)
    render_finding_cards(state)


def prepare_dependency_sections(state: Any) -> None:
    state.dependency_overview = state.architecture.get("dependency_overview", {})
    state.dependency_text = f"""<p><strong>Frameworks:</strong> {_e(", ".join(state.dependency_overview.get("frameworks", [])) or "Not detected")}</p><p><strong>Data stores:</strong> {_e(", ".join(state.dependency_overview.get("data_stores", [])) or "None inferred")}</p><p><strong>External dependencies:</strong> {_e(", ".join(state.dependency_overview.get("external_dependencies", [])) or "None inferred")}</p><p><strong>Structure:</strong> {_e(state.dependency_overview.get("component_count", 0))} components, {_e(state.dependency_overview.get("relationship_count", 0))} architectural relationships; {_e(state.dependency_overview.get("resolved_call_count", 0))} of {_e(state.dependency_overview.get("total_call_count", 0))} calls resolved.</p><p class="notice">{_e(state.dependency_overview.get("note", ""))}</p>"""
    state.learning_steps = state.architecture.get("suggested_learning_path", [])
    state.entry_point_count = len(state.architecture.get("entry_points", []))
    state.entry_point_notice = (
        f" Showing 12 of {state.entry_point_count}; see entry_points.json for the full list."
        + _large_artifact_warning("entry_points.json", state.artifact_sizes)
        if state.entry_point_count > 12
        else ""
    )
    state.execution_flow_count = len(
        state.architecture.get("resolved_execution_flows", [])
    )
    state.execution_flow_notice = ""
    if state.execution_flow_count > 12:
        state.reference = (
            '<strong>Full list:</strong> <a href="execution_flows.json"><code>execution_flows.json</code></a>.'
            + _large_artifact_warning("execution_flows.json", state.artifact_sizes)
            if "execution_flows.json" in state.hub.get("artifacts", [])
            else "The full list is not available in this report."
        )
        state.execution_flow_notice = f'<p class="notice">Showing 12 of {state.execution_flow_count} execution paths. {state.reference}</p>'


def prepare_architecture_insight_metadata(state: Any) -> None:
    state.critical_component_count = len(
        state.architecture.get("critical_components", [])
    )
    state.critical_component_notice = (
        f" Showing 10 of {state.critical_component_count}; see architectural_hotspots.json for the full list."
        + _large_artifact_warning("architectural_hotspots.json", state.artifact_sizes)
        if state.critical_component_count > 10
        else ""
    )
    state.architecture_learning = (
        "<ol>"
        + "".join(
            (
                f"<li><strong>{_e(item['title'])}</strong> — {_architecture_learning_step(item)}</li>"
                for item in state.learning_steps
            )
        )
        + "</ol>"
    )
    state.has_dependencies = any(
        (
            state.dependency_overview.get(key)
            for key in (
                "frameworks",
                "data_stores",
                "external_dependencies",
                "component_count",
                "relationship_count",
                "resolved_call_count",
                "total_call_count",
            )
        )
    )


def _primary_insight_sections(state: Any) -> list[tuple[Any, ...]]:
    return [
        (
            "arch-entry-points",
            "Entry points",
            bool(state.entry_point_cards),
            f'<div class="block" id="arch-entry-points"><h2>Entry Points</h2><p class="notice">Potential places where execution can begin, such as routes, commands, or public APIs. Detected statically from framework relationships, Python declarations, and repository conventions.{_e(state.entry_point_notice)}</p><div class="grid">{state.entry_point_cards}</div></div>',
        ),
        (
            "arch-findings",
            "Findings",
            bool(state.finding_cards),
            '<div class="block" id="arch-findings"><h2>Architectural Findings</h2><p class="notice">Evidence-backed explanations of existing workflows. Confidence is a heuristic, not a probability or ranking. See architectural_findings.json for full evidence and reasoning.'
            + _large_artifact_warning(
                "architectural_findings.json", state.artifact_sizes
            )
            + f'</p><div class="grid">{state.finding_cards}</div></div>',
        ),
        (
            "arch-capabilities",
            "Capabilities",
            bool(state.capability_cards),
            f'<div class="block" id="arch-capabilities"><h2>Architectural Capabilities</h2><p class="notice">Repository capabilities inferred from multiple kinds of evidence. Confidence is a heuristic, not a probability.</p><div class="grid">{state.capability_cards}</div></div>',
        ),
        (
            "arch-workflows",
            "Workflows",
            bool(state.workflow_cards),
            f'<div class="block" id="arch-workflows"><h2>Domain Workflows</h2><p class="notice">Summaries of how repository capabilities may combine into larger activities, based on linked evidence. Confidence is a heuristic, not a probability.</p><div class="grid">{state.workflow_cards}</div></div>',
        ),
        (
            "arch-architectural-flows",
            "Flow families",
            bool(state.architectural_flow_cards),
            '<div class="block" id="arch-architectural-flows"><h2>Architectural Flows</h2><p class="notice">Heuristic summaries of resolved static call paths, not runtime traces. Activities describe a representative path, not a sequence across all evidence.'
            + state.architectural_flow_notice
            + f'</p><div class="grid">{state.architectural_flow_cards}</div></div>',
        ),
    ]


def _secondary_insight_sections(state: Any) -> list[tuple[Any, ...]]:
    return [
        (
            "arch-critical-components",
            "Critical components",
            bool(state.critical_component_cards),
            '<div class="block" id="arch-critical-components"><h2>Critical Components</h2>'
            + (
                f'<p class="notice">{_e(state.critical_component_notice)}</p>'
                if state.critical_component_notice
                else ""
            )
            + f'<div class="grid">{state.critical_component_cards}</div></div>',
        ),
        (
            "arch-hotspots",
            "Hotspots",
            bool(state.hotspot_cards),
            f'<div class="block" id="arch-hotspots"><h2>Architectural Hotspots</h2><p class="notice">Fan-in, fan-out, and reachability count resolved static symbol relationships. These are prioritization signals, not measured runtime importance.</p><div class="grid">{state.hotspot_cards}</div></div>',
        ),
        (
            "arch-execution-flows",
            "Execution paths",
            bool(state.architecture.get("resolved_execution_flows")),
            '<div class="block" id="arch-execution-flows"><h2>Main Execution Flows</h2><p class="notice">Resolved static call paths; not runtime traces or guaranteed business order.</p>'
            + state.execution_flow_notice
            + f'<p class="notice">Paths from the same entry point share their common starting steps; expand each path to see where it continues.</p><div class="stack">{state.resolved_flow_cards}</div></div>',
        ),
        (
            "arch-dependencies",
            "Dependencies",
            state.has_dependencies,
            f'<div class="block" id="arch-dependencies"><h2>Dependency Overview</h2><article class="card">{state.dependency_text}</article></div>',
        ),
        (
            "arch-learning-path",
            "Suggested learning path",
            bool(state.learning_steps),
            f'<div class="block" id="arch-learning-path"><h2>Suggested Learning Path</h2><article class="card">{state.architecture_learning}</article></div>',
        ),
    ]


def render_architectural_insight_sections(state: Any) -> None:
    state.insight_sections = _primary_insight_sections(
        state
    ) + _secondary_insight_sections(state)


def prepare_layer_component_sections(state: Any) -> None:
    state.architectural_insights_section = "".join(
        (section for (_, _, present, section) in state.insight_sections if present)
    )
    state.layers_section = (
        f'<div class="block" id="arch-layers"><h2>Architectural Layers</h2><div class="grid">{state.layers}</div></div>'
        if state.architecture["layers"]
        else ""
    )
    state.components_section = (
        f'<div class="block" id="arch-components"><h2>Major Components</h2><div class="grid">{state.components}</div></div>'
        if state.architecture["components"]
        else ""
    )


def prepare_relationship_artifact(state: Any) -> None:
    state.relationship_artifact = next(
        (
            name
            for name in ("repository_knowledge.json", "knowledge_hub.json")
            if name in state.hub.get("artifacts", [])
        ),
        None,
    )


def _add_component_topics(state: Any) -> None:
    state.component_index = 1 if state.entry_point_cards else 0
    if state.architecture.get("components"):
        state.architecture_topics.insert(
            state.component_index, ("arch-components", "Major components")
        )
        state.component_index += 1
    if state.architecture.get("layers"):
        state.architecture_topics.insert(
            state.component_index, ("arch-layers", "Layers")
        )


def _add_evidence_topics(state: Any) -> None:
    if state.relationship_cards:
        state.architecture_topics.append(
            ("arch-symbol-relationships", "Symbol relationships")
        )
    if state.architecture.get("observations"):
        state.architecture_topics.append(
            ("arch-observations", "Repository-specific evidence")
        )
    if state.hub["visualizations"][1]["edges"]:
        state.architecture_topics.append(
            ("arch-execution-flow", "Conceptual flow diagram")
        )


def prepare_architecture_navigation(state: Any) -> None:
    state.architecture_topics = [
        (anchor, label)
        for (anchor, label, present, _) in state.insight_sections
        if present
    ]
    _add_component_topics(state)
    _add_evidence_topics(state)
    state.architecture_guide = (
        '<div class="card architecture-guide"><h3>How to use this view</h3><p>Start with likely entry points and major components. Findings, capabilities, and flow summaries connect those pieces; source evidence and <a href="#framework-relationships">Framework Relationships</a> let you inspect why. Treat these static inferences as a guide for exploration, not a runtime trace.</p></div><div class="section-jump" role="navigation" aria-label="Architecture topics"><strong>Jump to:</strong>'
        + "".join(
            (
                f'<a href="#{anchor}">{_e(label)}</a>'
                for (anchor, label) in state.architecture_topics
            )
        )
        + "</div>"
    )


def render_visualizations(state: Any) -> None:
    state.diagrams = [
        _diagram(item, index, state.component_details, group_relationships=index == 0)
        for (index, item) in enumerate(state.hub["visualizations"])
        if item["edges"]
    ]
    state.visual_nav = (
        '<a href="#visualizations">Visualizations</a>' if state.diagrams else ""
    )
    state.visual_section = (
        '<section id="visualizations"><h2>Visualizations</h2><p class="notice">Offline SVG maps generated from structured findings. Associations are inferred.</p><div class="stack">'
        + "".join(state.diagrams)
        + "</div></section>"
        if state.diagrams
        else ""
    )
