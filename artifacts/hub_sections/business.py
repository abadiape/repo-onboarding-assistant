"""Knowledge Hub HTML section rendering."""

# ruff: noqa: F403, F405
from __future__ import annotations

from typing import Any

from artifacts.hub_sections._shared import *


def prepare_business_overview(state: Any) -> None:
    state.focus = _list(
        state.overview["business_focus"],
        "No business focus inferred; confirm priorities with a maintainer.",
    )
    state.starts = _list(
        state.overview["starting_areas"],
        "Ask a maintainer for the most important workflow.",
        ordered=True,
    )
    state.modules = state.hub["critical_modules"]
    state.supporting_only = bool(state.modules) and all(
        (item["tier"] == "Supporting" for item in state.modules)
    )
    state.modules_title = (
        "Module Candidates" if state.supporting_only else "Critical Modules"
    )
    state.modules_notice = (
        "No business-domain matches were inferred; these candidates are not established priorities. Select a module to inspect its location and guidance. Up to ten are shown."
        if state.supporting_only
        else "Select a module for its inferred role and onboarding recommendation. Rankings are heuristic and may include supporting modules. Up to ten are shown."
    )
    state.module_name_counts = {}
    for state.item in state.modules:
        state.key = state.item["name"].casefold()
        state.module_name_counts[state.key] = (
            state.module_name_counts.get(state.key, 0) + 1
        )
    state.top_module_names = []
    for state.item in state.modules[:4]:
        state.name = state.item["name"]
        if state.module_name_counts[state.name.casefold()] > 1:
            state.path = state.item["path"].replace("\\", "/")
            state.qualifier = (
                state.path.split("/app/code/", 1)[-1]
                if "/app/code/" in state.path
                else state.path
            )
            state.name = f"{state.name} ({state.qualifier})"
        state.top_module_names.append(state.name)
    state.top_modules = _list(state.top_module_names, "No custom modules identified.")


def _render_domain_card(item: dict[str, Any]) -> str:
    start = (
        f"<p><strong>Start with:</strong> {_e(item['starting_module'])}</p>"
        if item["starting_module"]
        else f"<p><strong>Start with:</strong> <code>{_e(item['source_locations'][0])}</code> (matched by path name; confirm relevance).</p>"
        if item.get("source_locations")
        else ""
    )
    learning = (
        f"<p><strong>Learning order:</strong> {_e(', '.join(item['learning_order'][:TOP_K]))}</p>"
        if item["learning_order"]
        else ""
    )
    related = (
        "<p><strong>Related source files:</strong></p>"
        + _source_location_list(item["source_locations"][1:])
        if len(item.get("source_locations", [])) > 1
        else ""
    )
    return (
        f"""<article class="card"><h3>{_e(item["name"])}</h3><p>{_e(item["description"])}</p><p><strong>Why it matters:</strong> {_e(item["rationale"])}</p><p><strong>Estimated impact:</strong> {_e(item["business_impact"])}</p>"""
        + start
        + learning
        + related
        + "</article>"
    )


def _render_module_card(index: int, item: dict[str, Any]) -> str:
    return f"""<details class="card"><summary>#{index} {_e(item["name"])} <span>{_e(item["tier"])}</span></summary><p><strong>Location:</strong> {_e(item["path"])}</p><p><strong>Why it matters:</strong> {_e(item["rationale"])}</p><p><strong>Domains:</strong> {_e(", ".join(item["domains"]) or "Unassigned")}</p><p><strong>Estimated impact:</strong> {_e(item["business_impact"])}</p><p><strong>Onboarding:</strong> {_e(item["recommendation"])}</p></details>"""


def _prepare_layer_cards(state: Any) -> None:
    state.layers = (
        "".join(
            _architecture_layer_card(
                item,
                state.components_by_id,
                "architecture_map.json" in state.hub.get("artifacts", []),
                state.artifact_sizes,
            )
            for item in state.architecture["layers"]
        )
        or '<p class="empty">No architectural layers were inferred.</p>'
    )


def _prepare_component_cards(state: Any) -> None:
    state.components = (
        "".join(
            f"""<article class="card"><h3>{_e(item["name"])}</h3><p>{_e(item["description"])}</p>"""
            + _example_locations(item.get("locations", []))
            + "</article>"
            for item in state.architecture["components"][:TOP_K_WIDE]
        )
        or '<p class="empty">No major components were inferred.</p>'
    )
    if len(state.architecture["components"]) <= 12:
        return
    state.reference = (
        'See all components and their relationships in <a href="architecture_map.json"><code>architecture_map.json</code></a>, also available in Artifact Explorer.'
        + _large_artifact_warning("architecture_map.json", state.artifact_sizes)
        if "architecture_map.json" in state.hub.get("artifacts", [])
        else "The complete architecture map is not available in this report."
    )
    state.components += f"""<p class="notice">Showing 12 of {len(state.architecture["components"])} components. {state.reference}</p>"""


def build_business_cards(state: Any) -> None:
    state.domain_cards = (
        "".join(_render_domain_card(item) for item in state.hub["business_domains"])
        or '<p class="empty">No business domains were inferred.</p>'
    )
    state.module_cards = (
        "".join(
            _render_module_card(index, item)
            for index, item in enumerate(state.modules, 1)
        )
        or '<p class="empty">No custom modules were identified.</p>'
    )
    state.architecture = state.hub["architecture"]
    state.component_details = {
        item["name"]: item for item in state.architecture["components"]
    }
    state.components_by_id = {
        item["id"]: item for item in state.architecture["components"] if item.get("id")
    }
    _prepare_layer_cards(state)
    _prepare_component_cards(state)


