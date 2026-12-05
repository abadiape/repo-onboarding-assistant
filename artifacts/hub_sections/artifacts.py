"""Knowledge Hub HTML section rendering."""

# ruff: noqa: F403, F405
from __future__ import annotations

from typing import Any

from artifacts.hub_sections._shared import *


def _render_week(state: Any) -> str:
    return "".join(
        (
            f"""<article class="card day"><span>{("Step" if state.technical else "Day")} {index}</span><div><h3>{_e(day["title"])}</h3><p>{inline_code(day["detail"])}</p></div></article>"""
            for (index, day) in enumerate(state.days, 1)
        )
    )


def _render_workflows(state: Any) -> str:
    return (
        "".join(
            (
                f"""<article class="card"><h3>{_e(item["name"])}</h3><p>{_e(item["purpose"])}</p><p><strong>Associated domains:</strong> {_e(", ".join(item["domains"]) or "Not inferred")}</p>"""
                + (
                    f"<p><strong>Modules:</strong> {_e(', '.join(item['modules'][:TOP_K]))}</p>"
                    if item["modules"]
                    else ""
                )
                + "</article>"
                for item in state.hub["workflows"]
            )
        )
        or '<p class="empty">No actionable business workflows were inferred.</p>'
    )


def _render_artifact_rows(state: Any) -> str:
    state.descriptions = state.hub.get("artifact_descriptions", {})
    return "".join(
        (
            f'''<tr><th scope="row"><a href="{quote(name, safe="")}">{_e(name)}</a></th><td>{_e(state.descriptions.get(name) or "Description unavailable.")}</td>'''
            + _artifact_size_cell(name, state.artifact_sizes)
            + "</tr>"
            for name in state.hub["artifacts"]
        )
    )


def render_week_and_artifacts(state: Any) -> None:
    state.week = _render_week(state)
    state.workflows = _render_workflows(state)
    state.artifact_rows = _render_artifact_rows(state)
    state.artifacts = (
        f'<div class="artifact-table-container"><table class="artifact-list"><thead><tr><th scope="col">File</th><th scope="col">Description</th><th scope="col">Size</th></tr></thead><tbody>{state.artifact_rows}</tbody></table></div>'
        if state.artifact_rows
        else '<p class="empty">No artifacts are available.</p>'
    )
