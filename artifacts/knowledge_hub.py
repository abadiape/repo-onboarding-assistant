"""Render the portable knowledge hub from structured analysis results."""
# Explicit alias preserves the original import path.
# ruff: noqa: PLC0414
from __future__ import annotations

import re
import textwrap
from pathlib import Path
from string import Template
from typing import Any
from urllib.parse import quote

from analyzers.constants import TOP_K, TOP_K_MEDIUM, TOP_K_WIDE
from analyzers.route_display import is_django_regex_route, readable_django_pattern
from analyzers.route_facts import is_route_entry
from artifacts.escaping import escape_html as _e
from artifacts.escaping import inline_code
from artifacts.knowledge_hub_data import build_knowledge_hub as build_knowledge_hub
from artifacts.knowledge_hub_data import format_evidence_scope
from artifacts.labels import framework_label, relationship_label
from models.repository_archetype import RepositoryArchetype


_RELATIONSHIP_DISPLAY_LIMIT = 100
_LAYER_COMPONENT_LIMIT = 100
_LARGE_ARTIFACT_BYTES = 25 * 1024 * 1024


def _artifact_size(size: object) -> str:
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        return "Unavailable"
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{size} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    raise AssertionError("Unreachable artifact size unit")


def _large_artifact_warning(name: str, sizes: dict[str, int]) -> str:
    size = sizes.get(name)
    if not isinstance(size, int) or isinstance(size, bool) or size < _LARGE_ARTIFACT_BYTES:
        return ""
    return (
        f" Large file ({_artifact_size(size)}): opening it in an editor may be slow or fail; "
        "consider a streaming or command-line tool."
    )


def _artifact_size_cell(name: str, sizes: dict[str, int]) -> str:
    size = sizes.get(name)
    valid = isinstance(size, int) and not isinstance(size, bool) and size >= 0
    title = f' title="{size} bytes"' if valid else ""
    warning = (
        ' <span class="artifact-large">Large file; may be slow to open.</span>'
        if _large_artifact_warning(name, sizes) else ""
    )
    return f'<td{title}>{_e(_artifact_size(size))}{warning}</td>'


def _confidence_badge(confidence: float) -> str:
    percentage = format(confidence, ".0%")
    level = " badge-high" if int(percentage[:-1]) >= 80 else ""
    return f'<span class="badge{level}">Confidence: {_e(percentage)}</span>'


def _evidence_summary(records: list[dict[str, Any]], name_key: str) -> str:
    """Show one representative of each source type without truncating names."""
    examples: dict[str, str] = {}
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


def _entry_route(item: dict[str, Any]) -> str:
    route = item.get("route")
    if not route:
        return ""
    if is_django_regex_route(item):
        readable = readable_django_pattern(route)
        if readable is not None:
            return (
                f'<p><strong>Route pattern:</strong> <code>{_e(readable)}</code></p>'
                '<p class="notice">Simplified declaration; matching constraints and parent prefixes are not shown. '
                'Square brackets indicate an optional segment.</p>'
                f'<details><summary>Original regular expression</summary><p><code>{_e(route)}</code></p></details>'
            )
        return (
            f'<p><strong>Route regular expression:</strong> <code>{_e(route)}</code></p>'
            '<p class="notice">This declaration may be partial; inspect its source for matching constraints.</p>'
        )
    return f'<p><strong>Route:</strong> <code>{_e(route)}</code></p>'


def _architecture_layer_card(
    layer: dict[str, Any], components_by_id: dict[str, dict[str, Any]], has_artifact: bool,
    artifact_sizes: dict[str, int],
) -> str:
    ids = layer.get("components", [])
    members = [components_by_id[item] for item in ids if item in components_by_id]
    generated_description = " ".join(
        f'{item["name"]}: {item["description"]}'
        + (f' Example: {item["locations"][0]}.' if item.get("locations") else "")
        for item in members
    )
    if not members or len(members) != len(ids) or layer["description"] != generated_description:
        body = f'<p>{_e(layer["description"])}</p>'
    else:
        def component_list(items: list[dict[str, Any]]) -> str:
            return '<ul class="layer-components">' + "".join(
                f'<li><strong>{_e(item["name"])}</strong> — {_e(item["description"])}'
                + (f' <span>Example: <code>{_e(item["locations"][0])}</code>.</span>'
                   if item.get("locations") else "")
                + '</li>' for item in items
            ) + '</ul>'

        visible = members[:_LAYER_COMPONENT_LIMIT]
        body = component_list(visible[:TOP_K])
        if len(visible) > 5:
            body += (
                f'<details class="layer-more"><summary>Show {len(visible) - 5} more components</summary>'
                + component_list(visible[5:]) + '</details>'
            )
        if len(members) > len(visible):
            reference = (
                'Full layer details are in <a href="architecture_map.json"><code>architecture_map.json</code></a>.'
                + _large_artifact_warning("architecture_map.json", artifact_sizes)
                if has_artifact else "Full layer details are not available in this report."
            )
            body += f'<p class="notice">This report includes {len(visible)} of {len(members)} components. {reference}</p>'
    return f'<article class="card"><h3>{_e(layer["name"])}</h3>{body}</article>'


def _relationship_limit_notice(
    shown: int, total: int, artifact: str | None, field: str, sizes: dict[str, int],
) -> str:
    if total <= shown:
        return ""
    reference = (
        f'The complete relationship data is in <a href="{quote(artifact, safe="")}" download>{_e(artifact)}</a>'
        + (f' under <code>{_e(field)}</code>.' if artifact == "repository_knowledge.json" else ".")
        + _large_artifact_warning(artifact, sizes)
        if artifact else "Complete relationship data is not available in this report."
    )
    return f'<p class="notice">This report includes {shown} of {total} relationships. {reference}</p>'