def prepare_classification(state: Any) -> None:
    state.classification = state.hub.get("repository_archetype")
    state.classification_card = ""
    if state.classification and state.classification["archetype"] != "unknown":
        state.name = state.classification["archetype"].replace("_", " ").title()
        state.classification_card = (
            f"""<article class="card"><h3>Inferred archetype:</h3><p class="archetype-result"><strong>{_e(state.name)}</strong></p><p>Heuristic confidence: {_e(state.classification["confidence"])}</p>"""
            + (
                _list(state.classification["evidence"], "")
                if state.classification["evidence"]
                else ""
            )
            + "</article>"
        )


def _technical_focus_card(item: dict[str, Any], seen_paths: set[str]) -> str:
    description = item.get("description", "")
    inline_evidence = set(re.findall("\\(([^()\\s]+:\\d+)\\)", description))
    evidence = [
        value
        for value in item["evidence"]
        if value not in inline_evidence
        and re.sub(":\\d+$", "", value) not in seen_paths
    ]
    seen_paths.update(re.sub(":\\d+$", "", value) for value in item["evidence"])
    if not (evidence or description):
        return ""
    return (
        f"""<article class="card"><h3>{_e(item["title"])}</h3>"""
        + (f"<p>{_e(description)}</p>" if description else "")
        + (_list(evidence, "") if evidence else "")
        + "</article>"
    )


def _render_technical_focus_cards(state: Any) -> None:
    state.topics = state.hub.get("technical_topics", [])
    state.seen_evidence_paths = set()
    state.focus_cards = [
        card
        for item in state.topics
        if (card := _technical_focus_card(item, state.seen_evidence_paths))
    ]
    state.entry_points = state.architecture.get("entry_points", [])


def _render_technical_route_summary(state: Any) -> None:
    state.route_summary = ""
    if state.route_entries:
        state.route_summary = (
            f'<article class="card"><h3>Detected API routes</h3><p>{len(state.route_entries)} static route declarations; paths may be partial.</p>'
            + _list(
                [
                    f"{', '.join(item.get('http_methods', [])) or 'Method not inferred'} {item.get('route') or 'Path not inferred'} — {item['symbol']} ({item['file']})"
                    for item in state.route_entries[:TOP_K]
                ],
                "",
            )
            + '<p><a href="#arch-entry-points">Explore all detected routes</a></p></article>'
        )
    elif state.entry_points:
        state.route_summary = (
            '<article class="card"><h3>Detected entry points</h3>'
            + _list(
                [
                    f"{item['symbol']} ({item['file']})"
                    for item in state.entry_points[:TOP_K]
                ],
                "",
            )
            + '<p><a href="#arch-entry-points">Explore entry point evidence</a></p></article>'
        )


def render_technical_overview(state: Any) -> None:
    _render_technical_focus_cards(state)
    _render_technical_route_summary(state)
    state.overview_cards = (
        f"""<article class="card"><h3>Learning path</h3><p><strong>Start:</strong> {_e(state.days[0]["title"])}</p><a href="#week">See the learning plan</a></article>"""
        + state.route_summary
    )
    state.business_nav = ""
    state.business_section = ""
    state.notice = (
        "Classification and relationships are heuristic; confirm them with maintainers."
    )
    state.overview_extra = (
        f"""<div class="grid block">{state.classification_card}{"".join(state.focus_cards)}</div>"""
        if state.classification_card or state.focus_cards
        else ""
    )


def _render_business_overview_cards(state: Any) -> None:
    state.overview_cards = (
        (
            f'<article class="card"><h3>Business focus</h3>{state.focus}</article>'
            if state.overview["business_focus"]
            else ""
        )
        + (
            f"""<article class="card"><h3>{("Module candidates" if state.supporting_only else "Critical modules")}</h3>{state.top_modules}</article>"""
            if state.modules
            else ""
        )
        + (
            f'<article class="card"><h3>Start here</h3>{state.starts}</article>'
            if state.overview["starting_areas"]
            else ""
        )
        + f"""<article class="card"><h3>Learning path</h3><p><strong>First day:</strong> {_e(state.days[0]["title"])}</p><p><strong>First week:</strong> {_e(state.days[1]["title"])} and the remaining plan.</p><a href="#week">See the five-day plan</a></article>"""
    )


def _render_business_overview_extra(state: Any) -> None:
    state.overview_extra = (
        f"""<div class="grid block">{state.classification_card}{(state.domain_cards if state.hub["business_domains"] else "")}</div>"""
        if state.classification_card or state.hub["business_domains"]
        else ""
    )
    if state.hub["workflows"]:
        state.overview_extra += f'<div class="block"><h2>Workflows</h2><div class="grid">{state.workflows}</div></div>'


def _render_business_section(state: Any) -> None:
    state.business_section = (
        '<section id="business"><h2>Business View</h2><p class="notice">Domain matches and impacts are heuristic; confirm them with maintainers.</p>'
        + (
            f'<div class="grid">{state.domain_cards}</div>'
            if state.hub["business_domains"]
            else ""
        )
        + (
            f'<div class="block" id="business-workflows"><h2>Workflows</h2><div class="grid">{state.workflows}</div></div>'
            if state.hub["workflows"]
            else ""
        )
        + "</section>"
        if state.hub["business_domains"] or state.hub["workflows"]
        else ""
    )
    if not state.business_section:
        state.business_nav = ""


def render_business_overview(state: Any) -> None:
    state.notice = "Inferred from repository evidence, not a runtime or business assessment. Confirm priorities and ownership with maintainers."
    _render_business_overview_cards(state)
    _render_business_overview_extra(state)
    state.business_nav = '<a href="#business">Business</a>'
    _render_business_section(state)


def render_mode_overview(state: Any) -> None:
    if state.technical:
        render_technical_overview(state)
    else:
        render_business_overview(state)
