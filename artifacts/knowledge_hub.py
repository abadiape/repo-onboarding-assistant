"""Render the portable knowledge hub from structured analysis results."""
# Explicit alias preserves the original import path.
# ruff: noqa: PLC0414
from __future__ import annotations

import re
import textwrap
from html import escape
from pathlib import Path
from string import Template
from typing import Any
from urllib.parse import quote

from artifacts.knowledge_hub_data import build_knowledge_hub as build_knowledge_hub
from artifacts.knowledge_hub_data import format_evidence_scope
from models.repository_archetype import RepositoryArchetype


_RELATIONSHIP_LABELS = {
    "BINDS_IMPLEMENTATION": "Implementation bindings",
    "CONFIGURES_URLCONF": "URL configuration",
    "DECLARES_ROUTE": "Route declarations",
    "DEPENDS_ON_PROVIDER": "Provider dependencies",
    "HANDLES_ROUTE": "Route handlers",
    "INCLUDES_ROUTER": "Router inclusions",
    "PARAMETRIZES_TEST": "Parameterized tests",
    "REGISTERS_COMPONENT": "Component registrations",
    "USES_FIXTURE": "Fixture uses",
}


def _e(value: object) -> str:
    return escape(str(value), quote=True)


def _confidence_badge(confidence: float) -> str:
    percentage = format(confidence, ".0%")
    level = " badge-high" if int(percentage[:-1]) >= 80 else ""
    return f'<span class="badge{level}">Confidence: {_e(percentage)}</span>'


def _inline_code(value: str) -> str:
    parts = re.split(r"(`[^`]+`)", value)
    return "".join(
        f"<code>{_e(part[1:-1])}</code>" if part.startswith("`") and part.endswith("`")
        else _e(part)
        for part in parts
    )


def _evidence_summary(records: list[dict[str, Any]], name_key: str) -> str:
    """Show one representative of each source type without truncating names."""
    examples = {}
    for record in records:
        kind = record.get("type", "")
        name = record.get(name_key, "").split(" ::", 1)[0]
        if kind not in {"capability", "workflow"} and name:
            examples.setdefault(kind, name)
    return ", ".join(
        f"{kind}: {examples[kind]}"
        for kind in ("module", "artifact", "flow", "symbol", "entry_point", "hotspot", "archetype")
        if kind in examples
    ) or "None"


def _relationship_label(relationship_type: str) -> str:
    return _RELATIONSHIP_LABELS.get(
        relationship_type,
        relationship_type.replace("_", " ").lower().capitalize(),
    )


def _framework_label(name: str) -> str:
    labels = {"fastapi": "FastAPI", "pytest": "pytest"}
    return labels.get(name.casefold(), name.replace("_", " ").replace("-", " ").title())


def _framework_relationship_groups(
    items: list[dict[str, Any]], framework_index: int,
) -> tuple[str, int]:
    grouped_items: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        grouped_items.setdefault(item["relationship_type"], []).append(item)

    groups = []
    for type_index, relationship_type in enumerate(sorted(grouped_items)):
        entries = []
        for item_index, item in enumerate(grouped_items[relationship_type]):
            metadata = item.get("framework_metadata", {})
            facts = []
            for key, value in metadata.items():
                if key in {
                    "framework", "resolver_id", "resolution_status",
                    "receiver_resolution_status",
                } or value is None or value == []:
                    continue
                if value == "":
                    if key not in {"route", "route_name", "url_prefix"}:
                        continue
                    if key == "route" and relationship_type == "INCLUDES_ROUTER":
                        facts.append('route prefix: "" (no additional prefix)')
                    else:
                        label = key.replace("_", " ")
                        note = " (no additional prefix)" if key == "url_prefix" else " (empty)"
                        facts.append(f'{label}: ""{note}')
                    continue
                facts.append(
                    f'{key.replace("_", " ")}: '
                    f'{", ".join(str(part) for part in value) if isinstance(value, list) else value}'
                )
            evidence_details = "".join(
                '<p><strong>Source:</strong> <code>' + _e(
                    f'{evidence.get("path") or "Source location unavailable"}:'
                    f'{evidence.get("line", "")}:{evidence.get("column", "")} '
                    f'({evidence.get("detector", "detector unavailable")})'
                ) + '</code>'
                + (f'<br>{_e(evidence["extract"])}' if evidence.get("extract") else "")
                + '</p>'
                for evidence in item.get("evidence", [])
            ) or '<p>Source location unavailable.</p>'
            status = metadata.get("resolution_status", "resolved")
            receiver_status = metadata.get("receiver_resolution_status")
            if receiver_status:
                status += f"; receiver {receiver_status}"
            observation = "observed declaration" if item.get("direct_observation") else "inferred"
            resolver_id = metadata.get("resolver_id", "unavailable")
            entries.append(
                f'<li data-relationship-index="{item_index}">'
                + '<details class="relationship-item"><summary>'
                + '<strong>' + _e(_relationship_label(relationship_type)) + ':</strong> '
                + _e(item.get("source_name") or item["source_id"]) + ' → '
                + _e(item.get("target_name") or item["target_id"])
                + '</summary>'
                + f'<p class="relationship-status">{_e(status)} · {_e(observation)} · '
                + f'confidence {_e(item["confidence"])}</p>'
                + '<div class="relationship-evidence">'
                + (f'<p><strong>Declaration details:</strong> {_e("; ".join(str(value) for value in facts))}</p>'
                   if facts else "")
                + f'<p><strong>Resolver:</strong> {_e(resolver_id)}</p>'
                + evidence_details
                + '</div></details></li>'
            )
        list_id = f"framework-relationships-{framework_index}-{type_index}"
        button = ""
        if len(entries) > 5:
            button = (
                f'<button type="button" class="relationship-disclosure" hidden '
                f'aria-expanded="false" aria-controls="{list_id}">'
                f'Show {len(entries) - 5} more</button>'
            )
        groups.append(
            '<details class="relationship-type-group" open><summary>'
            + f'{_e(_relationship_label(relationship_type))} ({len(entries)})</summary>'
            + f'<ul id="{list_id}">{"".join(entries)}</ul>{button}</details>'
        )
    return "".join(groups), len(groups)


