"""Dependency-free validation for the JSON Schema subset used by skill outputs."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_SCHEMAS = {
    "repository_map.json": "repository_map.schema.json",
    "architecture_map.json": "architecture_map.schema.json",
    "domain_map.json": "domain_map.schema.json",
    "knowledge_hub.json": "knowledge_hub.schema.json",
}


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    raise ValueError(f"Unsupported JSON Schema type: {expected}")


def _validate(value: Any, schema: dict[str, Any], location: str) -> None:
    expected_type = schema.get("type")
    if expected_type is not None and not _matches_type(value, expected_type):
        actual_type = "null" if value is None else type(value).__name__
        raise ValueError(f"{location}: expected {expected_type}, got {actual_type}")

    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{location}: value is not one of {schema['enum']!r}")

    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                raise ValueError(f"{location}: missing required property {key!r}")
        properties = schema.get("properties", {})
        for key, child_schema in properties.items():
            if key in value:
                _validate(value[key], child_schema, f"{location}.{key}")
        additional = schema.get("additionalProperties", True)
        if additional is False:
            unknown = value.keys() - properties.keys()
            if unknown:
                raise ValueError(
                    f"{location}: unexpected property {sorted(unknown)[0]!r}"
                )
        elif isinstance(additional, dict):
            for key in value.keys() - properties.keys():
                _validate(value[key], additional, f"{location}.{key}")

    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            _validate(item, schema["items"], f"{location}[{index}]")


def validate_json_artifact(name: str, value: Any) -> None:
    schema_name = _SCHEMAS.get(name)
    if schema_name is None:
        return

    schema_path = Path(__file__).with_name("schemas") / schema_name
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"{name} is not valid JSON: {exc.msg} at line {exc.lineno}, "
                f"column {exc.colno}"
            ) from exc
    try:
        _validate(value, schema, "$")
    except ValueError as exc:
        raise ValueError(f"{name} failed schema validation: {exc}") from exc
