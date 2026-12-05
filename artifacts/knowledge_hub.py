"""Render the portable knowledge hub from structured analysis results."""

# Explicit alias preserves the original import path.
# ruff: noqa: PLC0414
from __future__ import annotations

import textwrap
from typing import Any
from urllib.parse import quote

from analyzers.route_display import is_django_regex_route, readable_django_pattern
from artifacts.escaping import escape_html as _e
from artifacts.redaction import redact_payload
from artifacts.escaping import inline_code
from artifacts.hub_data import build_knowledge_hub as build_knowledge_hub
from artifacts.labels import framework_label as framework_label
from artifacts.labels import relationship_label


_RELATIONSHIP_DISPLAY_LIMIT = 100
_LAYER_COMPONENT_LIMIT = 100
_LAYER_PREVIEW_LIMIT = 2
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
    if (
        not isinstance(size, int)
        or isinstance(size, bool)
        or size < _LARGE_ARTIFACT_BYTES
    ):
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
        if _large_artifact_warning(name, sizes)
        else ""
    )
    return f"<td{title}>{_e(_artifact_size(size))}{warning}</td>"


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
    return (
        ", ".join(
            f"{kind}: {examples[kind]}"
            for kind in (
                "module",
                "artifact",
                "flow",
                "symbol",
                "entry_point",
                "hotspot",
                "archetype",
            )
            if kind in examples
        )
        or "None"
    )


def _entry_route(item: dict[str, Any]) -> str:
    route = item.get("route")
    if not route:
        return ""
    if is_django_regex_route(item):
        readable = readable_django_pattern(route)
        if readable is not None:
            return (
                f"<p><strong>Route pattern:</strong> <code>{_e(readable)}</code></p>"
                '<p class="notice">Simplified declaration; matching constraints and parent prefixes are not shown. '
                "Square brackets indicate an optional segment.</p>"
                f"<details><summary>Original regular expression</summary><p><code>{_e(route)}</code></p></details>"
            )
        return (
            f"<p><strong>Route regular expression:</strong> <code>{_e(route)}</code></p>"
            '<p class="notice">This declaration may be partial; inspect its source for matching constraints.</p>'
        )
    return f"<p><strong>Route:</strong> <code>{_e(route)}</code></p>"


def _architecture_layer_card(
    layer: dict[str, Any],
    components_by_id: dict[str, dict[str, Any]],
    has_artifact: bool,
    artifact_sizes: dict[str, int],
) -> str:
    ids = layer.get("components", [])
    members = [components_by_id[item] for item in ids if item in components_by_id]
    generated_description = " ".join(
        f"{item['name']}: {item['description']}"
        + (f" Example: {item['locations'][0]}." if item.get("locations") else "")
        for item in members
    )
    redacted_generated_description, _ = redact_payload(generated_description)
    if (
        not members
        or len(members) != len(ids)
        or layer["description"] not in {
            generated_description,
            redacted_generated_description,
        }
    ):
        body = f"<p>{_e(layer['description'])}</p>"
    else:

        def component_list(items: list[dict[str, Any]]) -> str:
            return (
                '<ul class="layer-components">'
                + "".join(
                    f"<li><strong>{_e(item['name'])}</strong> — {_e(item['description'])}"
                    + (
                        f" <span>Example: <code>{_e(item['locations'][0])}</code>.</span>"
                        if item.get("locations")
                        else ""
                    )
                    + "</li>"
                    for item in items
                )
                + "</ul>"
            )

        visible = members[:_LAYER_COMPONENT_LIMIT]
        body = component_list(visible[:_LAYER_PREVIEW_LIMIT])
        if len(members) > len(visible):
            reference = (
                'Full layer details are in <a href="architecture_map.json"><code>architecture_map.json</code></a>.'
                + _large_artifact_warning("architecture_map.json", artifact_sizes)
                if has_artifact
                else "Full layer details are not available in this report."
            )
            body += f'<p class="notice">This report includes {len(visible)} of {len(members)} components. {reference}</p>'
        if len(visible) > _LAYER_PREVIEW_LIMIT:
            body += (
                '<details class="layer-more"><summary>'
                f'<b class="layer-more-label">Show {len(visible) - _LAYER_PREVIEW_LIMIT} more components</b>'
                '<b class="layer-less-label">Show less</b></summary>'
                + component_list(visible[_LAYER_PREVIEW_LIMIT:])
                + '<p class="layer-collapse-footer"><button type="button" class="layer-collapse" hidden>Show less</button></p>'
                + "</details>"
            )
    return f'<article class="card"><h3>{_e(layer["name"])}</h3>{body}</article>'


