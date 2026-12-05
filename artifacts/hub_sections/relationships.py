"""Knowledge Hub HTML section rendering."""

# ruff: noqa: F403, F405
from __future__ import annotations

from typing import Any

from artifacts.hub_sections._shared import *


def _render_relationship_item(item: dict[str, Any], index: int) -> str:
    evidence = item["evidence"][0] if item["evidence"] else None
    evidence_text = (
        f"<p><strong>Evidence:</strong> <code>{_e(evidence['path'])}:{_e(evidence['line'])}</code> ({_e(evidence['detector'])})</p><p><strong>Source excerpt:</strong> <code>{_e(evidence['extract'])}</code></p>"
        if evidence
        else "<p>Evidence unavailable.</p>"
    )
    status = "observed syntax" if item["direct_observation"] else "inferred"
    return (
        f'''<li class="symbol-relationship" data-relationship-index="{index}"><p><strong>From:</strong> <code>{_e(item["source_name"])}</code></p><p><strong>To:</strong> <code>{_e(item["target_name"])}</code></p><p class="notice">{_e(status)}, confidence {_e(item["confidence"])}</p>'''
        + evidence_text
        + "</li>"
    )


def _render_relationship_group(
    key: str, group: dict[str, Any], group_index: int, state: Any
) -> tuple[str, bool]:
    list_id = f"symbol-relationships-{group_index}"
    rows = "".join(
        _render_relationship_item(item, item_index)
        for item_index, item in enumerate(group["items"][:_RELATIONSHIP_DISPLAY_LIMIT])
    )
    row_count = min(len(group["items"]), _RELATIONSHIP_DISPLAY_LIMIT)
    button = (
        f'<button type="button" class="relationship-disclosure" hidden aria-expanded="false" aria-controls="{list_id}">Show {row_count - 5} more</button>'
        if row_count > 5
        else ""
    )
    card = (
        f"""<details class="card symbol-relationship-group"><summary><h3>{_e(key.title())} ({_e(group["count"])})</h3></summary>"""
        + f'<ul id="{list_id}">{rows}</ul>{button}'
        + _relationship_limit_notice(
            row_count,
            group["count"],
            state.relationship_artifact,
            key,
            state.artifact_sizes,
        )
        + "</details>"
    )
    return card, bool(button)


def _render_relationship_cards(state: Any) -> list[str]:
    cards = []
    state.symbol_relationships_have_more = False
    for group_index, (key, group) in enumerate(
        state.hub.get("symbol_relationships", {}).items()
    ):
        if not group["count"]:
            continue
        card, has_more = _render_relationship_group(key, group, group_index, state)
        cards.append(card)
        state.symbol_relationships_have_more |= has_more
    return cards


def render_symbol_relationship_section(state: Any) -> None:
    state.relationship_cards = _render_relationship_cards(state)
    state.symbol_relationships_section = (
        '<div class="block" id="arch-symbol-relationships"><h2>Symbol Relationship Evidence</h2><p class="notice">Static observations and inferred associations, not runtime activation or test coverage. Unresolved names remain unresolved. Expand a relationship type to see its evidence.'
        + (
            " Five examples are shown initially; use Show more for additional examples."
            if state.symbol_relationships_have_more
            else ""
        )
        + '</p><div class="grid">'
        + "".join(state.relationship_cards)
        + "</div></div>"
        if state.relationship_cards
        else ""
    )
