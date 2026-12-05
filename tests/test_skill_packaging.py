from __future__ import annotations

import re
from pathlib import Path

import yaml

from skills.artifact_registry import (
    SKILL_NAME,
    SKILL_VERSION,
    declared_artifact_names,
    minimal_artifact_names,
)
from skills.generate_skill_yaml import generate_skill_yaml

ROOT = Path(__file__).resolve().parents[1]


def test_agent_skill_frontmatter_and_license_contract():
    skill_path = ROOT / "skills" / "SKILL.md"
    text = skill_path.read_text(encoding="utf-8")
    _, frontmatter, _ = text.split("---", 2)
    metadata = yaml.safe_load(frontmatter)

    assert metadata["name"] == SKILL_NAME
    assert metadata["version"] == SKILL_VERSION
    assert metadata["license"] == "MIT"
    assert metadata["entrypoint"] == "python -m skills.onboarding_skill"
    assert metadata["limitations"]
    assert metadata["outputs_default"] == 46
    assert metadata["outputs_minimal"] == 6
    assert len(text.splitlines()) < 500
    assert (ROOT / "LICENSE").is_file()

    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    project_version = re.search(r'(?m)^version = "([^"]+)"', project)
    assert project_version is not None
    assert project_version.group(1) == SKILL_VERSION


def test_skill_yaml_outputs_are_generated_from_registry(tmp_path):
    skill_yaml = ROOT / "skills" / "skill.yaml"
    metadata = yaml.safe_load(skill_yaml.read_text(encoding="utf-8"))
    assert metadata["outputs"] == declared_artifact_names()
    assert metadata["version"] == SKILL_VERSION
    assert len(metadata["outputs"]) == 47
    assert len(minimal_artifact_names()) == 6

    generated = tmp_path / "skill.yaml"
    generated.write_text(skill_yaml.read_text(encoding="utf-8"), encoding="utf-8")
    generate_skill_yaml(generated)
    assert yaml.safe_load(generated.read_text(encoding="utf-8")) == metadata


def test_json_schemas_cover_required_skill_artifacts():
    schema_dir = ROOT / "skills" / "schemas"
    assert {
        path.name for path in schema_dir.glob("*.schema.json")
    } == {
        "repository_map.schema.json",
        "architecture_map.schema.json",
        "domain_map.schema.json",
        "knowledge_hub.schema.json",
    }