def _framework_relationship_groups(
    items: list[dict[str, Any]], framework_index: int, artifact: str | None,
    artifact_sizes: dict[str, int],
) -> tuple[str, int, bool]:
    grouped_items: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        grouped_items.setdefault(item["relationship_type"], []).append(item)

    groups = []
    has_more = False
    for type_index, relationship_type in enumerate(sorted(grouped_items)):
        entries = []
        group_items = grouped_items[relationship_type]
        for item_index, item in enumerate(group_items[:_RELATIONSHIP_DISPLAY_LIMIT]):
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
                + '<strong>' + _e(relationship_label(relationship_type, plural=True)) + ':</strong> '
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
            has_more = True
            button = (
                f'<button type="button" class="relationship-disclosure" hidden '
                f'aria-expanded="false" aria-controls="{list_id}">'
                f'Show {len(entries) - 5} more</button>'
            )
        groups.append(
            '<details class="relationship-type-group" open><summary>'
            + f'{_e(relationship_label(relationship_type, plural=True))} ({len(group_items)})</summary>'
            + f'<ul id="{list_id}">{"".join(entries)}</ul>{button}'
            + _relationship_limit_notice(
                len(entries), len(group_items), artifact,
                f"framework_relationships_by_type.{relationship_type}", artifact_sizes,
            )
            + '</details>'
        )
    return "".join(groups), len(groups), has_more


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
        paths: list[dict[str, Any]] = []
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


def _source_location_list(locations: list[str]) -> str:
    return ('<ul class="source-location-list">'
            + "".join(f'<li><code>{_e(location)}</code></li>' for location in locations)
            + '</ul>')


def _architecture_observations(observations: list[str], entry_points: list[str]) -> str:
    entry_observation = "Potential entry points: " + ", ".join(entry_points) + "."
    return "<ul>" + "".join(
        '<li>Potential entry points:' + _source_location_list(entry_points) + '</li>'
        if entry_points and observation == entry_observation
        else f"<li>{_e(observation)}</li>"
        for observation in observations
    ) + "</ul>"


def _architecture_learning_step(item: dict[str, Any]) -> str:
    items = item.get("detail_items", [])
    if len(items) < 2:
        return _e(item["detail"])
    suffix = item["detail_suffix"].strip()
    return (
        inline_code(item["detail_prefix"].rstrip(":") + ":")
        + '<ul class="source-location-list">'
        + "".join(f"<li>{inline_code(value)}</li>" for value in items)
        + '</ul>'
        + (inline_code(suffix) if suffix != "." else "")
    )


def _example_locations(locations: list[str]) -> str:
    examples = locations[:2]
    if not examples:
        return ""
    if len(examples) == 1:
        return f'<p><strong>Example locations:</strong> <code>{_e(examples[0])}</code></p>'
    return '<p><strong>Example locations:</strong></p>' + _source_location_list(examples)


def _representative_path(steps: list[str], label: str) -> str:
    if not steps:
        return ""
    return (
        f'<p><strong>{_e(label)}:</strong></p><ol class="representative-path">'
        + "".join(f'<li><code>{_e(step)}</code></li>' for step in steps)
        + '</ol>'
    )


def _representative_identity(flow: dict[str, Any]) -> tuple[str, ...] | None:
    path = flow.get("representative_path", [])
    if not path:
        return None
    identities: set[tuple[str, ...]] = set()
    for evidence in flow.get("evidence_paths", []):
        matched: list[str | None] = []
        for step in evidence.get("steps", []):
            if len(matched) < len(path) and step.get("symbol", "").strip() == path[len(matched)]:
                matched.append(step.get("symbol_id"))
        if len(matched) == len(path):
            if not all(matched):
                return None
            identities.add(tuple(identity for identity in matched if identity is not None))
    return next(iter(identities)) if len(identities) == 1 else None


