"""Secret redaction for generated Markdown, HTML, and JSON artifacts."""
from __future__ import annotations

import json
import re
from typing import Any

_PATTERNS = (
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"gh[po]_[A-Za-z0-9]{20,}"),
    re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?"
        r"-----END [A-Z0-9 ]*PRIVATE KEY-----",
        re.IGNORECASE | re.DOTALL,
    ),
)
_ASSIGNMENT = re.compile(
    r"(?i)((?:aws_secret(?:_[a-z0-9]+)*|password)\s*(?::=|=|:)\s*)"
    r'(?:"[^"\r\n]*"|\'[^\'\r\n]*\'|[^\s,;<>]+?(?=(?:\\[nrt]|[\s,;<>]|$)))'
)
_SECRET_FIELD = re.compile(r"^(?:aws_secret(?:_[a-z0-9]+)*|password)$", re.IGNORECASE)


def redact_text(value: str) -> tuple[str, int]:
    """Redact recognized secret forms in text and return the replacement count."""
    count = 0
    for pattern in _PATTERNS:
        value, replacements = pattern.subn("[REDACTED]", value)
        count += replacements

    def redact_assignment(match: re.Match[str]) -> str:
        nonlocal replacements
        prefix = match.group(1)
        secret = match.group(0)[len(prefix):]
        quote = secret[0] if secret.startswith(("'", '"')) else ""
        if secret.strip("'\"") == "[REDACTED]":
            return match.group(0)
        replacements += 1
        replacement = f"{quote}[REDACTED]{quote}" if quote else "[REDACTED]"
        return prefix + replacement

    replacements = 0
    value = _ASSIGNMENT.sub(redact_assignment, value)
    return value, count + replacements


def redact_payload(value: Any) -> tuple[Any, int]:
    """Redact secrets recursively while preserving JSON-compatible structure."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        redacted_items: list[Any] = []
        count = 0
        for item in value:
            redacted, replacements = redact_payload(item)
            redacted_items.append(redacted)
            count += replacements
        return redacted_items, count
    if isinstance(value, dict):
        redacted_mapping: dict[Any, Any] = {}
        count = 0
        for key, item in value.items():
            redacted_key = key
            if isinstance(key, str):
                redacted_key, replacements = redact_text(key)
                count += replacements
            if redacted_key in redacted_mapping:
                base_key = redacted_key
                suffix = 2
                while redacted_key in redacted_mapping:
                    redacted_key = f"{base_key}_{suffix}"
                    suffix += 1
            if isinstance(key, str) and _SECRET_FIELD.fullmatch(key):
                has_secret = bool(item) and item != "[REDACTED]"
                redacted_mapping[redacted_key] = "[REDACTED]" if has_secret else item
                count += int(has_secret)
                continue
            redacted_item, replacements = redact_payload(item)
            redacted_mapping[redacted_key] = redacted_item
            count += replacements
        return redacted_mapping, count
    return value, 0


def redact_artifact_content(name: str, content: Any) -> tuple[Any, int]:
    """Redact supported artifact content without reformatting unchanged files."""
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if suffix not in {"md", "html", "json"}:
        return content, 0
    if suffix == "json" and isinstance(content, str):
        parsed = json.loads(content)
        redacted, count = redact_payload(parsed)
        if count:
            return json.dumps(redacted, ensure_ascii=False, indent=2) + "\n", count
        return content, 0
    if suffix == "json":
        return redact_payload(content)
    if isinstance(content, str):
        return redact_text(content)
    return content, 0
