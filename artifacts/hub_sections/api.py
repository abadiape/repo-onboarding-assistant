"""Knowledge Hub HTML section rendering."""

# ruff: noqa: F403, F405
from __future__ import annotations

from typing import Any

from artifacts.hub_sections._shared import *


def prepare_module_and_api_navigation(state: Any) -> None:
    state.modules_nav = (
        f'<a href="#modules">{state.modules_title}</a>' if state.modules else ""
    )
    state.inventory = state.hub.get("api_inventory", {})
    state.endpoints = state.inventory.get("endpoints", [])
    state.warnings = state.inventory.get("warnings", [])
    state.api_nav = (
        '<a href="#apis">API Inventory</a>' if state.endpoints or state.warnings else ""
    )


def _render_specification_api_card(item: dict[str, Any]) -> str:
    return (
        f"""<details class="card api-card"><summary>{_e(item["method"])} <span>{_e(item["specification"])}</span></summary><p><strong>Direction:</strong> Unknown; the specification alone does not establish whether this project exposes or consumes the API.</p>"""
        + (
            f"<p><strong>Operation ID:</strong> {_e(item['operation_id'])}</p>"
            if item.get("operation_id")
            else ""
        )
        + (
            f"<p><strong>Summary:</strong> {_e(item['summary'])}</p>"
            if item.get("summary")
            else ""
        )
        + f"<p><strong>Evidence:</strong> {_e(item['source'])}</p></details>"
    )


def _render_declared_api_card(item: dict[str, Any]) -> str:
    return (
        f"""<details class="card api-card"><summary>{_e(item["method"])} <span>{_e(item["module"])}</span></summary><p><strong>Declared service:</strong> {_e(item["service"] or "Not specified")}::{_e(item["service_method"] or "Not specified")}</p><p><strong>Access resources:</strong> {_e(", ".join(item["resources"]) or "Not specified")}</p><p><strong>Service parameters:</strong> {_e(_api_parameters(item))}</p><p><strong>Return type:</strong> {_e(item.get("return_type") or "Not documented")}</p>"""
        + (
            f"<p><strong>Configured parameter names:</strong> {_e(', '.join(item['forced_parameters']))}</p>"
            if item["forced_parameters"]
            else ""
        )
        + f"<p><strong>Evidence:</strong> {_e(item['source'])}"
        + (f"; {_e(item['contract_source'])}" if item.get("contract_source") else "")
        + "</p></details>"
    )


def render_api_card(item: dict[str, Any]) -> str:
    if item.get("specification"):
        return _render_specification_api_card(item)
    return _render_declared_api_card(item)


def _group_api_endpoints(
    endpoints: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for item in endpoints:
        groups.setdefault(item["path"], []).append(item)
    return groups


def _render_api_groups(groups: dict[str, list[dict[str, Any]]]) -> str:
    return "".join(
        (
            f"""<details class="card api-group"><summary><span class="api-path">{_e(path)}</span> <span>({len(items)} declaration{("s" if len(items) != 1 else "")}: {_e(", ".join(dict.fromkeys((item["method"] for item in items))))})</span></summary><div class="stack api-methods">"""
            + "".join((render_api_card(item) for item in items))
            + "</div></details>"
            for path, items in sorted(
                groups.items(), key=lambda entry: (entry[0].casefold(), entry[0])
            )
        )
    )


def _render_api_section(state: Any) -> str:
    if not state.api_nav:
        return ""
    return (
        '<section id="apis"><h2>API Inventory</h2><p class="notice">This inventory lists API declarations found in local specifications and supported framework configuration. Specifications may describe APIs exposed or consumed by the project; their direction and use cannot be inferred. Platform and vendor routes and outbound service calls are not inventoried.</p>'
        + (
            '<p class="notice">Magento service routes are project-owned webapi.xml declarations. Storefront code or external clients may call them; their implementations may use local data or call external services. Service parameters are not necessarily HTTP parameters.</p>'
            if any(item.get("direction") == "incoming" for item in state.endpoints)
            else ""
        )
        + f"""<p class="notice">The inventory can be generated from a local clone without access to a running environment. Paths are source declarations, not complete URLs: base URLs and deployment prefixes can vary by environment, as can deployed code, enabled modules and route overrides. Confirm effective URLs, access, request and response behavior, and business criticality with maintainers when possible.</p><p>{len(state.endpoints)} API declaration{("s" if len(state.endpoints) != 1 else "")} across {len(state.api_groups)} path{("s" if len(state.api_groups) != 1 else "")}</p>"""
        + (_list(state.warnings, "") if state.warnings else "")
        + (
            '<label for="api-search">Filter declarations</label> <input id="api-search" type="search" placeholder="Method, path, source or operation"><p id="api-count" role="status"></p><div class="stack">'
            + state.api_cards
            + "</div>"
            if state.endpoints
            else ""
        )
        + "</section>"
    )


def render_api_inventory(state: Any) -> None:
    state.api_groups = _group_api_endpoints(state.endpoints)
    state.api_cards = _render_api_groups(state.api_groups)
    state.api_section = _render_api_section(state)
