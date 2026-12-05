"""Refresh skill.yaml outputs from the artifact registry."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from skills.artifact_registry import SKILL_VERSION, declared_artifact_names


def generate_skill_yaml(path: Path | None = None) -> None:
    metadata_path = path or Path(__file__).with_name("skill.yaml")
    metadata: Any = yaml.safe_load(metadata_path.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict):
        raise ValueError(f"Expected a YAML mapping in {metadata_path}")
    metadata["version"] = SKILL_VERSION
    metadata["outputs"] = declared_artifact_names()
    metadata_path.write_text(
        yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )


if __name__ == "__main__":
    generate_skill_yaml()