def _relationship_limit_notice(
    shown: int,
    total: int,
    artifact: str | None,
    field: str,
    sizes: dict[str, int],
) -> str:
    if total <= shown:
        return ""
    reference = (
        f'The complete relationship data is in <a href="{quote(artifact, safe="")}" download>{_e(artifact)}</a>'
        + (
            f" under <code>{_e(field)}</code>."
            if artifact == "repository_knowledge.json"
            else "."
        )
        + _large_artifact_warning(artifact, sizes)
        if artifact
        else "Complete relationship data is not available in this report."
    )
    return f'<p class="notice">This report includes {shown} of {total} relationships. {reference}</p>'


def _framework_relationship_groups(
    items: list[dict[str, Any]],
    framework_index: int,
    artifact: str | None,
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
                if (
                    key
                    in {
                        "framework",
                        "resolver_id",
                        "resolution_status",
                        "receiver_resolution_status",
                    }
                    or value is None
                    or value == []
                ):
                    continue
                if value == "":
                    if key not in {"route", "route_name", "url_prefix"}:
                        continue
                    if key == "route" and relationship_type == "INCLUDES_ROUTER":
                        facts.append('route prefix: "" (no additional prefix)')
                    else:
                        label = key.replace("_", " ")
                        note = (
                            " (no additional prefix)"
                            if key == "url_prefix"
                            else " (empty)"
                        )
                        facts.append(f'{label}: ""{note}')
                    continue
                facts.append(
                    f"{key.replace('_', ' ')}: "
                    f"{', '.join(str(part) for part in value) if isinstance(value, list) else value}"
                )
            evidence_details = (
                "".join(
                    "<p><strong>Source:</strong> <code>"
                    + _e(
                        f"{evidence.get('path') or 'Source location unavailable'}:"
                        f"{evidence.get('line', '')}:{evidence.get('column', '')} "
                        f"({evidence.get('detector', 'detector unavailable')})"
                    )
                    + "</code>"
                    + (
                        f"<br>{_e(evidence['extract'])}"
                        if evidence.get("extract")
                        else ""
                    )
                    + "</p>"
                    for evidence in item.get("evidence", [])
                )
                or "<p>Source location unavailable.</p>"
            )
            status = metadata.get("resolution_status", "resolved")
            receiver_status = metadata.get("receiver_resolution_status")
            if receiver_status:
                status += f"; receiver {receiver_status}"
            observation = (
                "observed declaration" if item.get("direct_observation") else "inferred"
            )
            resolver_id = metadata.get("resolver_id", "unavailable")
            entries.append(
                f'<li data-relationship-index="{item_index}">'
                + '<details class="relationship-item"><summary>'
                + "<strong>"
                + _e(relationship_label(relationship_type, plural=True))
                + ":</strong> "
                + _e(item.get("source_name") or item["source_id"])
                + " → "
                + _e(item.get("target_name") or item["target_id"])
                + "</summary>"
                + f'<p class="relationship-status">{_e(status)} · {_e(observation)} · '
                + f"confidence {_e(item['confidence'])}</p>"
                + '<div class="relationship-evidence">'
                + (
                    f"<p><strong>Declaration details:</strong> {_e('; '.join(str(value) for value in facts))}</p>"
                    if facts
                    else ""
                )
                + f"<p><strong>Resolver:</strong> {_e(resolver_id)}</p>"
                + evidence_details
                + "</div></details></li>"
            )
        list_id = f"framework-relationships-{framework_index}-{type_index}"
        button = ""
        if len(entries) > 5:
            has_more = True
            button = (
                f'<button type="button" class="relationship-disclosure" hidden '
                f'aria-expanded="false" aria-controls="{list_id}">'
                f"Show {len(entries) - 5} more</button>"
            )
        groups.append(
            '<details class="relationship-type-group" open><summary>'
            + f"{_e(relationship_label(relationship_type, plural=True))} ({len(group_items)})</summary>"
            + f'<ul id="{list_id}">{"".join(entries)}</ul>{button}'
            + _relationship_limit_notice(
                len(entries),
                len(group_items),
                artifact,
                f"framework_relationships_by_type.{relationship_type}",
                artifact_sizes,
            )
            + "</details>"
        )
    return "".join(groups), len(groups), has_more


def _execution_flow_cards(flows: list[dict[str, Any]]) -> str:
    groups: dict[str, list[dict[str, Any]]] = {}
    for index, flow in enumerate(flows):
        entry = flow.get("entry_point", {})
        key = entry.get("symbol_id") or f"flow-{index}"
        groups.setdefault(key, []).append(flow)

    def steps_list(steps: list[dict[str, Any]], start: int = 1) -> str:
        return (
            f'<ol start="{start}">'
            + "".join(
                f"<li><strong>{_e(step['symbol'])}</strong> — {_e(step['role'])} "
                f"(<code>{_e(step['file'])}</code>)</li>"
                for step in steps
            )
            + "</ol>"
        )

    cards = []
    for group in groups.values():
        paths: list[dict[str, Any]] = []
        for flow in group:
            if not any(path["steps"] == flow["steps"] for path in paths):
                paths.append(flow)
        entry_types = list(
            dict.fromkeys(
                flow.get("entry_point", {}).get("type")
                for flow in group
                if flow.get("entry_point", {}).get("type")
            )
        )
        entry_notice = (
            '<p class="notice">Entry point: ' + _e(", ".join(entry_types)) + "</p>"
            if entry_types
            else ""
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
                "<p><strong>Shared steps:</strong></p>" + steps_list(prefix)
                if prefix
                else ""
            )
            for path in paths:
                suffix = path["steps"][len(prefix) :]
                body += (
                    '<details class="execution-path"><summary>'
                    + _e(path["name"])
                    + "</summary>"
                    + (
                        steps_list(suffix, len(prefix) + 1)
                        if suffix
                        else "<p>Path ends at the shared steps.</p>"
                    )
                    + "</details>"
                )
        cards.append(
            '<article class="card"><h3>'
            + _e(group[0]["name"])
            + "</h3>"
            + entry_notice
            + body
            + "</article>"
        )
    return (
        "".join(cards)
        or '<p class="empty">No resolved call paths from detected entry points were found.</p>'
    )


def _list(values: list[str], empty: str, *, ordered: bool = False) -> str:
    if not values:
        return f'<p class="empty">{_e(empty)}</p>'
    tag = "ol" if ordered else "ul"
    return (
        f"<{tag}>" + "".join(f"<li>{_e(value)}</li>" for value in values) + f"</{tag}>"
    )


def _source_location_list(locations: list[str]) -> str:
    return (
        '<ul class="source-location-list">'
        + "".join(f"<li><code>{_e(location)}</code></li>" for location in locations)
        + "</ul>"
    )


def _architecture_observations(observations: list[str], entry_points: list[str]) -> str:
    entry_observation = "Potential entry points: " + ", ".join(entry_points) + "."
    return (
        "<ul>"
        + "".join(
            "<li>Potential entry points:"
            + _source_location_list(entry_points)
            + "</li>"
            if entry_points and observation == entry_observation
            else f"<li>{_e(observation)}</li>"
            for observation in observations
        )
        + "</ul>"
    )


def _architecture_learning_step(item: dict[str, Any]) -> str:
    items = item.get("detail_items", [])
    if len(items) < 2:
        return _e(item["detail"])
    suffix = item["detail_suffix"].strip()
    return (
        inline_code(item["detail_prefix"].rstrip(":") + ":")
        + '<ul class="source-location-list">'
        + "".join(f"<li>{inline_code(value)}</li>" for value in items)
        + "</ul>"
        + (inline_code(suffix) if suffix != "." else "")
    )


def _example_locations(locations: list[str]) -> str:
    examples = locations[:2]
    if not examples:
        return ""
    if len(examples) == 1:
        return (
            f"<p><strong>Example locations:</strong> <code>{_e(examples[0])}</code></p>"
        )
    return "<p><strong>Example locations:</strong></p>" + _source_location_list(
        examples
    )


def _representative_path(steps: list[str], label: str) -> str:
    if not steps:
        return ""
    return (
        f'<p><strong>{_e(label)}:</strong></p><ol class="representative-path">'
        + "".join(f"<li><code>{_e(step)}</code></li>" for step in steps)
        + "</ol>"
    )


def _representative_identity(flow: dict[str, Any]) -> tuple[str, ...] | None:
    path = flow.get("representative_path", [])
    if not path:
        return None
    identities: set[tuple[str, ...]] = set()
    for evidence in flow.get("evidence_paths", []):
        matched: list[str | None] = []
        for step in evidence.get("steps", []):
            if (
                len(matched) < len(path)
                and step.get("symbol", "").strip() == path[len(matched)]
            ):
                matched.append(step.get("symbol_id"))
        if len(matched) == len(path):
            if not all(matched):
                return None
            identities.add(
                tuple(identity for identity in matched if identity is not None)
            )
    return next(iter(identities)) if len(identities) == 1 else None


def _distinct_representative_flows(
    flows: list[dict[str, Any]],
    *,
    match_details: bool = False,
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
                and (
                    not match_details
                    or (
                        flow.get("activities") == other.get("activities")
                        and flow.get("family_size") == other.get("family_size")
                    )
                )
                and len(other.get("representative_path", []))
                >= len(flow["representative_path"])
                and other.get("representative_path", [])[
                    -len(flow["representative_path"]) :
                ]
                == flow["representative_path"]
                and other_identity is not None
                and other_identity[-len(identity) :] == identity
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
    return (
        ", ".join(
            (param["type"] + " " if param["type"] else "")
            + "$"
            + param["name"]
            + (" (optional)" if param["optional"] else "")
            for param in item.get("parameters", [])
        )
        or "None declared"
    )


def _architecture_relationship_rows(
    edges: list[dict[str, Any]],
    index: int,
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
            target_lines = textwrap.wrap(target, width=14, break_on_hyphens=False) or [
                ""
            ]
            if panel and len(panel) + len(target_lines) > 12:
                panels.append(panel)
                panel = []
            panel.extend(target_lines)
        if panel:
            panels.append(panel)
        source_lines = textwrap.wrap(source, width=14, break_on_hyphens=False) or [""]
        label_lines = textwrap.wrap(label, width=12, break_on_hyphens=False) or [""]
        for panel in panels:
            height = max(
                62,
                max(len(source_lines), len(panel)) * 19 + 20,
                2 * (len(label_lines) * 19 + 5),
            )

            def text_block(
                text_lines: list[str], x: int, first_y: int, css_class: str
            ) -> str:
                return (
                    f'<text class="{css_class}" x="{x}" y="{first_y}">'
                    + "".join(
                        f'<tspan x="{x}" dy="{0 if line_index == 0 else 19}">{_e(line)}</tspan>'
                        for line_index, line in enumerate(text_lines)
                    )
                    + "</text>"
                )

            middle = y + height // 2
            rows.append(
                f'<g class="architecture-relationship-row">'
                f'<rect x="10" y="{y}" width="240" height="{height}" rx="8"/>'
                f'<rect x="470" y="{y}" width="240" height="{height}" rx="8"/>'
                + text_block(
                    source_lines,
                    130,
                    y + (height - len(source_lines) * 19) // 2 + 15,
                    "architecture-source",
                )
                + text_block(
                    panel,
                    590,
                    y + (height - len(panel) * 19) // 2 + 15,
                    "architecture-targets",
                )
                + text_block(
                    label_lines,
                    357,
                    middle - 9 - (len(label_lines) - 1) * 19,
                    "architecture-label",
                )
                + f'<path d="M250 {middle} H465" marker-end="url(#arrow-{index})"/></g>'
            )
            y += height + 28
    return "".join(rows), y + 10


def _diagram(
    visualization: dict[str, Any],
    index: int,
    component_details: dict[str, dict[str, Any]] | None = None,
    *,
    group_relationships: bool = False,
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
    note = (
        f"{omitted} additional associations are omitted from this visualization."
        if omitted
        else ""
    )
    names = list(
        dict.fromkeys(
            name for edge in edges for name in (edge["source"], edge["target"])
        )
    )
    descriptions = []
    for name in names:
        component = (component_details or {}).get(name)
        if not component:
            continue
        locations = component.get("locations", [])[:2]
        descriptions.append(
            f"<li><strong>{_e(name)}:</strong> {_e(component['description'])}"
            + (
                f" <span>Example locations: {_e(', '.join(locations))}.</span>"
                if locations
                else ""
            )
            + "</li>"
        )
    evidence_rows = [
        f"<li>{_e(edge['source'])} → {_e(edge['target'])} ({_e(edge['label'])}): "
        f"{_e('; '.join(edge['evidence'][:2]))}</li>"
        for edge in edges
        if edge.get("evidence")
    ]
    legend = (
        (
            f'<details class="diagram-legend"{" open" if index == 10 else ""}><summary>Component meanings and evidence</summary>'
            + ("<ul>" + "".join(descriptions) + "</ul>" if descriptions else "")
            + (
                "<p>Relationship evidence:</p><ul>" + "".join(evidence_rows) + "</ul>"
                if evidence_rows
                else ""
            )
            + "</details>"
        )
        if descriptions or evidence_rows
        else ""
    )
    grouping_note = (
        '<p class="notice">Each arrow shows one relationship type and its destinations.</p>'
        if group_relationships
        else ""
    )
    diagram_label = visualization["title"]
    if group_relationships:
        diagram_label += ". " + "; ".join(
            f"{edge['source']} {edge['label']} {edge['target']}" for edge in edges
        )
    return (
        f'<article class="card diagram-card"><h3>{_e(visualization["title"])}</h3>'
        f"<p>Inferred relationships, not observed runtime calls. {_e(note)}</p>"
        f"{grouping_note}"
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
        "<style>rect{fill:#eff6fc;stroke:#9bbbd4} path{fill:none;stroke:#466a8b;stroke-width:2} marker path{fill:#466a8b;stroke:none} "
        "foreignObject div{font:14px/1.2 sans-serif;color:#173b59;text-align:center;overflow-wrap:anywhere} "
        "text{font:14px sans-serif;fill:#173b59;text-anchor:middle} "
        ".architecture-source{fill:#0f2a44;font-weight:700} "
        ".diagram-source div{color:#0f2a44;font-weight:700} "
        ".architecture-targets{fill:#145d82} .diagram-target div{color:#145d82} "
        ".architecture-label{fill:#5b21b6;font-size:13px;font-weight:700} "
        ".diagram-label div{color:#5b21b6;font-size:13px;font-weight:700}</style>"
        + diagram_rows
        + "</svg></div>"
        + legend
        + "</article>"
    )


def render_knowledge_hub_html(hub: dict[str, Any]) -> str:
    """Render a self-contained HTML document from a knowledge hub model."""
    from artifacts.hub_sections.renderer import render_hub_html

    return render_hub_html(hub)


RELATIONSHIP_DISPLAY_LIMIT = _RELATIONSHIP_DISPLAY_LIMIT
api_parameters = _api_parameters
architecture_layer_card = _architecture_layer_card
architecture_learning_step = _architecture_learning_step
architecture_observations = _architecture_observations
artifact_size_cell = _artifact_size_cell
confidence_badge = _confidence_badge
diagram = _diagram
distinct_representative_flows = _distinct_representative_flows
escape_html = _e
entry_route = _entry_route
evidence_summary = _evidence_summary
example_locations = _example_locations
execution_flow_cards = _execution_flow_cards
framework_relationship_groups = _framework_relationship_groups
large_artifact_warning = _large_artifact_warning
html_list = _list
relationship_limit_notice = _relationship_limit_notice
representative_path = _representative_path
source_location_list = _source_location_list
