# Version bump procedure

The skill release version is `SKILL_VERSION` in
[`artifact_registry.py`](../artifact_registry.py). The project package version
in the root `pyproject.toml` and the `version` field in `SKILL.md` frontmatter
must match it.

For a version bump:

1. Update `SKILL_VERSION` and `pyproject.toml`'s `[project].version`.
2. Update the `version` field in `SKILL.md` frontmatter.
3. Run `python -m skills.generate_skill_yaml` to refresh `skill.yaml` outputs
   and version from the registry.
4. Run `pytest -q` and verify the manifest reports the new
   `skill_version`.

The output list in `skill.yaml` is generated from artifact registrations in
`artifact_registry.py`; edit that registry rather than hand-editing the YAML
outputs list. `knowledge_hub.json` has its own `schema_version`, which should
be bumped only for an incompatible Knowledge Hub data shape change.