def _distinct_representative_flows(
    flows: list[dict[str, Any]], *, match_details: bool = False,
) -> list[dict[str, Any]]:
    identities = [_representative_identity(flow) for flow in flows]
    distinct: list[dict[str, Any]] = []
    for index, flow in enumerate(flows):
        identity = identities[index]
        if identity is None:
            distinct.append(flow)
            continue
        is_duplicate = False
        for other_index, other in enumerate(flows):
            other_identity = identities[other_index]
            if (
                index != other_index
                and flow.get("title") == other.get("title")
                and flow.get("purpose") == other.get("purpose")
                and (not match_details or (
                    flow.get("activities") == other.get("activities")
                    and flow.get("family_size") == other.get("family_size")
                ))
                and len(other.get("representative_path", [])) >= len(flow["representative_path"])
                and other.get("representative_path", [])[-len(flow["representative_path"]):]
                    == flow["representative_path"]
                and other_identity is not None
                and other_identity[-len(identity):] == identity
                and (len(other_identity) > len(identity) or other_index < index)
            ):
                is_duplicate = True
                break
        if not is_duplicate:
            distinct.append(flow)
    return distinct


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
    architecture = hub["architecture"]
    technical = "repository_archetype" in hub and hub["repository_archetype"]["archetype"] != RepositoryArchetype.BUSINESS_APPLICATION.value
    artifact_sizes = hub.get("artifact_sizes", {})
    route_entries = [
        item for item in architecture.get("entry_points", [])
        if is_route_entry(item)
    ]
    summary = human_overview.get("summary", "")
    purpose = human_overview.get("purpose", "") or summary or overview["purpose"]
    summary_paragraph = (
        f'<p>{_e(summary)}</p>' if summary and summary.casefold() not in purpose.casefold() else ""
    )
    overview_section = (
        '<section id="overview"><h2>Repository Guide</h2><div class="card">'
        f'{summary_paragraph}<p><strong>Purpose:</strong> {_e(purpose)}</p>'
        + (f'<p><strong>Primary workflow:</strong> {_e(human_overview["primary_workflow"])}</p>'
           if human_overview.get("primary_workflow") not in (None, "", "Not identified") else "")
        + (f'<p><strong>Primary capability:</strong> {_e(human_overview["primary_capability"])}</p>'
           if human_overview.get("primary_capability") not in (None, "", "Not identified") else "")
        + (f'<p><strong>Detected technologies:</strong> {_e(", ".join(dict.fromkeys(architecture.get("frameworks", []) + architecture.get("languages", []))))}</p>'
           if architecture.get("frameworks") or architecture.get("languages") else "")
        + (f'<p><strong>Static route declarations:</strong> {len(route_entries)} '
           f'in {_e(", ".join(sorted({item["file"] for item in route_entries})))}</p>'
           if route_entries else "")
        + '<p><a href="#learning-path">Start the learning path</a></p></div>'
    )
    readme_features = hub.get("readme_features", {})
    readme_items = readme_features.get("items", [])
    if any(item.get("source_leads") for item in readme_items):
        def feature_card(item: dict[str, Any]) -> str:
            leads = item.get("source_leads", [])
            return (
                f'<article class="card"><h4>{_e(item["title"])}</h4>'
                + (f'<p>{_e(item["description"])}</p>' if item.get("description") else "")
                + f'<p class="notice">README claim: <code>{_e(item["path"])}:{_e(item["line"])}</code> · Unverified</p>'
                + ('<p><strong>Related source leads (matched by name):</strong></p><ul>'
                   + "".join(
                       f'<li><code>{_e(lead["symbol"])}</code> — '
                       f'<code>{_e(lead["path"])}:{_e(lead["line"])}</code></li>'
                       for lead in leads
                   ) + '</ul>' if leads else '<p>No related source-name match found.</p>')
                + '</article>'
            )

        supported_leads = [item for item in readme_items if item.get("source_leads")]
        unmatched = [item for item in readme_items if not item.get("source_leads")]
        overview_section += (
            '<div class="block" id="readme-features"><h3>README feature claims</h3>'
            '<p class="notice">These are the repository’s own claims, not verified behavior. '
            'Source-name matches are investigation leads and do not establish that a claim is implemented, '
            'complete, active, or applicable to this repository.</p>'
            + ('<div class="grid">' + "".join(feature_card(item) for item in supported_leads[:TOP_K]) + '</div>'
               if supported_leads else "")
            + (f'<details class="block"><summary>Show {len(supported_leads) - 5} more claims with source leads</summary>'
               '<div class="grid">' + "".join(feature_card(item) for item in supported_leads[5:]) + '</div></details>'
               if len(supported_leads) > 5 else "")
            + (f'<details class="block"><summary>Unverified claims without source-name matches ({len(unmatched)})</summary>'
               '<div class="grid">' + "".join(feature_card(item) for item in unmatched) + '</div></details>'
               if unmatched else "")
            + (f'<p class="notice">{_e(readme_features["omitted"])} additional README claims are not shown.</p>'
               if readme_features.get("omitted") else "")
            + ('<p class="notice">Only the first 200,000 characters of the README were analyzed for feature claims.</p>'
               if readme_features.get("read_truncated") else "")
            + '</div>'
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
    route_content = (
        '<div class="block"><h3>Observed API route declarations</h3>'
        '<p>Static declarations; routes may be partial and do not establish runtime behavior.</p>'
        '<ul>' + "".join(
            '<li><code>' + _e(", ".join(item.get("http_methods", [])) or "Method not inferred")
            + ' ' + _e(item.get("route") or "Path not inferred") + '</code> — '
            + _e(item["symbol"]) + ' (<code>' + _e(item["file"]) + '</code>)</li>'
            for item in route_entries
        ) + '</ul><p><a href="#arch-entry-points">Explore entry point evidence in Architecture &amp; Evidence</a></p></div>'
    ) if route_entries else ""
    capabilities_content = (
        '<div class="block" id="core-concepts"><h3>Capabilities</h3>'
        '<p>Capabilities describe what the repository can do.</p><div class="stack">'
        + "".join(concept_cards)
        + '</div>'
        + (f'<div class="block">{"<h3>More Capabilities</h3>" if concept_cards else ""}'
           f'<div class="stack">{additional_capabilities}</div></div>'
           if additional_capabilities else "")
        + ('<p><a href="#arch-capabilities">See capability evidence in Architecture &amp; Evidence</a></p>'
           if hub["architecture"].get("architectural_capabilities") else "")
        + '</div>'
    ) if concept_cards or additional_capabilities else ""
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
    deferred_areas = onboarding.get("ignore_for_now", [])
    learning_path_section = (
        '<section id="learning-path"><h2>Learning Path</h2>'
        + (f'<p>{_e(guide["rationale"])}</p>' if guide.get("rationale") else "")
        + (('<div class="card"><h3>Before you begin</h3><ul>'
            + "".join(f'<li><strong>{_e(item["title"])}</strong><p>{_e(item["explanation"])}</p></li>'
                      for item in starting_advice) + '</ul></div>') if starting_advice else "")
        + '<div class="stack">'
        + ("".join(
            f'<article class="card"><h3>Stage {index}: {_e(stage["title"])}</h3>'
            f'<p>{inline_code(stage["objective"])}</p>'
            + "".join(f'<p>{_e(text)}</p>' for text in stage_guidance.get(index - 1, []))
            + (f'<strong>Read:</strong>{reading_list(stage["recommended_files"])}'
               if stage["recommended_files"] else "")
            + f'<p><strong>Outcome:</strong> {_e(stage["expected_outcome"])}</p></article>'
            for index, stage in enumerate(stages, 1)
        ) or '<p class="empty">No evidence-backed learning stages were inferred.</p>')
        + '</div>'
        + (f'<div class="block"><h2>Additional Files</h2>{reading_list(additional_files)}</div>'
           if additional_files else "")
        + ('<h2>Ignore For Now</h2><p>Revisit these areas when your task requires them.</p>'
           + _list([f'{item["path"]}: {item["reason"]}' for item in deferred_areas], "")
           if deferred_areas else "")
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
    static_flows = _distinct_representative_flows(architecture.get("architectural_flows", []))
    static_flow_content = (
        '<div class="block"><h3>Representative static call paths</h3>'
        '<p>These are resolved calls, not runtime traces or complete workflows.</p><div class="stack">'
        + "".join(
            f'<article class="card"><h4>{_e(item["title"])}</h4>'
            f'<p>{_e(item["purpose"])}</p>'
            + _representative_path(item.get("representative_path", []), "Path")
            + '</article>' for item in static_flows[:TOP_K]
        )
        + '</div><p><a href="#arch-architectural-flows">Explore representative static call paths in Architecture &amp; Evidence</a></p></div>'
    ) if static_flows else ""
    workflow_content = (
        '<div class="block" id="workflows"><h3>Workflows</h3>'
        '<p>Workflows bring capabilities together to accomplish larger activities.</p><div class="stack">'
        + "".join(human_workflow_cards)
        + '</div><p><a href="#arch-workflows">Explore workflow evidence in Architecture &amp; Evidence</a></p>'
        + '</div>'
    ) if human_workflow_cards else ""
    findings_content = (
        '<div class="block" id="workflow-findings"><h3>Other Important Findings</h3><div class="stack">'
        + "".join(f'<article class="card"><h4>{_e(item["title"])}</h4><p>{_e(item["explanation"])}</p></article>'
                  for item in remaining_findings) + '</div></div>'
    ) if remaining_findings else ""
    topics = (
        ('<a href="#core-concepts">Capabilities</a>' if capabilities_content else "")
        + ('<a href="#workflows">Workflows</a>' if workflow_content else "")
    )
    content = capabilities_content + route_content + workflow_content + findings_content + static_flow_content
    if hub["workflows"] and not technical:
        content += (
            '<div class="block"><h3>Business workflow leads</h3>'
            '<p>These are heuristic associations between capabilities, domains, and modules, '
            'not verified execution sequences. '
            '<a href="#business-workflows">Explore business workflow leads</a> in the Business view.</p></div>'
        )
    capabilities_workflows_section = (
        '<section id="capabilities-workflows"><h2>Capabilities &amp; Workflows</h2>'
        + ('<p>These are inferred from static evidence, not observed runtime execution.</p>'
           if content else '<p class="empty">No capability or workflow evidence was inferred.</p>')
        + (('<div class="section-jump" role="navigation" aria-label="Capabilities and workflows topics">'
            '<strong>Jump to:</strong>' + topics + '</div>') if topics else "")
        + content + '</section>'
    )
    focus = _list(overview["business_focus"], "No business focus inferred; confirm priorities with a maintainer.")
    starts = _list(overview["starting_areas"], "Ask a maintainer for the most important workflow.", ordered=True)
    modules = hub["critical_modules"]
    supporting_only = bool(modules) and all(item["tier"] == "Supporting" for item in modules)
    modules_title = "Module Candidates" if supporting_only else "Critical Modules"
    modules_notice = (
        "No business-domain matches were inferred; these candidates are not established priorities. "
        "Select a module to inspect its location and guidance. Up to ten are shown."
        if supporting_only else
        "Select a module for its inferred role and onboarding recommendation. "
        "Rankings are heuristic and may include supporting modules. Up to ten are shown."
    )
    module_name_counts: dict[str, int] = {}
    for item in modules:
        key = item["name"].casefold()
        module_name_counts[key] = module_name_counts.get(key, 0) + 1
    top_module_names = []
    for item in modules[:4]:
        name = item["name"]
        if module_name_counts[name.casefold()] > 1:
            path = item["path"].replace("\\", "/")
            qualifier = path.split("/app/code/", 1)[-1] if "/app/code/" in path else path
            name = f"{name} ({qualifier})"
        top_module_names.append(name)
    top_modules = _list(top_module_names, "No custom modules identified.")
    domain_cards = "".join(
        '<article class="card">'
        f'<h3>{_e(item["name"])}</h3><p>{_e(item["description"])}</p>'
        f'<p><strong>Why it matters:</strong> {_e(item["rationale"])}</p>'
        f'<p><strong>Estimated impact:</strong> {_e(item["business_impact"])}</p>'
        + (f'<p><strong>Start with:</strong> {_e(item["starting_module"])}</p>'
           if item["starting_module"] else
           f'<p><strong>Start with:</strong> <code>{_e(item["source_locations"][0])}</code> '
           '(matched by path name; confirm relevance).</p>'
           if item.get("source_locations") else "")
        + (f'<p><strong>Learning order:</strong> {_e(", ".join(item["learning_order"][:TOP_K]))}</p>'
           if item["learning_order"] else "")
        + ('<p><strong>Related source files:</strong></p>'
           + _source_location_list(item["source_locations"][1:])
           if len(item.get("source_locations", [])) > 1 else "")
        + '</article>' for item in hub["business_domains"]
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
    components_by_id = {item["id"]: item for item in architecture["components"] if item.get("id")}
    layers = "".join(
        _architecture_layer_card(
            item, components_by_id, "architecture_map.json" in hub.get("artifacts", []), artifact_sizes,
        )
        for item in architecture["layers"]
    ) or '<p class="empty">No architectural layers were inferred.</p>'
    components = "".join(
        f'<article class="card"><h3>{_e(item["name"])}</h3><p>{_e(item["description"])}</p>'
        + _example_locations(item.get("locations", []))
        + '</article>'
        for item in architecture["components"][:TOP_K_WIDE]
    ) or '<p class="empty">No major components were inferred.</p>'
    if len(architecture["components"]) > 12:
        reference = (
            'See all components and their relationships in '
            '<a href="architecture_map.json"><code>architecture_map.json</code></a>, '
            'also available in Artifact Explorer.'
            + _large_artifact_warning("architecture_map.json", artifact_sizes)
            if "architecture_map.json" in hub.get("artifacts", [])
            else "The complete architecture map is not available in this report."
        )
        components += f'<p class="notice">Showing 12 of {len(architecture["components"])} components. {reference}</p>'
    week = "".join(
        f'<article class="card day"><span>{"Step" if technical else "Day"} {index}</span><div>'
        f'<h3>{_e(day["title"])}</h3><p>{inline_code(day["detail"])}</p></div></article>'
        for index, day in enumerate(days, 1)
    )
    workflows = "".join(
        f'<article class="card"><h3>{_e(item["name"])}</h3><p>{_e(item["purpose"])}</p>'
        f'<p><strong>Associated domains:</strong> {_e(", ".join(item["domains"]) or "Not inferred")}</p>'
        + (f'<p><strong>Modules:</strong> {_e(", ".join(item["modules"][:TOP_K]))}</p>'
           if item["modules"] else "")
        + '</article>'
        for item in hub["workflows"]
    ) or '<p class="empty">No actionable business workflows were inferred.</p>'
    descriptions = hub.get("artifact_descriptions", {})
    artifact_rows = "".join(
        '<tr>'
        f'<th scope="row"><a href="{quote(name, safe="")}">{_e(name)}</a></th>'
        f'<td>{_e(descriptions.get(name) or "Description unavailable.")}</td>'
        + _artifact_size_cell(name, artifact_sizes) + '</tr>'
        for name in hub["artifacts"]
    )
    artifacts = (
        '<div class="artifact-table-container"><table class="artifact-list">'
        '<thead><tr><th scope="col">File</th><th scope="col">Description</th>'
        '<th scope="col">Size</th></tr></thead>'
        f'<tbody>{artifact_rows}</tbody></table></div>'
        if artifact_rows else '<p class="empty">No artifacts are available.</p>'
    )
    classification = hub.get("repository_archetype")
    classification_card = ""
    if classification and classification["archetype"] != "unknown":
        name = classification["archetype"].replace("_", " ").title()
        classification_card = (
            '<article class="card"><h3>Inferred archetype:</h3>'
            f'<p class="archetype-result"><strong>{_e(name)}</strong></p>'
            f'<p>Heuristic confidence: {_e(classification["confidence"])}</p>'
            + (_list(classification["evidence"], "") if classification["evidence"] else "")
            + '</article>'
        )
    if technical:
        topics = hub.get("technical_topics", [])
        focus_cards = []
        seen_evidence_paths: set[str] = set()
        for item in topics:
            description = item.get("description", "")
            inline_evidence = set(re.findall(r"\(([^()\s]+:\d+)\)", description))
            evidence = [
                value for value in item["evidence"]
                if value not in inline_evidence
                and re.sub(r":\d+$", "", value) not in seen_evidence_paths
            ]
            if evidence or description:
                focus_cards.append(
                    f'<article class="card"><h3>{_e(item["title"])}</h3>'
                    + (f'<p>{_e(description)}</p>' if description else "")
                    + (_list(evidence, "") if evidence else "")
                    + '</article>'
                )
            seen_evidence_paths.update(
                re.sub(r":\d+$", "", value) for value in item["evidence"]
            )
        entry_points = architecture.get("entry_points", [])
        route_summary = ""
        if route_entries:
            route_summary = (
                f'<article class="card"><h3>Detected API routes</h3>'
                f'<p>{len(route_entries)} static route declarations; paths may be partial.</p>'
                + _list([
                    f'{", ".join(item.get("http_methods", [])) or "Method not inferred"} '
                    f'{item.get("route") or "Path not inferred"} — {item["symbol"]} ({item["file"]})'
                    for item in route_entries[:TOP_K]
                ], "")
                + '<p><a href="#arch-entry-points">Explore all detected routes</a></p></article>'
            )
        elif entry_points:
            route_summary = (
                '<article class="card"><h3>Detected entry points</h3>'
                + _list([f'{item["symbol"]} ({item["file"]})' for item in entry_points[:TOP_K]], "")
                + '<p><a href="#arch-entry-points">Explore entry point evidence</a></p></article>'
            )
        overview_cards = (
            f'<article class="card"><h3>Learning path</h3><p><strong>Start:</strong> {_e(days[0]["title"])}</p>'
            '<a href="#week">See the learning plan</a></article>' + route_summary
        )
        business_nav = ""
        business_section = ""
        notice = "Classification and relationships are heuristic; confirm them with maintainers."
        overview_extra = f'<div class="grid block">{classification_card}{"".join(focus_cards)}</div>' if classification_card or focus_cards else ""
    else:
        notice = "Inferred from repository evidence, not a runtime or business assessment. Confirm priorities and ownership with maintainers."
        overview_cards = (
            (f'<article class="card"><h3>Business focus</h3>{focus}</article>' if overview["business_focus"] else "")
            + (f'<article class="card"><h3>{"Module candidates" if supporting_only else "Critical modules"}</h3>{top_modules}</article>' if modules else "")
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
            + (f'<div class="block" id="business-workflows"><h2>Workflows</h2><div class="grid">{workflows}</div></div>' if hub["workflows"] else "")
            + '</section>'
        ) if hub["business_domains"] or hub["workflows"] else ""
        if not business_section:
            business_nav = ""
    modules_nav = f'<a href="#modules">{modules_title}</a>' if modules else ""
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
        f'<section id="modules"><h2>{modules_title}</h2><p class="notice">{modules_notice}</p>'
        f'<div class="stack">{module_cards}</div></section>'
    ) if modules else ""
    flow_section = (
        f'<div class="block" id="arch-execution-flow"><h2>Execution Flow</h2><p class="notice">A conceptual path based on inferred relationships, not a runtime trace. Open the legend to inspect role definitions and evidence.</p>{_diagram(hub["visualizations"][1], 10, component_details)}</div>'
    ) if hub["visualizations"][1]["edges"] else ""
    entry_point_cards = "".join(
        '<article class="card"><h3>' + _e(item["type"]) + '</h3>'
        f'<p><strong>Symbol:</strong> {_e(item["symbol"])}</p>'
        f'<p><strong>File:</strong> {_e(item["file"])}</p>'
        + _entry_route(item)
        + (f'<p><strong>Methods:</strong> {_e(", ".join(item["http_methods"]))}</p>' if item.get("http_methods") else "")
        + (f'<p><strong>Framework:</strong> {_e(item["framework"])}</p>' if item.get("framework") else "")
        + '</article>'
        for item in architecture.get("entry_points", [])[:TOP_K_WIDE]
    )
    critical_component_cards = "".join(
        '<article class="card"><h3>' + _e(item["symbol"]) + '</h3>'
        + (f'<p><strong>File:</strong> {_e(item["file"])}</p>' if item.get("file") else "")
        + f'<p>{_e(item["reason"])}</p></article>'
        for item in architecture.get("critical_components", [])[:TOP_K_MEDIUM]
    )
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
    )
    resolved_flow_cards = _execution_flow_cards(
        architecture.get("resolved_execution_flows", [])[:TOP_K_WIDE]
    )
    all_architectural_flows = architecture.get("architectural_flows", [])
    displayed_architectural_flows = _distinct_representative_flows(
        all_architectural_flows, match_details=True,
    )
    architectural_flow_notice = ""
    if len(displayed_architectural_flows) < len(all_architectural_flows):
        architectural_flow_notice = (
            ' Similar summaries are omitted. Full flow-family evidence is in '
            '<a href="architectural_flows.json"><code>architectural_flows.json</code></a>.'
            + _large_artifact_warning("architectural_flows.json", artifact_sizes)
            if "architectural_flows.json" in hub.get("artifacts", [])
            else ' Similar summaries are omitted; full flow-family evidence is not available in this report.'
        )
    architectural_flow_cards = "".join(
        f'<article class="card"><h3>{_e(item["title"])}</h3>'
        f'<p>{_e(item["purpose"])}</p>'
        f'<p><strong>Activities:</strong> {_e(", ".join(item["activities"]) or "None identified")}</p>'
        f'<p><strong>Evidence:</strong> {_e(item["family_size"])} execution paths</p>'
        + _representative_path(item["representative_path"], "Representative path")
        + '</article>'
        for item in displayed_architectural_flows
    )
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
    )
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
    )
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
    )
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
        + _large_artifact_warning("entry_points.json", artifact_sizes)
        if entry_point_count > 12 else ""
    )
    execution_flow_count = len(architecture.get("resolved_execution_flows", []))
    execution_flow_notice = ""
    if execution_flow_count > 12:
        reference = (
            '<strong>Full list:</strong> <a href="execution_flows.json"><code>execution_flows.json</code></a>.'
            + _large_artifact_warning("execution_flows.json", artifact_sizes)
            if "execution_flows.json" in hub.get("artifacts", [])
            else "The full list is not available in this report."
        )
        execution_flow_notice = f'<p class="notice">Showing 12 of {execution_flow_count} execution paths. {reference}</p>'
    critical_component_count = len(architecture.get("critical_components", []))
    critical_component_notice = (
        f" Showing 10 of {critical_component_count}; see architectural_hotspots.json for the full list."
        + _large_artifact_warning("architectural_hotspots.json", artifact_sizes)
        if critical_component_count > 10 else ""
    )
    architecture_learning = (
        '<ol>' + "".join(
            f'<li><strong>{_e(item["title"])}</strong> — {_architecture_learning_step(item)}</li>'
            for item in learning_steps
        ) + '</ol>'
    )
    has_dependencies = any(
        dependency_overview.get(key)
        for key in (
            "frameworks", "data_stores", "external_dependencies", "component_count",
            "relationship_count", "resolved_call_count", "total_call_count",
        )
    )
    insight_sections = [
        ("arch-entry-points", "Entry points", bool(entry_point_cards),
        '<div class="block" id="arch-entry-points"><h2>Entry Points</h2>'
        '<p class="notice">Potential places where execution can begin, such as routes, commands, or public APIs. '
        'Detected statically from framework relationships, Python declarations, and repository conventions.'
        f'{_e(entry_point_notice)}</p>'
        f'<div class="grid">{entry_point_cards}</div></div>'),
        ("arch-findings", "Findings", bool(finding_cards),
        '<div class="block" id="arch-findings"><h2>Architectural Findings</h2>'
        '<p class="notice">Evidence-backed explanations of existing workflows. Confidence is a heuristic, not a probability or ranking. '
        'See architectural_findings.json for full evidence and reasoning.'
        + _large_artifact_warning("architectural_findings.json", artifact_sizes) + '</p>'
        f'<div class="grid">{finding_cards}</div></div>'),
        ("arch-capabilities", "Capabilities", bool(capability_cards),
        '<div class="block" id="arch-capabilities"><h2>Architectural Capabilities</h2>'
        '<p class="notice">Repository capabilities inferred from multiple kinds of evidence. Confidence is a heuristic, not a probability.</p>'
        f'<div class="grid">{capability_cards}</div></div>'),
        ("arch-workflows", "Workflows", bool(workflow_cards),
        '<div class="block" id="arch-workflows"><h2>Domain Workflows</h2>'
        '<p class="notice">Summaries of how repository capabilities may combine into larger activities, based on linked evidence. '
        'Confidence is a heuristic, not a probability.</p>'
        f'<div class="grid">{workflow_cards}</div></div>'),
        ("arch-architectural-flows", "Flow families", bool(architectural_flow_cards),
        '<div class="block" id="arch-architectural-flows"><h2>Architectural Flows</h2>'
        '<p class="notice">Heuristic summaries of resolved static call paths, not runtime traces. '
        'Activities describe a representative path, not a sequence across all evidence.'
        + architectural_flow_notice + '</p>'
        f'<div class="grid">{architectural_flow_cards}</div></div>'),
        ("arch-critical-components", "Critical components", bool(critical_component_cards),
        '<div class="block" id="arch-critical-components"><h2>Critical Components</h2>'
        + (f'<p class="notice">{_e(critical_component_notice)}</p>' if critical_component_notice else "")
        + f'<div class="grid">{critical_component_cards}</div></div>'),
        ("arch-hotspots", "Hotspots", bool(hotspot_cards),
        '<div class="block" id="arch-hotspots"><h2>Architectural Hotspots</h2>'
        '<p class="notice">Fan-in, fan-out, and reachability count resolved static symbol relationships. '
        'These are prioritization signals, not measured runtime importance.</p>'
        f'<div class="grid">{hotspot_cards}</div></div>'),
        ("arch-execution-flows", "Execution paths", bool(architecture.get("resolved_execution_flows")),
        '<div class="block" id="arch-execution-flows"><h2>Main Execution Flows</h2>'
        '<p class="notice">Resolved static call paths; not runtime traces or guaranteed business order.</p>'
        + execution_flow_notice +
        '<p class="notice">Paths from the same entry point share their common starting steps; expand each path to see where it continues.</p>'
        f'<div class="stack">{resolved_flow_cards}</div></div>'),
        ("arch-dependencies", "Dependencies", has_dependencies,
         f'<div class="block" id="arch-dependencies"><h2>Dependency Overview</h2><article class="card">{dependency_text}</article></div>'),
        ("arch-learning-path", "Suggested learning path", bool(learning_steps),
         f'<div class="block" id="arch-learning-path"><h2>Suggested Learning Path</h2><article class="card">{architecture_learning}</article></div>'),
    ]
    architectural_insights_section = "".join(
        section for _, _, present, section in insight_sections if present
    )
    layers_section = f'<div class="block" id="arch-layers"><h2>Architectural Layers</h2><div class="grid">{layers}</div></div>' if architecture["layers"] else ""
    components_section = f'<div class="block" id="arch-components"><h2>Major Components</h2><div class="grid">{components}</div></div>' if architecture["components"] else ""
    relationship_artifact = next(
        (name for name in ("repository_knowledge.json", "knowledge_hub.json")
         if name in hub.get("artifacts", [])),
        None,
    )
    relationship_cards = []
    symbol_relationships_have_more = False
    for group_index, (key, group) in enumerate(hub.get("symbol_relationships", {}).items()):
        if not group["count"]:
            continue
        rows = []
        for item_index, item in enumerate(group["items"][:_RELATIONSHIP_DISPLAY_LIMIT]):
            relationship_evidence = item["evidence"][0] if item["evidence"] else None
            evidence_text = (
                f'<p><strong>Evidence:</strong> <code>{_e(relationship_evidence["path"])}:{_e(relationship_evidence["line"])}</code> '
                f'({_e(relationship_evidence["detector"])})</p>'
                f'<p><strong>Source excerpt:</strong> <code>{_e(relationship_evidence["extract"])}</code></p>'
                if relationship_evidence else '<p>Evidence unavailable.</p>'
            )
            status = "observed syntax" if item["direct_observation"] else "inferred"
            rows.append(
                f'<li class="symbol-relationship" data-relationship-index="{item_index}">'
                f'<p><strong>From:</strong> <code>{_e(item["source_name"])}</code></p>'
                f'<p><strong>To:</strong> <code>{_e(item["target_name"])}</code></p>'
                f'<p class="notice">{_e(status)}, confidence {_e(item["confidence"])}</p>'
                + evidence_text + '</li>'
            )
        list_id = f"symbol-relationships-{group_index}"
        button = (
            f'<button type="button" class="relationship-disclosure" hidden '
            f'aria-expanded="false" aria-controls="{list_id}">'
            f'Show {len(rows) - 5} more</button>'
            if len(rows) > 5 else ""
        )
        symbol_relationships_have_more |= bool(button)
        relationship_cards.append(
            f'<details class="card symbol-relationship-group"><summary><h3>{_e(key.title())} '
            f'({_e(group["count"])})</h3></summary>'
            + f'<ul id="{list_id}">' + "".join(rows) + f"</ul>{button}"
            + _relationship_limit_notice(len(rows), group["count"], relationship_artifact, key, artifact_sizes)
            + '</details>'
        )
    symbol_relationships_section = (
        '<div class="block" id="arch-symbol-relationships"><h2>Symbol Relationship Evidence</h2>'
        '<p class="notice">Static observations and inferred associations, not runtime activation or test coverage. '
        'Unresolved names remain unresolved. Expand a relationship type to see its evidence.'
        + (' Five examples are shown initially; use Show more for additional examples.'
           if symbol_relationships_have_more else "")
        + '</p>'
        '<div class="grid">' + "".join(relationship_cards) + '</div></div>'
    ) if relationship_cards else ""
    framework_cards = []
    framework_relationships_have_more = False
    framework_relationships_have_items = False
    framework_view = hub.get("framework_relationships", {})
    detected = framework_view.get("detected_frameworks", [])
    conventions = framework_view.get("detected_conventions", [])
    for framework_index, (framework, group) in enumerate(framework_view.get("frameworks", {}).items()):
        total = group.get("relationship_count", 0)
        if not total:
            body = '<p class="empty">Framework signals were detected, but no supported declarations were found.</p>'
        elif group.get("items"):
            type_groups, type_count, has_more = _framework_relationship_groups(
                group["items"], framework_index, relationship_artifact, artifact_sizes,
            )
            framework_relationships_have_items = True
            framework_relationships_have_more |= has_more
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
            + _e(framework_label(framework)) + '</strong><span>'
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
    framework_group_count = len(framework_view.get("frameworks", {}))
    framework_group_label = "group" if framework_group_count == 1 else "groups"
    framework_guide = (
        '<div class="card framework-guide"><h3>How to explore</h3>'
        '<p>Expand a framework to see relationship types. Open a relationship for its resolution status, declaration details, resolver, and source evidence.'
        + (' Use <strong>Show more</strong> to reveal additional examples within a relationship type.'
           if framework_relationships_have_more else "")
        + '</p></div>'
    ) if framework_relationships_have_items else ""
    framework_section = (
        '<section id="framework-relationships"><h2>Framework Relationships</h2>'
        '<p>Browse framework and convention declarations that connect routes, providers, and other local symbols. '
        'These static relationships are useful investigation leads, not proof that a framework is active.</p>'
        f'<p class="notice">{_e(framework_total)} relationships across '
        f'{_e(framework_group_count)} framework {framework_group_label}.</p>'
        + framework_guide +
        '<details class="card relationship-scope"><summary>Evidence scope and analysis limits</summary>'
        '<p>Evidence scope describes where declarations were found. Test-fixture or example evidence does not mean the analysed product runs that framework. '
        'Scope counts may overlap when a relationship has evidence in multiple scopes.</p>'
        '<p>Static syntax and bounded convention evidence only; these findings do not establish runtime activation, reachability, deployment, execution order, or a call graph. '
        'Unresolved endpoints remain explicit.</p></details>'
        + framework_body + '</section>'
    )
    framework_nav = '<a href="#framework-relationships">Framework Relationships</a>'
    architecture_topics = [
        (anchor, label) for anchor, label, present, _ in insight_sections if present
    ]
    component_index = 1 if entry_point_cards else 0
    if architecture.get("components"):
        architecture_topics.insert(component_index, ("arch-components", "Major components"))
        component_index += 1
    if architecture.get("layers"):
        architecture_topics.insert(component_index, ("arch-layers", "Layers"))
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
            + _architecture_observations(
                architecture.get("observations", []), architecture.get("observation_entry_points", []),
            ) + '</div>'
        ) if architecture.get("observations") else "",
        framework_nav=framework_nav, framework_section=framework_section,
        technologies=_e(", ".join(architecture["languages"] + architecture["frameworks"]) or "Not detected"),
        architectural_insights_section=architectural_insights_section,
        layers_section=layers_section, components_section=components_section, flow_section=flow_section,
        symbol_relationships_section=symbol_relationships_section,
        week=week, artifacts=artifacts,
        week_notice=(
            "Follow these suggested steps at your own pace; small repositories may need less than a week."
            if technical else
            "Build understanding one step at a time. Treat these days as a suggested sequence, and check assumptions with your team as you go."
        ),
    )
