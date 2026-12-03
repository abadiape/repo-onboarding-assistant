"""Display helpers for detected route declarations."""
from __future__ import annotations

import re
from typing import Any

from analyzers.route_facts import is_django_route_entry


_DJANGO_NAMED_GROUP = re.compile(r"\(\?P<([A-Za-z_]\w*)>(?:\\.|[^()])+\)")
_DJANGO_OPTIONAL_SEGMENT = re.compile(r"\(\?:" + _DJANGO_NAMED_GROUP.pattern + r"/\)\?")


def is_django_regex_route(item: dict[str, Any]) -> bool:
    syntax = item.get("route_syntax")
    return is_django_route_entry(item) and (
        syntax == "regex"
        or (syntax is None and bool(re.search(r"\bre_path\s*\(", item.get("evidence", ""))))
    )


def readable_django_pattern(pattern: str) -> str | None:
    parts = []
    index = 1 if pattern.startswith("^") else 0
    while index < len(pattern):
        if pattern[index] == "$" and index == len(pattern) - 1:
            break
        optional = _DJANGO_OPTIONAL_SEGMENT.match(pattern, index)
        if optional:
            parts.append(f"[{{{optional.group(1)}}}/]")
            index = optional.end()
            continue
        group = _DJANGO_NAMED_GROUP.match(pattern, index)
        if group:
            parts.append(f"{{{group.group(1)}}}")
            index = group.end()
            continue
        char = pattern[index]
        if char == "\\" and index + 1 < len(pattern) and pattern[index + 1] in r".^$*+?\|()-/":
            parts.append(pattern[index + 1])
            index += 2
        elif char == ".":
            parts.append("{any character}")
            index += 1
        elif char not in r"\^$*+?{}[]|()":
            parts.append(char)
            index += 1
        else:
            return None
    return "".join(parts)
