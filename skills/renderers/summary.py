"""Render the repository summary and onboarding path."""
from __future__ import annotations

from analyzers.onboarding_analyzer import (
    render_learning_path_markdown,
    render_summary_markdown,
)
from models.models import RepositoryModel
from skills.renderers.types import Analysis, ArtifactPayload


def render_summary(model: RepositoryModel, analysis: Analysis) -> ArtifactPayload:
    return {
        "summary.md": render_summary_markdown(model, analysis.result.insights),
        "learning_path.md": render_learning_path_markdown(model, analysis.result.insights),
    }
