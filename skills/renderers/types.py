"""Types shared by the artifact renderer modules."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, TypeAlias

from models.business_narrative import BusinessNarrative
from models.models import RepositoryModel

if TYPE_CHECKING:
    from skills.onboarding_skill import AnalysisResult

Model: TypeAlias = RepositoryModel
ArtifactPayload: TypeAlias = dict[str, Any]


@dataclass(frozen=True)
class Analysis:
    result: AnalysisResult
    narrative: BusinessNarrative
    module_graph: str | None = None


Renderer: TypeAlias = Callable[[Model, Analysis], ArtifactPayload]
