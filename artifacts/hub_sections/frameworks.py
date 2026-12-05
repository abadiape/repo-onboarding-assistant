"""Knowledge Hub HTML section rendering."""

# ruff: noqa: F403, F405
from __future__ import annotations

from typing import Any

from artifacts.hub_sections._shared import *


def _framework_group_body(
    total: int, group: dict[str, Any], index: int, state: Any
) -> tuple[str, bool, bool]:
    if not total:
        return (
            '<p class="empty">Framework signals were detected, but no supported declarations were found.</p>',
            False,
            False,
        )
    if not group.get("items"):
        return (
            '<p class="empty">Relationships were found, but details are unavailable.</p>',
            False,
            False,
        )
    details, count, has_more = _framework_relationship_groups(
        group["items"], index, state.relationship_artifact, state.artifact_sizes
    )
    return (
        f'<p class="notice">{_e(total)} relationships across {_e(count)} types.</p>'
        + details,
        has_more,
        True,
    )


def _render_framework_group(
    framework: str, group: dict[str, Any], index: int, state: Any
) -> tuple[str, bool, bool]:
    total = group.get("relationship_count", 0)
    body, has_more, has_items = _framework_group_body(total, group, index, state)
    warnings = group.get("diagnostic_warnings", [])
    if warnings:
        body += (
            '<div class="analysis-warnings"><h4>Analysis notes</h4><ul>'
            + "".join(
                f"<li>{_e(item.get('path', ''))}:{_e(item.get('line', ''))} "
                f"{_e(item.get('message', ''))}</li>"
                for item in warnings
            )
            + "</ul></div>"
        )
    scope = (
        format_evidence_scope(group["scope_counts"])
        if group.get("scope_counts")
        else ""
    )
    card = (
        '<details class="card framework-card"><summary><strong>'
        + _e(framework_label(framework))
        + "</strong><span>"
        + f"{_e(total)} relationships"
        + (f" · {_e(scope)}" if scope else "")
        + '</span></summary><div class="framework-content">'
        + (
            f'<p class="notice"><strong>Evidence scope:</strong> {_e(scope)}</p>'
            if scope
            else ""
        )
        + '<details class="relationship-analysis"><summary>Detection and resolution details</summary><p>'
        + f"<strong>Signals:</strong> {_e(', '.join(group.get('detection_signals', [])) or 'static convention')}; Unresolved: {_e(group.get('unresolved_count', 0))}; Ambiguous: {_e(group.get('ambiguous_count', 0))}; Partial: {_e(group.get('partial_count', 0))}; resolvers: {_e(', '.join(group.get('resolver_ids', [])) or 'none')}</p></details>"
        + body
        + "</div></details>"
    )
    return card, has_more, has_items


def _framework_body(state: Any) -> str:
    if state.framework_cards:
        return (
            '<div class="stack framework-list">'
            + "".join(state.framework_cards)
            + "</div>"
        )
    if state.detected or state.conventions:
        return '<p class="empty">Supported framework or convention signals were detected, but no supported relationships were found.</p>'
    return '<p class="empty">No supported framework or registration conventions were detected.</p>'


def render_framework_groups(state: Any) -> None:
    state.framework_cards = []
    state.framework_relationships_have_more = False
    state.framework_relationships_have_items = False
    state.framework_view = state.hub.get("framework_relationships", {})
    state.detected = state.framework_view.get("detected_frameworks", [])
    state.conventions = state.framework_view.get("detected_conventions", [])
    for index, (framework, group) in enumerate(
        state.framework_view.get("frameworks", {}).items()
    ):
        card, has_more, has_items = _render_framework_group(
            framework, group, index, state
        )
        state.framework_cards.append(card)
        state.framework_relationships_have_more |= has_more
        state.framework_relationships_have_items |= has_items
    state.framework_body = _framework_body(state)


def render_framework_section(state: Any) -> None:
    state.framework_total = sum(
        (
            group.get("relationship_count", 0)
            for group in state.framework_view.get("frameworks", {}).values()
        )
    )
    state.framework_group_count = len(state.framework_view.get("frameworks", {}))
    state.framework_group_label = (
        "group" if state.framework_group_count == 1 else "groups"
    )
    state.framework_guide = (
        '<div class="card framework-guide"><h3>How to explore</h3><p>Expand a framework to see relationship types. Open a relationship for its resolution status, declaration details, resolver, and source evidence.'
        + (
            " Use <strong>Show more</strong> to reveal additional examples within a relationship type."
            if state.framework_relationships_have_more
            else ""
        )
        + "</p></div>"
        if state.framework_relationships_have_items
        else ""
    )
    state.framework_section = (
        f'<section id="framework-relationships"><h2>Framework Relationships</h2><p>Browse framework and convention declarations that connect routes, providers, and other local symbols. These static relationships are useful investigation leads, not proof that a framework is active.</p><p class="notice">{_e(state.framework_total)} relationships across {_e(state.framework_group_count)} framework {state.framework_group_label}.</p>'
        + state.framework_guide
        + '<details class="card relationship-scope"><summary>Evidence scope and analysis limits</summary><p>Evidence scope describes where declarations were found. Test-fixture or example evidence does not mean the analysed product runs that framework. Scope counts may overlap when a relationship has evidence in multiple scopes.</p><p>Static syntax and bounded convention evidence only; these findings do not establish runtime activation, reachability, deployment, execution order, or a call graph. Unresolved endpoints remain explicit.</p></details>'
        + state.framework_body
        + "</section>"
    )
    state.framework_nav = (
        '<a href="#framework-relationships">Framework Relationships</a>'
    )
