"""HTML escaping helpers shared by artifact renderers."""
from __future__ import annotations

import re
from html import escape


def escape_html(value: object) -> str:
    return escape(str(value), quote=True)


def inline_code(value: str) -> str:
    """Escape text, rendering `backtick` spans as <code> elements."""
    parts = re.split(r"(`[^`]+`)", value)
    return "".join(
        f"<code>{escape_html(part[1:-1])}</code>" if part.startswith("`") and part.endswith("`")
        else escape_html(part)
        for part in parts
    )
