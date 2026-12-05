"""Knowledge Hub HTML section rendering."""

# ruff: noqa: F403, F405
from __future__ import annotations

from typing import Any

from artifacts.hub_sections._shared import *


def _prepare_capabilities_by_name(state: Any) -> None:
    state.capabilities_by_name = {
        item["name"].strip().casefold(): item
        for item in state.hub["architecture"].get("architectural_capabilities", [])
    }


def _concept_explanations(
    concept: dict[str, Any], capability: dict[str, Any] | None
) -> tuple[str, str]:
    explanation = concept["explanation"].strip()
    description = capability["description"].strip() if capability else ""
    if explanation and description and explanation.casefold() in description.casefold():
        explanation = ""
    elif (
        explanation and description and description.casefold() in explanation.casefold()
    ):
        description = ""
    return description, explanation


def _render_concept_cards(state: Any) -> None:
    state.concept_cards = []
    for state.concept in state.onboarding.get("core_concepts", []):
        state.capability = state.capabilities_by_name.pop(
            state.concept["name"].strip().casefold(), None
        )
        state.description, state.explanation = _concept_explanations(
            state.concept, state.capability
        )
        state.concept_cards.append(
            f"""<article class="card"><h4>{_e(state.concept["name"])}</h4>"""
            + (f"<p>{_e(state.description)}</p>" if state.description else "")
            + (f"<p>{_e(state.explanation)}</p>" if state.explanation else "")
            + (
                f"<p>{_e(state.concept['importance'])}</p>"
                if state.concept["importance"]
                else ""
            )
            + "</article>"
        )


def _render_additional_capabilities(state: Any) -> None:
    state.additional_capabilities = "".join(
        (
            f"""<article class="card"><h4>{_e(item["name"])}</h4><p>{_e(item["description"])}</p></article>"""
            for item in state.capabilities_by_name.values()
        )
    )


def _render_route_content(state: Any) -> None:
    state.route_content = (
        '<div class="block"><h3>Observed API route declarations</h3><p>Static declarations; routes may be partial and do not establish runtime behavior.</p><ul>'
        + "".join(
            (
                "<li><code>"
                + _e(", ".join(item.get("http_methods", [])) or "Method not inferred")
                + " "
                + _e(item.get("route") or "Path not inferred")
                + "</code> — "
                + _e(item["symbol"])
                + " (<code>"
                + _e(item["file"])
                + "</code>)</li>"
                for item in state.route_entries
            )
        )
        + '</ul><p><a href="#arch-entry-points">Explore entry point evidence in Architecture &amp; Evidence</a></p></div>'
        if state.route_entries
        else ""
    )


def _render_capabilities_content(state: Any) -> None:
    state.capabilities_content = (
        '<div class="block" id="core-concepts"><h3>Capabilities</h3><p>Capabilities describe what the repository can do.</p><div class="stack">'
        + "".join(state.concept_cards)
        + "</div>"
        + (
            f"""<div class="block">{("<h3>More Capabilities</h3>" if state.concept_cards else "")}<div class="stack">{state.additional_capabilities}</div></div>"""
            if state.additional_capabilities
            else ""
        )
        + (
            '<p><a href="#arch-capabilities">See capability evidence in Architecture &amp; Evidence</a></p>'
            if state.hub["architecture"].get("architectural_capabilities")
            else ""
        )
        + "</div>"
        if state.concept_cards or state.additional_capabilities
        else ""
    )


def render_capability_section(state: Any) -> None:
    _prepare_capabilities_by_name(state)
    _render_concept_cards(state)
    _render_additional_capabilities(state)
    _render_route_content(state)
    _render_capabilities_content(state)


def _group_findings_by_title(state: Any) -> None:
    state.findings_by_title = {}
    for state.finding in state.onboarding.get("important_findings", []):
        state.findings_by_title.setdefault(
            state.finding["title"].strip().casefold(), []
        ).append(state.finding)


def _render_human_workflow(state: Any, workflow: dict[str, Any]) -> str:
    description = workflow["description"]
    related = state.findings_by_title.pop(workflow["name"].strip().casefold(), [])
    details = _render_workflow_details(workflow)
    findings = []
    seen = {description.strip().casefold()}
    for finding in related:
        explanation = finding["explanation"].strip()
        if explanation and explanation.casefold() not in seen:
            findings.append(f"<p><strong>Finding:</strong> {_e(explanation)}</p>")
            seen.add(explanation.casefold())
    return (
        f'<article class="card"><h4>{_e(workflow["name"])}</h4>'
        f"<p>{_e(description)}</p>" + "".join(findings) + details + "</article>"
    )


