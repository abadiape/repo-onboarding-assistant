"""Scan io."""
from __future__ import annotations

from analyzers.constants import READ_TEXT_LIMIT

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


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
    logger.debug("Cache miss, reading %s", path)
    text = path.read_text(encoding="utf-8", errors="replace")
    if context is not None:
        if (
            context.max_cache_bytes is None
            or context.cached_bytes + len(text) <= context.max_cache_bytes
        ):
            context.text_cache[path] = text
            context.cached_bytes += len(text)
        else:
            logger.debug("Cache budget exhausted, not caching %s", path)
    return text


def read_text_cached(
    path: Path, limit: int = READ_TEXT_LIMIT, context: ScanContext | None = None
) -> str:
    """Return up to limit characters of path, reading the file once per context."""
    try:
        return _load_full_text(path, context or get_active_context())[:limit]
    except (OSError, UnicodeError) as exc:
        logger.debug("Unreadable file %s: %s", path, exc)
        return ""


def read_json_cached(path: Path, context: ScanContext | None = None) -> dict[str, Any]:
    try:
        return json.loads(_load_full_text(path, context or get_active_context()))
    except (OSError, ValueError) as exc:
        logger.debug("Unreadable or invalid JSON %s: %s", path, exc)
        return {}


def _read_text(
    path: Path, limit: int = READ_TEXT_LIMIT, context: ScanContext | None = None
) -> str:
    return read_text_cached(path, limit, context)


def _read_json(path: Path, context: ScanContext | None = None) -> dict[str, Any]:
    return read_json_cached(path, context)
