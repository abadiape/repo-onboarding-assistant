"""Scan io."""
from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ScanContext:
    """Per-scan state shared by readers so each file is read from disk once."""

    root: Path
    files_by_name: dict[str, list[Path]] = field(default_factory=dict)
    text_cache: dict[Path, str] = field(default_factory=dict)
    max_cache_bytes: int | None = None
    cached_bytes: int = 0


_ACTIVE_CONTEXT: ContextVar[ScanContext | None] = ContextVar(
    "repository_scan_context", default=None
)


@contextmanager
def active_scan_context(context: ScanContext) -> Iterator[ScanContext]:
    """Expose a context to readers that cannot receive it as an argument."""
    token = _ACTIVE_CONTEXT.set(context)
    try:
        yield context
    finally:
        _ACTIVE_CONTEXT.reset(token)


def get_active_context() -> ScanContext | None:
    return _ACTIVE_CONTEXT.get()


def _load_full_text(path: Path, context: ScanContext | None) -> str:
    if context is not None and path in context.text_cache:
        return context.text_cache[path]
    text = path.read_text(encoding="utf-8", errors="replace")
    if context is not None and (
        context.max_cache_bytes is None
        or context.cached_bytes + len(text) <= context.max_cache_bytes
    ):
        context.text_cache[path] = text
        context.cached_bytes += len(text)
    return text


def read_text_cached(
    path: Path, limit: int = 200_000, context: ScanContext | None = None
) -> str:
    """Return up to limit characters of path, reading the file once per context."""
    try:
        return _load_full_text(path, context or get_active_context())[:limit]
    except (OSError, UnicodeError):
        return ""


def read_json_cached(path: Path, context: ScanContext | None = None) -> dict[str, Any]:
    try:
        return json.loads(_load_full_text(path, context or get_active_context()))
    except (OSError, ValueError):
        return {}


def _read_text(
    path: Path, limit: int = 200_000, context: ScanContext | None = None
) -> str:
    return read_text_cached(path, limit, context)


def _read_json(path: Path, context: ScanContext | None = None) -> dict[str, Any]:
    return read_json_cached(path, context)
