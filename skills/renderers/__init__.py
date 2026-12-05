"""Registry for output-family renderers."""
from __future__ import annotations

from skills.renderers.architecture import render_architecture
from skills.renderers.business import render_business
from skills.renderers.hub import render_hub
from skills.renderers.summary import render_summary
from skills.renderers.types import Analysis, ArtifactPayload, Model, Renderer

RENDERERS: dict[str, Renderer] = {
    "summary": render_summary,
    "architecture": render_architecture,
    "business": render_business,
    "hub": render_hub,
}

__all__ = ["Analysis", "ArtifactPayload", "Model", "RENDERERS", "Renderer"]