def _execution_flow_cards(flows: list[dict[str, Any]]) -> str:
    groups: dict[str, list[dict[str, Any]]] = {}
    for index, flow in enumerate(flows):
        entry = flow.get("entry_point", {})
        key = entry.get("symbol_id") or f"flow-{index}"
        groups.setdefault(key, []).append(flow)

    def steps_list(steps: list[dict[str, Any]], start: int = 1) -> str:
        return f'<ol start="{start}">' + "".join(
            f'<li><strong>{_e(step["symbol"])}</strong> — {_e(step["role"])} '
            f'(<code>{_e(step["file"])}</code>)</li>'
            for step in steps
        ) + '</ol>'

    cards = []
    for group in groups.values():
        paths = []
        for flow in group:
            if not any(path["steps"] == flow["steps"] for path in paths):
                paths.append(flow)
        entry_types = list(dict.fromkeys(
            flow.get("entry_point", {}).get("type")
            for flow in group if flow.get("entry_point", {}).get("type")
        ))
        entry_notice = (
            '<p class="notice">Entry point: ' + _e(", ".join(entry_types)) + '</p>'
            if entry_types else ""
        )
        if len(paths) == 1:
            body = steps_list(paths[0]["steps"])
        else:
            prefix = []
            for steps in zip(*(path["steps"] for path in paths)):
                if any(step != steps[0] for step in steps[1:]):
                    break
                prefix.append(steps[0])
            body = (
                '<p><strong>Shared steps:</strong></p>' + steps_list(prefix)
                if prefix else ""
            )
            for path in paths:
                suffix = path["steps"][len(prefix):]
                body += (
                    '<details class="execution-path"><summary>' + _e(path["name"]) + '</summary>'
                    + (steps_list(suffix, len(prefix) + 1) if suffix
                       else '<p>Path ends at the shared steps.</p>')
                    + '</details>'
                )
        cards.append(
            '<article class="card"><h3>' + _e(group[0]["name"]) + '</h3>'
            + entry_notice + body + '</article>'
        )
    return "".join(cards) or '<p class="empty">No resolved call paths from detected entry points were found.</p>'


def _list(values: list[str], empty: str, *, ordered: bool = False) -> str:
    if not values:
        return f'<p class="empty">{_e(empty)}</p>'
    tag = "ol" if ordered else "ul"
    return f"<{tag}>" + "".join(f"<li>{_e(value)}</li>" for value in values) + f"</{tag}>"


def _api_parameters(item: dict[str, Any]) -> str:
    if "parameters" not in item:
        return "Not available from the local service contract"
    return ", ".join(
        (param["type"] + " " if param["type"] else "") + "$" + param["name"]
        + (" (optional)" if param["optional"] else "")
        for param in item.get("parameters", [])
    ) or "None declared"