def _render_workflow_details(workflow: dict[str, Any]) -> str:
    stages = workflow.get("stages", [])
    capabilities = workflow.get("capabilities", [])
    if not stages and not capabilities:
        return ""
    stage_content = (
        "<ol>"
        + "".join(
            f"<li><strong>{_e(stage['title'])}</strong> — {_e(stage['description'])}</li>"
            for stage in stages
        )
        + "</ol>"
        if stages
        else ""
    )
    capability_content = (
        f"<p><strong>Contributing capabilities:</strong> {_e(', '.join(capabilities))}</p>"
        if capabilities
        else ""
    )
    return (
        "<details><summary>Stages and contributing capabilities</summary>"
        + stage_content
        + capability_content
        + "</details>"
    )


def _prepare_remaining_workflows(state: Any) -> None:
    state.remaining_findings = [
        item for group in state.findings_by_title.values() for item in group
    ]
    state.static_flows = _distinct_representative_flows(
        state.architecture.get("architectural_flows", [])
    )


def prepare_workflow_sections(state: Any) -> None:
    state.domain_workflows = state.hub["architecture"].get("domain_workflows", [])
    _group_findings_by_title(state)
    state.human_workflow_cards = [
        _render_human_workflow(state, workflow) for workflow in state.domain_workflows
    ]
    _prepare_remaining_workflows(state)


def render_workflow_subsections(state: Any) -> None:
    state.static_flow_content = (
        '<div class="block"><h3>Representative static call paths</h3><p>These are resolved calls, not runtime traces or complete workflows.</p><div class="stack">'
        + "".join(
            (
                f"""<article class="card"><h4>{_e(item["title"])}</h4><p>{_e(item["purpose"])}</p>"""
                + _representative_path(item.get("representative_path", []), "Path")
                + "</article>"
                for item in state.static_flows[:TOP_K]
            )
        )
        + '</div><p><a href="#arch-architectural-flows">Explore representative static call paths in Architecture &amp; Evidence</a></p></div>'
        if state.static_flows
        else ""
    )
    state.workflow_content = (
        '<div class="block" id="workflows"><h3>Workflows</h3><p>Workflows bring capabilities together to accomplish larger activities.</p><div class="stack">'
        + "".join(state.human_workflow_cards)
        + '</div><p><a href="#arch-workflows">Explore workflow evidence in Architecture &amp; Evidence</a></p>'
        + "</div>"
        if state.human_workflow_cards
        else ""
    )
    state.findings_content = (
        '<div class="block" id="workflow-findings"><h3>Other Important Findings</h3><div class="stack">'
        + "".join(
            (
                f"""<article class="card"><h4>{_e(item["title"])}</h4><p>{_e(item["explanation"])}</p></article>"""
                for item in state.remaining_findings
            )
        )
        + "</div></div>"
        if state.remaining_findings
        else ""
    )


def render_capabilities_workflows_section(state: Any) -> None:
    state.topics = (
        '<a href="#core-concepts">Capabilities</a>'
        if state.capabilities_content
        else ""
    ) + ('<a href="#workflows">Workflows</a>' if state.workflow_content else "")
    state.content = (
        state.capabilities_content
        + state.route_content
        + state.workflow_content
        + state.findings_content
        + state.static_flow_content
    )
    if state.hub["workflows"] and (not state.technical):
        state.content += '<div class="block"><h3>Business workflow leads</h3><p>These are heuristic associations between capabilities, domains, and modules, not verified execution sequences. <a href="#business-workflows">Explore business workflow leads</a> in the Business view.</p></div>'
    state.capabilities_workflows_section = (
        '<section id="capabilities-workflows"><h2>Capabilities &amp; Workflows</h2>'
        + (
            "<p>These are inferred from static evidence, not observed runtime execution.</p>"
            if state.content
            else '<p class="empty">No capability or workflow evidence was inferred.</p>'
        )
        + (
            '<div class="section-jump" role="navigation" aria-label="Capabilities and workflows topics"><strong>Jump to:</strong>'
            + state.topics
            + "</div>"
            if state.topics
            else ""
        )
        + state.content
        + "</section>"
    )
