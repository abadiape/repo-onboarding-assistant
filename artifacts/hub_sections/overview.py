"""Knowledge Hub HTML section rendering."""

# ruff: noqa: F403, F405
from __future__ import annotations

from typing import Any

from artifacts.hub_sections._shared import *


def _render_overview_details(human_overview: dict[str, Any]) -> str:
    workflow = human_overview.get("primary_workflow")
    capability = human_overview.get("primary_capability")
    result = ""
    if workflow not in (None, "", "Not identified"):
        result += f"<p><strong>Primary workflow:</strong> {_e(workflow)}</p>"
    if capability not in (None, "", "Not identified"):
        result += f"<p><strong>Primary capability:</strong> {_e(capability)}</p>"
    return result


def _render_detected_technologies(architecture: dict[str, Any]) -> str:
    frameworks = architecture.get("frameworks", [])
    languages = architecture.get("languages", [])
    if not frameworks and not languages:
        return ""
    technologies = ", ".join(dict.fromkeys(frameworks + languages))
    return f"<p><strong>Detected technologies:</strong> {_e(technologies)}</p>"


def _render_route_summary(route_entries: list[dict[str, Any]]) -> str:
    if not route_entries:
        return ""
    files = ", ".join(sorted({item["file"] for item in route_entries}))
    return (
        f'<p><strong>Static route declarations:</strong> {len(route_entries)} '
        f"in {_e(files)}</p>"
    )


def render_repository_guide(state: Any) -> None:
    state.overview = state.hub["overview"]
    state.days = state.hub["learning_path"]
    state.onboarding = state.hub.get("onboarding_experience", {})
    state.human_overview = state.onboarding.get("repository_overview", {})
    state.guide = state.onboarding.get("start_here", {})
    state.architecture = state.hub["architecture"]
    state.technical = (
        "repository_archetype" in state.hub
        and state.hub["repository_archetype"]["archetype"]
        != RepositoryArchetype.BUSINESS_APPLICATION.value
    )
    state.artifact_sizes = state.hub.get("artifact_sizes", {})
    state.route_entries = [
        item
        for item in state.architecture.get("entry_points", [])
        if is_route_entry(item)
    ]
    state.summary = state.human_overview.get("summary", "")
    state.purpose = (
        state.human_overview.get("purpose", "")
        or state.summary
        or state.overview["purpose"]
    )
    state.summary_paragraph = (
        f"<p>{_e(state.summary)}</p>"
        if state.summary and state.summary.casefold() not in state.purpose.casefold()
        else ""
    )
    state.overview_section = (
        f'<section id="overview"><h2>Repository Guide</h2><div class="card">'
        f"{state.summary_paragraph}<p><strong>Purpose:</strong> {_e(state.purpose)}</p>"
        + _render_overview_details(state.human_overview)
        + _render_detected_technologies(state.architecture)
        + _render_route_summary(state.route_entries)
        + '<p><a href="#learning-path">Start the learning path</a></p></div>'
    )


def _render_feature_card(item: dict[str, Any]) -> str:
    leads = item.get("source_leads", [])
    description = f"<p>{_e(item['description'])}</p>" if item.get("description") else ""
    if not leads:
        lead_content = "<p>No related source-name match found.</p>"
    else:
        rows = "".join(
            f"<li><code>{_e(lead['symbol'])}</code> — "
            f"<code>{_e(lead['path'])}:{_e(lead['line'])}</code></li>"
            for lead in leads
        )
        lead_content = (
            "<p><strong>Related source leads (matched by name):</strong></p><ul>"
            + rows + "</ul>"
        )
    return (
        f'<article class="card"><h4>{_e(item["title"])}</h4>{description}'
        f'<p class="notice">README claim: <code>{_e(item["path"])}:'
        f'{_e(item["line"])}</code> · Unverified</p>{lead_content}</article>'
    )


def _render_readme_claim_groups(state: Any) -> str:
    supported = state.supported_leads
    unmatched = state.unmatched
    content = ""
    if supported:
        content += '<div class="grid">' + "".join(
            _render_feature_card(item) for item in supported[:TOP_K]
        ) + "</div>"
    if len(supported) > 5:
        content += (
            f'<details class="block"><summary>Show {len(supported) - 5} more claims '
            'with source leads</summary><div class="grid">'
            + "".join(_render_feature_card(item) for item in supported[5:])
            + "</div></details>"
        )
    if unmatched:
        content += (
            f'<details class="block"><summary>Unverified claims without source-name '
            f'matches ({len(unmatched)})</summary><div class="grid">'
            + "".join(_render_feature_card(item) for item in unmatched)
            + "</div></details>"
        )
    return content


def render_readme_feature_claims(state: Any) -> None:
    state.readme_features = state.hub.get("readme_features", {})
    state.readme_items = state.readme_features.get("items", [])
    if not any(item.get("source_leads") for item in state.readme_items):
        return
    state.supported_leads = [
        item for item in state.readme_items if item.get("source_leads")
    ]
    state.unmatched = [
        item for item in state.readme_items if not item.get("source_leads")
    ]
    state.overview_section += (
        '<div class="block" id="readme-features"><h3>README feature claims</h3>'
        '<p class="notice">These are the repository’s own claims, not verified behavior. '
        'Source-name matches are investigation leads and do not establish that a claim is '
        'implemented, complete, active, or applicable to this repository.</p>'
        + _render_readme_claim_groups(state)
        + (
            f'<p class="notice">{_e(state.readme_features["omitted"])} additional README '
            "claims are not shown.</p>"
            if state.readme_features.get("omitted") else ""
        )
        + (
            '<p class="notice">Only the first 200,000 characters of the README were '
            "analyzed for feature claims.</p>"
            if state.readme_features.get("read_truncated") else ""
        )
        + "</div>"
    )