def _architecture_relationship_rows(
    edges: list[dict[str, Any]], index: int,
) -> tuple[str, int]:
    groups: dict[tuple[str, str], list[str]] = {}
    for edge in edges:
        groups.setdefault((edge["source"], edge["label"]), []).append(edge["target"])

    rows = []
    y = 10
    for (source, label), targets in groups.items():
        panels: list[list[str]] = []
        panel: list[str] = []
        for target in targets:
            target_lines = textwrap.wrap(target, width=14, break_on_hyphens=False) or [""]
            if panel and len(panel) + len(target_lines) > 12:
                panels.append(panel)
                panel = []
            panel.extend(target_lines)
        if panel:
            panels.append(panel)
        source_lines = textwrap.wrap(source, width=14, break_on_hyphens=False) or [""]
        label_lines = textwrap.wrap(label, width=12, break_on_hyphens=False) or [""]
        for panel in panels:
            height = max(62, max(len(source_lines), len(panel)) * 19 + 20,
                         2 * (len(label_lines) * 19 + 5))

            def text_block(text_lines: list[str], x: int, first_y: int, css_class: str) -> str:
                return f'<text class="{css_class}" x="{x}" y="{first_y}">' + "".join(
                    f'<tspan x="{x}" dy="{0 if line_index == 0 else 19}">{_e(line)}</tspan>'
                    for line_index, line in enumerate(text_lines)
                ) + '</text>'

            middle = y + height // 2
            rows.append(
                f'<g class="architecture-relationship-row">'
                f'<rect x="10" y="{y}" width="240" height="{height}" rx="8"/>'
                f'<rect x="470" y="{y}" width="240" height="{height}" rx="8"/>'
                + text_block(source_lines, 130, y + (height - len(source_lines) * 19) // 2 + 15, "architecture-source")
                + text_block(panel, 590, y + (height - len(panel) * 19) // 2 + 15, "architecture-targets")
                + text_block(label_lines, 357, middle - 9 - (len(label_lines) - 1) * 19, "architecture-label")
                + f'<path d="M250 {middle} H465" marker-end="url(#arrow-{index})"/></g>'
            )
            y += height + 28
    return "".join(rows), y + 10


def _diagram(
    visualization: dict[str, Any], index: int,
    component_details: dict[str, dict[str, Any]] | None = None,
    *, group_relationships: bool = False,
) -> str:
    edges = visualization["edges"]
    if not edges:
        return f'<article class="card"><h3>{_e(visualization["title"])}</h3><p class="empty">No relationships were inferred.</p></article>'
    if group_relationships:
        diagram_rows, height = _architecture_relationship_rows(edges, index)
    else:
        height = len(edges) * 90 + 20
        rows = []
        for row, edge in enumerate(edges):
            y = 10 + row * 90
            # SVG text uses native text wrapping via foreignObject so long names remain readable.
            rows.append(
                f'<rect x="10" y="{y}" width="240" height="62" rx="8"/>'
                f'<rect x="470" y="{y}" width="240" height="62" rx="8"/>'
                f'<foreignObject class="diagram-source" x="18" y="{y + 6}" width="224" height="50"><div xmlns="http://www.w3.org/1999/xhtml">{_e(edge["source"])}</div></foreignObject>'
                f'<foreignObject class="diagram-target" x="478" y="{y + 6}" width="224" height="50"><div xmlns="http://www.w3.org/1999/xhtml">{_e(edge["target"])}</div></foreignObject>'
                f'<path d="M250 {y + 31} H465" marker-end="url(#arrow-{index})"/>'
                f'<foreignObject class="diagram-label" x="260" y="{y + 1}" width="195" height="26"><div xmlns="http://www.w3.org/1999/xhtml">{_e(edge["label"])}</div></foreignObject>'
            )
        diagram_rows = "".join(rows)
    omitted = visualization["omitted"]
    note = f'{omitted} additional associations are omitted from this visualization.' if omitted else ""
    names = list(dict.fromkeys(
        name for edge in edges for name in (edge["source"], edge["target"])
    ))
    descriptions = []
    for name in names:
        component = (component_details or {}).get(name)
        if not component:
            continue
        locations = component.get("locations", [])[:2]
        descriptions.append(
            f'<li><strong>{_e(name)}:</strong> {_e(component["description"])}'
            + (f' <span>Example locations: {_e(", ".join(locations))}.</span>' if locations else "")
            + '</li>'
        )
    evidence_rows = [
        f'<li>{_e(edge["source"])} → {_e(edge["target"])} ({_e(edge["label"])}): '
        f'{_e("; ".join(edge["evidence"][:2]))}</li>'
        for edge in edges if edge.get("evidence")
    ]
    legend = (
        f'<details class="diagram-legend"{" open" if index == 10 else ""}><summary>Component meanings and evidence</summary>'
        + ('<ul>' + "".join(descriptions) + '</ul>' if descriptions else "")
        + ('<p>Relationship evidence:</p><ul>' + "".join(evidence_rows) + '</ul>' if evidence_rows else "")
        + '</details>'
    ) if descriptions or evidence_rows else ""
    grouping_note = (
        '<p class="notice">Each arrow shows one relationship type and its destinations.</p>'
        if group_relationships else ""
    )
    diagram_label = visualization["title"]
    if group_relationships:
        diagram_label += ". " + "; ".join(
            f'{edge["source"]} {edge["label"]} {edge["target"]}' for edge in edges
        )
    return (
        f'<article class="card diagram-card"><h3>{_e(visualization["title"])}</h3>'
        f'<p>Inferred relationships, not observed runtime calls. {_e(note)}</p>'
        f'{grouping_note}'
        '<div class="diagram-controls"><button type="button" data-action="in">Zoom in</button>'
        '<button type="button" data-action="out">Zoom out</button>'
        '<button type="button" data-action="reset">Reset</button>'
        '<button type="button" data-action="fullscreen">Fullscreen</button>'
        '<button type="button" data-action="export">Export SVG</button></div>'
        '<p class="diagram-status" role="status" aria-live="polite">Drag to pan.</p>'
        '<div class="diagram-viewport" tabindex="0" aria-label="Diagram; drag to pan">'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 {height}" '
        f'width="720" height="{height}" role="img" aria-label="{_e(diagram_label)}">'
        f'<defs><marker id="arrow-{index}" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
        '<path d="M0 0 L8 4 L0 8 Z" fill="#466a8b" stroke="none"/></marker></defs>'
        '<style>rect{fill:#eff6fc;stroke:#9bbbd4} path{fill:none;stroke:#466a8b;stroke-width:2} marker path{fill:#466a8b;stroke:none} '
        'foreignObject div{font:14px/1.2 sans-serif;color:#173b59;text-align:center;overflow-wrap:anywhere} '
        'text{font:14px sans-serif;fill:#173b59;text-anchor:middle} '
        '.architecture-source{fill:#0f2a44;font-weight:700} '
        '.diagram-source div{color:#0f2a44;font-weight:700} '
        '.architecture-targets{fill:#145d82} .diagram-target div{color:#145d82} '
        '.architecture-label{fill:#5b21b6;font-size:13px;font-weight:700} '
        '.diagram-label div{color:#5b21b6;font-size:13px;font-weight:700}</style>'
        + diagram_rows + '</svg></div>' + legend + '</article>'
    )


def render_knowledge_hub_html(hub: dict[str, Any]) -> str:
    """Render a self-contained HTML document from a knowledge hub model."""
    overview = hub["overview"]
    days = hub["learning_path"]
    onboarding = hub.get("onboarding_experience", {})
    human_overview = onboarding.get("repository_overview", {})
    guide = onboarding.get("start_here", {})
    summary = human_overview.get("summary", "")
    purpose = human_overview.get("purpose", "") or summary or overview["purpose"]
    summary_paragraph = (
        f'<p>{_e(summary)}</p>' if summary and summary.casefold() not in purpose.casefold() else ""
    )
    overview_section = (
        '<section id="overview"><h2>Repository Guide</h2><div class="card">'
        f'{summary_paragraph}<p><strong>Purpose:</strong> {_e(purpose)}</p>'
        f'<p><strong>Primary workflow:</strong> {_e(human_overview.get("primary_workflow", "Not identified"))}</p>'
        f'<p><strong>Primary capability:</strong> {_e(human_overview.get("primary_capability", "Not identified"))}</p>'
        '<p><a href="#learning-path">Start the learning path</a></p></div>'
    )
    capabilities_by_name = {
        item["name"].strip().casefold(): item
        for item in hub["architecture"].get("architectural_capabilities", [])
    }
    concept_cards = []
    for concept in onboarding.get("core_concepts", []):
        capability = capabilities_by_name.pop(concept["name"].strip().casefold(), None)
        explanation = concept["explanation"].strip()
        description = capability["description"].strip() if capability else ""
        if explanation and description and explanation.casefold() in description.casefold():
            explanation = ""
        elif explanation and description and description.casefold() in explanation.casefold():
            description = ""
        concept_cards.append(
            f'<article class="card"><h4>{_e(concept["name"])}</h4>'
            + (f'<p>{_e(description)}</p>' if description else "")
            + (f'<p>{_e(explanation)}</p>' if explanation else "")
            + (f'<p>{_e(concept["importance"])}</p>' if concept["importance"] else "")
            + '</article>'
        )
    additional_capabilities = "".join(
        f'<article class="card"><h4>{_e(item["name"])}</h4><p>{_e(item["description"])}</p></article>'
        for item in capabilities_by_name.values()
    )
    capabilities_content = (
        '<div class="block" id="core-concepts"><h3>Capabilities</h3>'
        '<p>Capabilities describe what the repository can do.</p><div class="stack">'
        + ("".join(concept_cards) or '<p class="empty">No core concepts were inferred.</p>')
        + '</div>'
        + (f'<div class="block"><h3>More Capabilities</h3><div class="stack">{additional_capabilities}</div></div>'
           if additional_capabilities else "")
        + '<p><a href="#arch-capabilities">See capability evidence in Architecture &amp; Evidence</a></p></div>'
    )
    recommended_files = {
        item["path"]: item for item in onboarding.get("recommended_files", [])
    }
    stages = onboarding.get("learning_path", [])
    stage_files = {path for stage in stages for path in stage["recommended_files"]}
    file_actions = {
        f"{action} {path}".casefold(): path
        for path in stage_files | set(recommended_files)
        for action in ("Read", "Follow")
    }
    stage_titles = {stage["title"].strip().casefold(): index for index, stage in enumerate(stages)}
    stage_guidance: dict[int, list[str]] = {}
    file_guidance: dict[str, str] = {}
    starting_advice = []
    for item in guide.get("recommendations", []):
        title = item["title"].strip()
        explanation = item["explanation"].strip()
        path = file_actions.get(title.casefold())
        if path is not None:
            if not recommended_files.get(path, {}).get("reason") and explanation:
                file_guidance.setdefault(path, explanation)
            continue
        stage_title = ("Explore " + title[6:]) if title.casefold().startswith("learn ") else title
        stage_index = stage_titles.get(stage_title.casefold())
        if stage_index is not None:
            objective = stages[stage_index]["objective"].strip()
            if explanation and explanation.casefold() != objective.casefold():
                stage_guidance.setdefault(stage_index, []).append(explanation)
            continue
        starting_advice.append(item)

    def reading_list(paths: list[str]) -> str:
        if not paths:
            return '<p class="empty">No specific files identified.</p>'
        rows = []
        for path in paths:
            item = recommended_files.get(path, {})
            reason = item.get("reason", "") or file_guidance.get(path, "")
            priority = item.get("priority", "")
            rows.append(
                '<li>' + (f'{_e(reason)} &mdash; ' if reason else "")
                + f'<code>{_e(path)}</code>'
                + (f' <span>(Priority: {_e(priority)})</span>' if priority else "")
                + '</li>'
            )
        return '<ul>' + "".join(rows) + '</ul>'

    additional_files = [path for path in recommended_files if path not in stage_files]
    learning_path_section = (
        '<section id="learning-path"><h2>Learning Path</h2>'
        + (f'<p>{_e(guide["rationale"])}</p>' if guide.get("rationale") else "")
        + (('<div class="card"><h3>Before you begin</h3><ul>'
            + "".join(f'<li><strong>{_e(item["title"])}</strong><p>{_e(item["explanation"])}</p></li>'
                      for item in starting_advice) + '</ul></div>') if starting_advice else "")
        + '<div class="stack">'
        + ("".join(
            f'<article class="card"><h3>Stage {index}: {_e(stage["title"])}</h3>'
            f'<p>{_e(stage["objective"])}</p>'
            + "".join(f'<p>{_e(text)}</p>' for text in stage_guidance.get(index - 1, []))
            + '<strong>Read:</strong>'
            f'{reading_list(stage["recommended_files"])}'
            f'<p><strong>Outcome:</strong> {_e(stage["expected_outcome"])}</p></article>'
            for index, stage in enumerate(stages, 1)
        ) or '<p class="empty">No evidence-backed learning stages were inferred.</p>')
        + '</div>'
        + (f'<div class="block"><h2>Additional Files</h2>{reading_list(additional_files)}</div>'
           if additional_files else "")
        + '<h2>Ignore For Now</h2><p>Revisit these areas when your task requires them.</p>'
        + _list([f'{item["path"]}: {item["reason"]}' for item in onboarding.get("ignore_for_now", [])],
                "No specific areas identified to defer.")
        + '</section>'
    )
    domain_workflows = hub["architecture"].get("domain_workflows", [])
    findings_by_title: dict[str, list[dict[str, Any]]] = {}
    for finding in onboarding.get("important_findings", []):
        findings_by_title.setdefault(finding["title"].strip().casefold(), []).append(finding)
    human_workflow_cards = []
    for workflow in domain_workflows:
        description = workflow["description"]
        related = findings_by_title.pop(workflow["name"].strip().casefold(), [])
        extra_descriptions = []
        seen = {description.strip().casefold()}
        for finding in related:
            explanation = finding["explanation"].strip()
            if explanation and explanation.casefold() not in seen:
                extra_descriptions.append(f'<p><strong>Finding:</strong> {_e(explanation)}</p>')
                seen.add(explanation.casefold())
        workflow_stages = workflow.get("stages", [])
        workflow_capabilities = workflow.get("capabilities", [])
        workflow_details = ""
        if workflow_stages or workflow_capabilities:
            workflow_details = (
                '<details><summary>Stages and contributing capabilities</summary>'
                + ('<ol>' + "".join(
                    f'<li><strong>{_e(stage["title"])}</strong> — {_e(stage["description"])}</li>'
                    for stage in workflow_stages
                ) + '</ol>' if workflow_stages else "")
                + (f'<p><strong>Contributing capabilities:</strong> {_e(", ".join(workflow_capabilities))}</p>'
                   if workflow_capabilities else "")
                + '</details>'
            )
        human_workflow_cards.append(
            f'<article class="card"><h4>{_e(workflow["name"])}</h4><p>{_e(description)}</p>'
            + "".join(extra_descriptions) + workflow_details + '</article>'
        )
    remaining_findings = [item for group in findings_by_title.values() for item in group]
    capabilities_workflows_section = (
        '<section id="capabilities-workflows"><h2>Capabilities &amp; Workflows</h2>'
        '<p>Explore what the repository can do, then see how those capabilities may combine into workflows. '
        'These are inferred from static evidence, not observed runtime execution.</p>'
        '<div class="section-jump" role="navigation" aria-label="Capabilities and workflows topics">'
        '<strong>Jump to:</strong><a href="#core-concepts">Capabilities</a><a href="#workflows">Workflows</a></div>'
        + capabilities_content
        + '<div class="block" id="workflows"><h3>Workflows</h3>'
        '<p>Workflows bring capabilities together to accomplish larger activities.</p><div class="stack">'
        + ("".join(human_workflow_cards) or '<p class="empty">No workflows were inferred.</p>')
        + '</div>'
        + (('<div class="block"><h3>Other Important Findings</h3><div class="stack">'
            + "".join(f'<article class="card"><h4>{_e(item["title"])}</h4><p>{_e(item["explanation"])}</p></article>'
                      for item in remaining_findings) + '</div></div>') if remaining_findings else "")
        + '<p><a href="#arch-workflows">Explore workflow evidence in Architecture &amp; Evidence</a></p></div></section>'
    )
    focus = _list(overview["business_focus"], "No business focus inferred; confirm priorities with a maintainer.")
    starts = _list(overview["starting_areas"], "Ask a maintainer for the most important workflow.", ordered=True)
    modules = hub["critical_modules"]
    top_modules = _list([item["name"] for item in modules[:4]], "No custom modules identified.")
    domain_cards = "".join(
        '<article class="card">'
        f'<h3>{_e(item["name"])}</h3><p>{_e(item["description"])}</p>'
        f'<p><strong>Why it matters:</strong> {_e(item["rationale"])}</p>'
        f'<p><strong>Estimated impact:</strong> {_e(item["business_impact"])}</p>'
        f'<p><strong>Start with:</strong> {_e(item["starting_module"] or "Ask a maintainer")}</p>'
        f'<p><strong>Learning order:</strong> {_e(", ".join(item["learning_order"][:5]) or "Not inferred")}</p>'
        '</article>' for item in hub["business_domains"]
    ) or '<p class="empty">No business domains were inferred.</p>'
    module_cards = "".join(
        '<details class="card"><summary>'
        f'#{index} {_e(item["name"])} <span>{_e(item["tier"])}</span></summary>'
        f'<p><strong>Location:</strong> {_e(item["path"])}</p>'
        f'<p><strong>Why it matters:</strong> {_e(item["rationale"])}</p>'
        f'<p><strong>Domains:</strong> {_e(", ".join(item["domains"]) or "Unassigned")}</p>'
        f'<p><strong>Estimated impact:</strong> {_e(item["business_impact"])}</p>'
        f'<p><strong>Onboarding:</strong> {_e(item["recommendation"])}</p></details>'
        for index, item in enumerate(modules, 1)
    ) or '<p class="empty">No custom modules were identified.</p>'
    architecture = hub["architecture"]
    component_details = {item["name"]: item for item in architecture["components"]}
    layers = "".join(
        f'<article class="card"><h3>{_e(item["name"])}</h3><p>{_e(item["description"])}</p></article>'
        for item in architecture["layers"]
    ) or '<p class="empty">No architectural layers were inferred.</p>'
    components = "".join(
        f'<article class="card"><h3>{_e(item["name"])}</h3><p>{_e(item["description"])}</p>'
        + (f'<p><strong>Example locations:</strong> {_e(", ".join(item.get("locations", [])[:2]))}</p>' if item.get("locations") else "")
        + '</article>'
        for item in architecture["components"][:12]
    ) or '<p class="empty">No major components were inferred.</p>'
    if len(architecture["components"]) > 12:
        components += '<p class="empty">Additional components are available in the architecture map.</p>'
    week = "".join(
        f'<article class="card day"><span>Day {index}</span><div>'
        f'<h3>{_e(day["title"])}</h3><p>{_inline_code(day["detail"])}</p></div></article>'
        for index, day in enumerate(days, 1)
    )
    workflows = "".join(
        f'<article class="card"><h3>{_e(item["name"])}</h3><p>{_e(item["purpose"])}</p>'
        f'<p><strong>Associated domains:</strong> {_e(", ".join(item["domains"]) or "Not inferred")}</p>'
        f'<p><strong>Modules:</strong> {_e(", ".join(item["modules"][:5]) or "Not inferred")}</p></article>'
        for item in hub["workflows"]
    ) or '<p class="empty">No actionable business workflows were inferred.</p>'
    descriptions = hub.get("artifact_descriptions", {})
    artifact_rows = "".join(
        '<div class="artifact-row">'
        f'<dt><a href="{quote(name, safe="")}">{_e(name)}</a></dt>'
        f'<dd>{_e(descriptions.get(name) or "Description unavailable.")}</dd></div>'
        for name in hub["artifacts"]
    )
    artifacts = (
        f'<dl class="artifact-list">{artifact_rows}</dl>'
        if artifact_rows else '<p class="empty">No artifacts are available.</p>'
    )
    technical = "repository_archetype" in hub and hub["repository_archetype"]["archetype"] != RepositoryArchetype.BUSINESS_APPLICATION.value
    classification = hub.get("repository_archetype")
    classification_card = ""
    if classification:
        name = classification["archetype"].replace("_", " ").title()
        classification_card = (
            f'<article class="card"><h3>Inferred archetype: {_e(name)}</h3>'
            f'<p>Heuristic confidence: {_e(classification["confidence"])}</p>'
            + (_list(classification["evidence"], "") if classification["evidence"] else "")
            + '</article>'
        )
    if technical:
        topics = hub.get("technical_topics", [])
        focus_cards = "".join(
            f'<article class="card"><h3>{_e(item["title"])}</h3>'
            f'{_list(item["evidence"], "")}</article>'
            for item in topics
        )
        overview_cards = (
            f'<article class="card"><h3>Learning path</h3><p><strong>Start:</strong> {_e(days[0]["title"])}</p>'
            '<a href="#week">See the learning plan</a></article>'
        )
        business_nav = ""
        business_section = ""
        notice = "Classification and relationships are heuristic; confirm them with maintainers."
        overview_extra = f'<div class="grid block">{classification_card}{focus_cards}</div>' if classification_card or focus_cards else ""
    else:
        notice = "Inferred from repository evidence, not a runtime or business assessment. Confirm priorities and ownership with maintainers."
        overview_cards = (
            (f'<article class="card"><h3>Business focus</h3>{focus}</article>' if overview["business_focus"] else "")
            + (f'<article class="card"><h3>Critical modules</h3>{top_modules}</article>' if modules else "")
            + (f'<article class="card"><h3>Start here</h3>{starts}</article>' if overview["starting_areas"] else "")
            + f'<article class="card"><h3>Learning path</h3><p><strong>First day:</strong> {_e(days[0]["title"])}</p>'
            f'<p><strong>First week:</strong> {_e(days[1]["title"])} and the remaining plan.</p><a href="#week">See the five-day plan</a></article>'
        )
        overview_extra = (
            f'<div class="grid block">{classification_card}{domain_cards if hub["business_domains"] else ""}</div>'
        ) if classification_card or hub["business_domains"] else ""
        if hub["workflows"]:
            overview_extra += f'<div class="block"><h2>Workflows</h2><div class="grid">{workflows}</div></div>'
        business_nav = '<a href="#business">Business</a>'
        business_section = (
            '<section id="business"><h2>Business View</h2><p class="notice">Domain matches and impacts are heuristic; confirm them with maintainers.</p>'
            + (f'<div class="grid">{domain_cards}</div>' if hub["business_domains"] else "")
            + (f'<div class="block"><h2>Workflows</h2><div class="grid">{workflows}</div></div>' if hub["workflows"] else "")
            + '</section>'
        ) if hub["business_domains"] or hub["workflows"] else ""
        if not business_section:
            business_nav = ""
    modules_nav = '<a href="#modules">Critical Modules</a>' if modules else ""
    inventory = hub.get("api_inventory", {})
    endpoints = inventory.get("endpoints", [])
    warnings = inventory.get("warnings", [])
    api_nav = '<a href="#apis">API Inventory</a>' if endpoints or warnings else ""

    def api_card(item: dict[str, Any]) -> str:
        if item.get("specification"):
            return (
                '<details class="card api-card"><summary>'
                f'{_e(item["method"])} <span>{_e(item["specification"])}</span></summary>'
                '<p><strong>Direction:</strong> Unknown; the specification alone does not '
                'establish whether this project exposes or consumes the API.</p>'
                + (f'<p><strong>Operation ID:</strong> {_e(item["operation_id"])}</p>'
                   if item.get("operation_id") else "")
                + (f'<p><strong>Summary:</strong> {_e(item["summary"])}</p>'
                   if item.get("summary") else "")
                + f'<p><strong>Evidence:</strong> {_e(item["source"])}</p></details>'
            )
        return (
            '<details class="card api-card"><summary>'
            f'{_e(item["method"])} <span>{_e(item["module"])}</span></summary>'
            f'<p><strong>Declared service:</strong> {_e(item["service"] or "Not specified")}'
            f'::{_e(item["service_method"] or "Not specified")}</p>'
            f'<p><strong>Access resources:</strong> {_e(", ".join(item["resources"]) or "Not specified")}</p>'
            f'<p><strong>Service parameters:</strong> {_e(_api_parameters(item))}</p>'
            f'<p><strong>Return type:</strong> {_e(item.get("return_type") or "Not documented")}</p>'
            + (f'<p><strong>Configured parameter names:</strong> {_e(", ".join(item["forced_parameters"]))}</p>'
               if item["forced_parameters"] else "")
            + f'<p><strong>Evidence:</strong> {_e(item["source"])}'
            + (f'; {_e(item["contract_source"])}' if item.get("contract_source") else "")
            + '</p></details>'
        )

    api_groups: dict[str, list[dict[str, Any]]] = {}
    for item in endpoints:
        api_groups.setdefault(item["path"], []).append(item)
    api_cards = "".join(
        '<details class="card api-group"><summary>'
        f'<span class="api-path">{_e(path)}</span> '
        f'<span>({len(items)} declaration{"s" if len(items) != 1 else ""}: '
        f'{_e(", ".join(dict.fromkeys(item["method"] for item in items)))})</span>'
        '</summary><div class="stack api-methods">'
        + "".join(api_card(item) for item in items)
        + '</div></details>'
        for path, items in sorted(api_groups.items(), key=lambda entry: (entry[0].casefold(), entry[0]))
    )
    api_section = (
        '<section id="apis"><h2>API Inventory</h2>'
        '<p class="notice">This inventory lists API declarations found in local specifications and supported '
        'framework configuration. Specifications may describe APIs exposed or consumed by the project; '
        'their direction and use cannot be inferred. Platform and vendor routes and outbound service calls '
        'are not inventoried.</p>'
        + ('<p class="notice">Magento service routes are project-owned webapi.xml declarations. '
           'Storefront code or external clients may call them; their implementations may use local data or call '
           'external services. Service parameters are not necessarily HTTP parameters.</p>'
           if any(item.get("direction") == "incoming" for item in endpoints) else "")
        + '<p class="notice">The inventory can be generated from a local clone without access to a running environment. '
        'Paths are source declarations, not complete URLs: base URLs and deployment prefixes can vary by '
        'environment, as can deployed code, enabled modules and route overrides. Confirm effective URLs, access, '
        'request and response behavior, and business criticality with maintainers when possible.</p>'
        f'<p>{len(endpoints)} API declaration{"s" if len(endpoints) != 1 else ""} '
        f'across {len(api_groups)} path{"s" if len(api_groups) != 1 else ""}</p>'
        + (_list(warnings, "") if warnings else "")
        + ('<label for="api-search">Filter declarations</label> <input id="api-search" type="search" placeholder="Method, path, source or operation">'
           '<p id="api-count" role="status"></p><div class="stack">' + api_cards + '</div>' if endpoints else "")
        + '</section>'
    ) if api_nav else ""
    modules_section = (
        '<section id="modules"><h2>Critical Modules</h2><p class="notice">Select a module for its inferred role and onboarding recommendation. Up to ten are shown.</p>'
        f'<div class="stack">{module_cards}</div></section>'
    ) if modules else ""
    flow_section = (
        f'<div class="block" id="arch-execution-flow"><h2>Execution Flow</h2><p class="notice">A conceptual path based on inferred relationships, not a runtime trace. Open the legend to inspect role definitions and evidence.</p>{_diagram(hub["visualizations"][1], 10, component_details)}</div>'
    ) if hub["visualizations"][1]["edges"] else ""
    entry_point_cards = "".join(
        '<article class="card"><h3>' + _e(item["type"]) + '</h3>'
        f'<p><strong>Symbol:</strong> {_e(item["symbol"])}</p>'
        f'<p><strong>File:</strong> {_e(item["file"])}</p>'
        + (f'<p><strong>Route:</strong> {_e(item["route"])}</p>' if item.get("route") else "")
        + (f'<p><strong>Methods:</strong> {_e(", ".join(item["http_methods"]))}</p>' if item.get("http_methods") else "")
        + (f'<p><strong>Framework:</strong> {_e(item["framework"])}</p>' if item.get("framework") else "")
        + '</article>'
        for item in architecture.get("entry_points", [])[:12]
    ) or '<p class="empty">No code-level entry points were identified.</p>'
    critical_component_cards = "".join(
        '<article class="card"><h3>' + _e(item["symbol"]) + '</h3>'
        + (f'<p><strong>File:</strong> {_e(item["file"])}</p>' if item.get("file") else "")
        + f'<p>{_e(item["reason"])}</p></article>'
        for item in architecture.get("critical_components", [])[:10]
    ) or '<p class="empty">No critical architectural components were identified.</p>'
    hotspot_cards = "".join(
        '<article class="card"><h3>' + _e(item["symbol"]) + '</h3>'
        + (f'<p><strong>File:</strong> {_e(item["file"])}</p>' if item.get("file") else "")
        + f'<p>{_e(item["reason"])}</p>'
        + f'<p><strong>Fan-in:</strong> {_e(item.get("fan_in", 0))}; '
        f'<strong>Fan-out:</strong> {_e(item.get("fan_out", 0))}; '
        f'<strong>Reachable:</strong> {_e(item.get("upstream_reachability", 0))} upstream, '
        f'{_e(item.get("downstream_reachability", 0))} downstream.</p></article>'
        for item in architecture.get("architectural_hotspots", [])
        if item.get("kind") == "symbol"
    ) or '<p class="empty">No high-connectivity or high-reachability symbols were identified.</p>'
    resolved_flow_cards = _execution_flow_cards(
        architecture.get("resolved_execution_flows", [])[:12]
    )
    architectural_flow_cards = "".join(
        f'<article class="card"><h3>{_e(item["title"])}</h3>'
        f'<p>{_e(item["purpose"])}</p>'
        f'<p><strong>Activities:</strong> {_e(", ".join(item["activities"]) or "None identified")}</p>'
        f'<p><strong>Evidence:</strong> {_e(item["family_size"])} execution paths</p>'
        f'<p><strong>Representative path:</strong> {_e(" → ".join(item["representative_path"]))}</p>'
        '</article>'
        for item in architecture.get("architectural_flows", [])
    ) or '<p class="empty">No architectural flow families were identified.</p>'
    capability_cards = "".join(
        f'<article class="card"><h3>{_e(item["name"])}</h3>'
        f'<p>{_e(item["description"])}</p>'
        f'<p>{_confidence_badge(item["confidence"])}</p>'
        + (
            '<p><strong>Evidence sources:</strong> '
            + _e(", ".join(
                f'{record["type"]}: {record["source"]}'
                for record in item.get("evidence", [])[:4]
            ) or ", ".join(item.get("inferred_from", []))) + '</p>'
        )
        + (
            '<p><strong>Modules:</strong> '
            + _e(", ".join(item.get("source_modules", [])[:3])) + '</p>'
            if item.get("source_modules") else ""
        )
        + (
            '<p><strong>Related architectural flows:</strong> '
            + _e(", ".join(item.get("source_flows", [])[:3])) + '</p>'
            if item.get("source_flows") else ""
        )
        + '</article>'
        for item in architecture.get("architectural_capabilities", [])
    ) or '<p class="empty">No architectural capabilities were inferred from multiple evidence sources.</p>'
    workflow_cards = "".join(
        f'<article class="card"><h3>{_e(item["name"])}</h3>'
        f'<p>{_e(item["description"])}</p>'
        + (
            '<ol>' + "".join(
                f'<li><strong>{_e(stage["title"])}</strong> — {_e(stage["description"])}</li>'
                for stage in item.get("stages", [])
            ) + '</ol>'
            if item.get("stages") else '<p class="empty">No ordered stages were inferred.</p>'
        )
        + '<p><strong>Contributing capabilities:</strong> '
        + _e(", ".join(item.get("capabilities", [])) or "Not inferred") + '</p>'
        + (
            '<p><strong>Supporting evidence:</strong> '
            + _e(_evidence_summary(item["evidence"], "source")) + '</p>'
            if item.get("evidence") else ""
        )
        + f'<p>{_confidence_badge(item["confidence"])}</p>'
        + '</article>'
        for item in architecture.get("domain_workflows", [])
    ) or '<p class="empty">No domain workflows were inferred from multiple capabilities and evidence sources.</p>'
    finding_cards = "".join(
        f'<article class="card"><h3>{_e(item["title"])}</h3>'
        f'<p>{_e(item["description"])}</p>'
        f'<p>{_confidence_badge(item["confidence"])}</p>'
        '<p><strong>Supporting evidence:</strong> '
        + _e(_evidence_summary(item.get("evidence_sources", []), "name")) + '</p>'
        '<p><strong>Related capabilities:</strong> '
        + _e(", ".join(item.get("related_capabilities", [])) or "None") + '</p>'
        '<p><strong>Related workflows:</strong> '
        + _e(", ".join(item.get("related_workflows", [])) or "None") + '</p></article>'
        for item in architecture.get("architectural_findings", [])
    ) or '<p class="empty">No architectural findings have sufficient linked evidence.</p>'
    dependency_overview = architecture.get("dependency_overview", {})
    dependency_text = (
        f'<p><strong>Frameworks:</strong> {_e(", ".join(dependency_overview.get("frameworks", [])) or "Not detected")}</p>'
        f'<p><strong>Data stores:</strong> {_e(", ".join(dependency_overview.get("data_stores", [])) or "None inferred")}</p>'
        f'<p><strong>External dependencies:</strong> {_e(", ".join(dependency_overview.get("external_dependencies", [])) or "None inferred")}</p>'
        f'<p><strong>Structure:</strong> {_e(dependency_overview.get("component_count", 0))} components, '
        f'{_e(dependency_overview.get("relationship_count", 0))} architectural relationships; '
        f'{_e(dependency_overview.get("resolved_call_count", 0))} of '
        f'{_e(dependency_overview.get("total_call_count", 0))} calls resolved.</p>'
        f'<p class="notice">{_e(dependency_overview.get("note", ""))}</p>'
    )
    learning_steps = architecture.get("suggested_learning_path", [])
    entry_point_count = len(architecture.get("entry_points", []))
    entry_point_notice = (
        f" Showing 12 of {entry_point_count}; see entry_points.json for the full list."
        if entry_point_count > 12 else ""
    )
    execution_flow_count = len(architecture.get("resolved_execution_flows", []))
    execution_flow_notice = (
        f" Showing 12 of {execution_flow_count}; see execution_flows.json for the full list."
        if execution_flow_count > 12 else ""
    )
    critical_component_count = len(architecture.get("critical_components", []))
    critical_component_notice = (
        f" Showing 10 of {critical_component_count}; see architectural_hotspots.json for the full list."
        if critical_component_count > 10 else ""
    )
    architecture_learning = (
        '<ol>' + "".join(
            f'<li><strong>{_e(item["title"])}</strong> — {_e(item["detail"])}</li>'
            for item in learning_steps
        ) + '</ol>'
    ) or '<p class="empty">Begin with the README and ask a maintainer for the primary workflow.</p>'
    architectural_insights_section = (
        '<div class="block" id="arch-entry-points"><h2>Entry Points</h2>'
        '<p class="notice">Potential places where execution can begin, such as routes, commands, or public APIs. '
        'Detected statically from framework relationships, Python declarations, and repository conventions.'
        f'{_e(entry_point_notice)}</p>'
        f'<div class="grid">{entry_point_cards}</div></div>'
        '<div class="block" id="arch-findings"><h2>Architectural Findings</h2>'
        '<p class="notice">Evidence-backed explanations of existing workflows. Confidence is a heuristic, not a probability or ranking. '
        'See architectural_findings.json for full evidence and reasoning.</p>'
        f'<div class="grid">{finding_cards}</div></div>'
        '<div class="block" id="arch-capabilities"><h2>Architectural Capabilities</h2>'
        '<p class="notice">Repository capabilities inferred from multiple kinds of evidence. Confidence is a heuristic, not a probability.</p>'
        f'<div class="grid">{capability_cards}</div></div>'
        '<div class="block" id="arch-workflows"><h2>Domain Workflows</h2>'
        '<p class="notice">Summaries of how repository capabilities may combine into larger activities, based on linked evidence. '
        'Confidence is a heuristic, not a probability.</p>'
        f'<div class="grid">{workflow_cards}</div></div>'
        '<div class="block" id="arch-architectural-flows"><h2>Architectural Flows</h2>'
        '<p class="notice">Heuristic summaries of resolved static call paths, not runtime traces. Activities describe a representative path, not a sequence across all evidence.</p>'
        f'<div class="grid">{architectural_flow_cards}</div></div>'
        '<div class="block" id="arch-critical-components"><h2>Critical Components</h2>'
        f'<p class="notice">{_e(critical_component_notice)}</p>'
        f'<div class="grid">{critical_component_cards}</div></div>'
        '<div class="block" id="arch-hotspots"><h2>Architectural Hotspots</h2>'
        '<p class="notice">Fan-in, fan-out, and reachability count resolved static symbol relationships. '
        'These are prioritization signals, not measured runtime importance.</p>'
        f'<div class="grid">{hotspot_cards}</div></div>'
        '<div class="block" id="arch-execution-flows"><h2>Main Execution Flows</h2>'
        f'<p class="notice">Resolved static call paths; not runtime traces or guaranteed business order.{_e(execution_flow_notice)}</p>'
        '<p class="notice">Paths from the same entry point share their common starting steps; expand each path to see where it continues.</p>'
        f'<div class="stack">{resolved_flow_cards}</div></div>'
        f'<div class="block" id="arch-dependencies"><h2>Dependency Overview</h2><article class="card">{dependency_text}</article></div>'
        f'<div class="block" id="arch-learning-path"><h2>Suggested Learning Path</h2><article class="card">{architecture_learning}</article></div>'
    )
    layers_section = f'<div class="block" id="arch-layers"><h2>Architectural Layers</h2><div class="grid">{layers}</div></div>' if architecture["layers"] else ""
    components_section = f'<div class="block" id="arch-components"><h2>Major Components</h2><div class="grid">{components}</div></div>' if architecture["components"] else ""
    relationship_cards = []
    for group_index, (key, group) in enumerate(hub.get("symbol_relationships", {}).items()):
        if not group["count"]:
            continue
        rows = []
        for item_index, item in enumerate(group["items"]):
            evidence = item["evidence"][0] if item["evidence"] else None
            location = (
                f'{evidence["path"]}:{evidence["line"]} ({evidence["detector"]}): {evidence["extract"]}'
                if evidence else "Evidence unavailable"
            )
            status = "observed syntax" if item["direct_observation"] else "inferred"
            rows.append(
                f'<li data-relationship-index="{item_index}">{_e(item["source_name"])} → {_e(item["target_name"])} '
                f'({_e(status)}, confidence {_e(item["confidence"])}). {_e(location)}</li>'
            )
        list_id = f"symbol-relationships-{group_index}"
        button = (
            f'<button type="button" class="relationship-disclosure" hidden '
            f'aria-expanded="false" aria-controls="{list_id}">'
            f'Show {len(rows) - 5} more</button>'
            if len(rows) > 5 else ""
        )
        relationship_cards.append(
            f'<article class="card"><h3>{_e(key.title())} ({group["count"]})</h3>'
            + f'<ul id="{list_id}">' + "".join(rows) + f"</ul>{button}</article>"
        )
    symbol_relationships_section = (
        '<div class="block" id="arch-symbol-relationships"><h2>Symbol Relationship Evidence</h2>'
        '<p class="notice">Static observations and inferred associations, not runtime activation or test coverage. '
        'Unresolved names remain unresolved. Five examples per type are shown initially; expand to see more.</p>'
        '<div class="grid">' + "".join(relationship_cards) + '</div></div>'
    ) if relationship_cards else ""
    framework_cards = []
    framework_view = hub.get("framework_relationships", {})
    detected = framework_view.get("detected_frameworks", [])
    conventions = framework_view.get("detected_conventions", [])
    for framework_index, (framework, group) in enumerate(framework_view.get("frameworks", {}).items()):
        total = group.get("relationship_count", 0)
        if not total:
            body = '<p class="empty">Framework signals were detected, but no supported declarations were found.</p>'
        elif group.get("items"):
            type_groups, type_count = _framework_relationship_groups(
                group["items"], framework_index,
            )
            body = (
                f'<p class="notice">{_e(total)} relationships across '
                f'{_e(type_count)} types.</p>' + type_groups
            )
        else:
            body = '<p class="empty">Relationships were found, but details are unavailable.</p>'
        warnings = group.get("diagnostic_warnings", [])
        if warnings:
            body += '<div class="analysis-warnings"><h4>Analysis notes</h4><ul>' + "".join(
                f'<li>{_e(item.get("path", ""))}:{_e(item.get("line", ""))} '
                f'{_e(item.get("message", ""))}</li>'
                for item in warnings
            ) + '</ul></div>'
        scope = format_evidence_scope(group["scope_counts"]) if group.get("scope_counts") else ""
        framework_cards.append(
            '<details class="card framework-card"><summary><strong>'
            + _e(_framework_label(framework)) + '</strong><span>'
            + f'{_e(total)} relationships'
            + (f' · {_e(scope)}' if scope else "")
            + '</span></summary><div class="framework-content">'
            + (f'<p class="notice"><strong>Evidence scope:</strong> {_e(scope)}</p>' if scope else "")
            + '<details class="relationship-analysis"><summary>Detection and resolution details</summary><p>'
            + f'<strong>Signals:</strong> {_e(", ".join(group.get("detection_signals", [])) or "static convention")}; '
            f'Unresolved: {_e(group.get("unresolved_count", 0))}; '
            f'Ambiguous: {_e(group.get("ambiguous_count", 0))}; '
            f'Partial: {_e(group.get("partial_count", 0))}; '
            f'resolvers: {_e(", ".join(group.get("resolver_ids", [])) or "none")}</p></details>'
            + body + '</div></details>'
        )
    if framework_cards:
        framework_body = '<div class="stack framework-list">' + "".join(framework_cards) + '</div>'
    elif detected or conventions:
        framework_body = '<p class="empty">Supported framework or convention signals were detected, but no supported relationships were found.</p>'
    else:
        framework_body = '<p class="empty">No supported framework or registration conventions were detected.</p>'
    framework_total = sum(
        group.get("relationship_count", 0)
        for group in framework_view.get("frameworks", {}).values()
    )
    framework_section = (
        '<section id="framework-relationships"><h2>Framework Relationships</h2>'
        '<p>Browse framework and convention declarations that connect routes, providers, and other local symbols. '
        'These static relationships are useful investigation leads, not proof that a framework is active.</p>'
        f'<p class="notice">{_e(framework_total)} relationships across '
        f'{_e(len(framework_view.get("frameworks", {})))} framework groups.</p>'
        '<div class="card framework-guide"><h3>How to explore</h3>'
        '<p>Expand a framework to see relationship types. Open a relationship for its resolution status, declaration details, resolver, and source evidence. '
        'Use <strong>Show more</strong> to reveal additional examples.</p></div>'
        '<details class="card relationship-scope"><summary>Evidence scope and analysis limits</summary>'
        '<p>Evidence scope describes where declarations were found. Test-fixture or example evidence does not mean the analysed product runs that framework. '
        'Scope counts may overlap when a relationship has evidence in multiple scopes.</p>'
        '<p>Static syntax and bounded convention evidence only; these findings do not establish runtime activation, reachability, deployment, execution order, or a call graph. '
        'Unresolved endpoints remain explicit.</p></details>'
        + framework_body + '</section>'
    )
    framework_nav = '<a href="#framework-relationships">Framework Relationships</a>'
    architecture_topics = [
        ("arch-entry-points", "Entry points"),
        ("arch-findings", "Findings"),
        ("arch-capabilities", "Capabilities"),
        ("arch-workflows", "Workflows"),
        ("arch-architectural-flows", "Flow families"),
        ("arch-critical-components", "Critical components"),
        ("arch-hotspots", "Hotspots"),
        ("arch-execution-flows", "Execution paths"),
        ("arch-dependencies", "Dependencies"),
        ("arch-learning-path", "Suggested learning path"),
    ]
    if architecture.get("components"):
        architecture_topics.insert(1, ("arch-components", "Major components"))
    if architecture.get("layers"):
        architecture_topics.insert(2 if architecture.get("components") else 1, ("arch-layers", "Layers"))
    if relationship_cards:
        architecture_topics.append(("arch-symbol-relationships", "Symbol relationships"))
    if architecture.get("observations"):
        architecture_topics.append(("arch-observations", "Repository-specific evidence"))
    if hub["visualizations"][1]["edges"]:
        architecture_topics.append(("arch-execution-flow", "Conceptual flow diagram"))
    architecture_guide = (
        '<div class="card architecture-guide"><h3>How to use this view</h3>'
        '<p>Start with likely entry points and major components. Findings, capabilities, and flow summaries connect those pieces; '
        'source evidence and <a href="#framework-relationships">Framework Relationships</a> let you inspect why. '
        'Treat these static inferences as a guide for exploration, not a runtime trace.</p></div>'
        '<div class="section-jump" role="navigation" aria-label="Architecture topics">'
        '<strong>Jump to:</strong>'
        + "".join(f'<a href="#{anchor}">{_e(label)}</a>' for anchor, label in architecture_topics)
        + '</div>'
    )
    diagrams = [
        _diagram(item, index, component_details, group_relationships=index == 0)
        for index, item in enumerate(hub["visualizations"]) if item["edges"]
    ]
    visual_nav = '<a href="#visualizations">Visualizations</a>' if diagrams else ""
    visual_section = '<section id="visualizations"><h2>Visualizations</h2><p class="notice">Offline SVG maps generated from structured findings. Associations are inferred.</p><div class="stack">' + "".join(diagrams) + '</div></section>' if diagrams else ""
    template = Template((Path(__file__).parent / "knowledge_hub_template.html").read_text(encoding="utf-8"))
    return template.substitute(
        title=_e(overview["repository_name"]), notice=notice, overview_cards=overview_cards,
        overview_section=overview_section,
        capabilities_workflows_section=capabilities_workflows_section,
        learning_path_section=learning_path_section,
        overview_extra=overview_extra, business_nav=business_nav, business_section=business_section,
        modules_nav=modules_nav, modules_section=modules_section, visual_nav=visual_nav, visual_section=visual_section,
        api_nav=api_nav, api_section=api_section,
        defer_section=(
            '<div class="card defer"><h3>Defer initially</h3>'
            f'<p>{_e(overview["defer_guidance"])}</p><details><summary>Detected lower-priority paths</summary>'
            f'{_list(overview["defer"][:8], "")}</details></div>'
        ) if overview["defer"] else "",
        architecture_description=_e(architecture["description"] or "No architecture overview was inferred."),
        architecture_guide=architecture_guide,
        architecture_observations=(
            '<div class="block" id="arch-observations"><h2>Repository-specific evidence</h2>'
            '<p class="notice">Path and name matches suggest investigation points, not verified responsibilities.</p>'
            + _list(architecture.get("observations", []), "") + '</div>'
        ) if architecture.get("observations") else "",
        framework_nav=framework_nav, framework_section=framework_section,
        technologies=_e(", ".join(architecture["languages"] + architecture["frameworks"]) or "Not detected"),
        architectural_insights_section=architectural_insights_section,
        layers_section=layers_section, components_section=components_section, flow_section=flow_section,
        symbol_relationships_section=symbol_relationships_section,
        week=week, artifacts=artifacts,
    )
