"""Knowledge Hub HTML section rendering."""

# ruff: noqa: F403, F405
from __future__ import annotations

from typing import Any

from artifacts.hub_sections._shared import *


def _prepare_learning_inputs(state: Any) -> None:
    state.recommended_files = {
        item["path"]: item for item in state.onboarding.get("recommended_files", [])
    }
    state.stages = state.onboarding.get("learning_path", [])
    state.stage_files = {
        path for stage in state.stages for path in stage["recommended_files"]
    }
    state.file_actions = {
        f"{action} {path}".casefold(): path
        for path in state.stage_files | set(state.recommended_files)
        for action in ("Read", "Follow")
    }
    state.stage_titles = {
        stage["title"].strip().casefold(): index
        for (index, stage) in enumerate(state.stages)
    }
    state.stage_guidance = {}
    state.file_guidance = {}
    state.starting_advice = []

def _add_recommendation_guidance(state: Any, item: dict[str, Any]) -> None:
    title = item["title"].strip()
    explanation = item["explanation"].strip()
    path = state.file_actions.get(title.casefold())
    if path is not None:
        if not state.recommended_files.get(path, {}).get("reason") and explanation:
            state.file_guidance.setdefault(path, explanation)
        return
    stage_title = "Explore " + title[6:] if title.casefold().startswith("learn ") else title
    stage_index = state.stage_titles.get(stage_title.casefold())
    if stage_index is None:
        state.starting_advice.append(item)
        return
    objective = state.stages[stage_index]["objective"].strip()
    if explanation and explanation.casefold() != objective.casefold():
        state.stage_guidance.setdefault(stage_index, []).append(explanation)


def prepare_learning_guidance(state: Any) -> None:
    _prepare_learning_inputs(state)
    for item in state.guide.get("recommendations", []):
        _add_recommendation_guidance(state, item)


def _render_reading_list(state: Any, paths: list[str]) -> str:
    if not paths:
        return '<p class="empty">No specific files identified.</p>'
    rows = []
    for path in paths:
        item = state.recommended_files.get(path, {})
        reason = item.get("reason", "") or state.file_guidance.get(path, "")
        priority = item.get("priority", "")
        rows.append(
            "<li>" + (f"{_e(reason)} &mdash; " if reason else "")
            + f"<code>{_e(path)}</code>"
            + (f" <span>(Priority: {_e(priority)})</span>" if priority else "")
            + "</li>"
        )
    return "<ul>" + "".join(rows) + "</ul>"


def _render_starting_advice(state: Any) -> str:
    if not state.starting_advice:
        return ""
    rows = "".join(
        f"<li><strong>{_e(item['title'])}</strong><p>{_e(item['explanation'])}</p></li>"
        for item in state.starting_advice
    )
    return f'<div class="card"><h3>Before you begin</h3><ul>{rows}</ul></div>'


def _render_learning_stages(state: Any) -> str:
    if not state.stages:
        return '<p class="empty">No evidence-backed learning stages were inferred.</p>'
    cards = []
    for index, stage in enumerate(state.stages, 1):
        guidance = "".join(
            f"<p>{_e(text)}</p>" for text in state.stage_guidance.get(index - 1, [])
        )
        reading = (
            f"<strong>Read:</strong>{_render_reading_list(state, stage['recommended_files'])}"
            if stage["recommended_files"] else ""
        )
        cards.append(
            f'<article class="card"><h3>Stage {index}: {_e(stage["title"])}</h3>'
            f"<p>{inline_code(stage['objective'])}</p>{guidance}{reading}"
            f"<p><strong>Outcome:</strong> {_e(stage['expected_outcome'])}</p></article>"
        )
    return "".join(cards)


def _render_deferred_areas(state: Any) -> str:
    if not state.deferred_areas:
        return ""
    paths = [f"{item['path']}: {item['reason']}" for item in state.deferred_areas]
    return (
        "<h2>Ignore For Now</h2><p>Revisit these areas when your task requires them.</p>"
        + _list(paths, "")
    )

def render_learning_path_section(state: Any) -> None:
    state.additional_files = [
        path for path in state.recommended_files if path not in state.stage_files
    ]
    state.deferred_areas = state.onboarding.get("ignore_for_now", [])
    state.learning_path_section = (
        '<section id="learning-path"><h2>Learning Path</h2>'
        + (
            f"<p>{_e(state.guide['rationale'])}</p>"
            if state.guide.get("rationale")
            else ""
        )
        + _render_starting_advice(state)
        + '<div class="stack">' + _render_learning_stages(state) + "</div>"
        + (
            f'<div class="block"><h2>Additional Files</h2>'
            f'{_render_reading_list(state, state.additional_files)}</div>'
            if state.additional_files
            else ""
        )
        + _render_deferred_areas(state)
        + "</section>"
    )
