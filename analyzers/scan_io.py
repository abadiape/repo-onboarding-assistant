"""Scan io."""
from __future__ import annotations

from analyzers.constants import READ_TEXT_LIMIT

import json
import logging
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from analyzers.safe_io import safe_join, safe_read_bytes

logger = logging.getLogger(__name__)

DEFAULT_CACHE_MB = 50
DEFAULT_CACHE_BYTES = DEFAULT_CACHE_MB * 1024 * 1024


@dataclass(frozen=True)
class _CachedContent:
    data: bytes
    complete: bool


@dataclass
class ScanContext:
    """Per-scan state for bounded shared reads and indexed repository files."""

    root: Path
    files_by_name: dict[str, list[Path]] = field(default_factory=dict)
    text_cache: OrderedDict[Path, _CachedContent] = field(default_factory=OrderedDict)
    max_cache_bytes: int | None = DEFAULT_CACHE_BYTES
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


def _safe_scan_path(path: Path, context: ScanContext) -> Path | None:
    try:
        root = context.root.resolve()
        candidate = path if path.is_absolute() else root / path
        relative = candidate.relative_to(root)
    except ValueError:
        logger.debug("Rejected path outside scan root %s: %s", context.root, path)
        return None
    except (OSError, RuntimeError) as exc:
        logger.debug("Could not resolve path under scan root %s: %s", path, exc)
        return None
    safe_path = safe_join(root, relative.as_posix())
    if safe_path is None:
        logger.debug("Rejected unsafe path under scan root %s: %s", root, path)
    return safe_path


def _cache_content(
    context: ScanContext, path: Path, data: bytes, *, complete: bool
) -> None:
    max_cache_bytes = context.max_cache_bytes
    if max_cache_bytes is not None and len(data) > max_cache_bytes:
        return

    previous = context.text_cache.pop(path, None)
    if previous is not None:
        context.cached_bytes -= len(previous.data)
    while (
        max_cache_bytes is not None
        and context.cached_bytes + len(data) > max_cache_bytes
    ):
        evicted_path, evicted = context.text_cache.popitem(last=False)
        context.cached_bytes -= len(evicted.data)
        logger.debug(
            "Evicting cached file %s to stay within the %d-byte cache budget",
            evicted_path,
            max_cache_bytes,
        )
    context.text_cache[path] = _CachedContent(data, complete)
    context.cached_bytes += len(data)


def _load_bounded_bytes(
    path: Path, limit: int, context: ScanContext | None
) -> bytes | None:
    if limit < 0:
        return None
    cache_path = path
    if context is not None:
        safe_path = _safe_scan_path(path, context)
        if safe_path is None:
            return None
        cache_path = safe_path
        cached = context.text_cache.get(cache_path)
        if cached is not None and (cached.complete or len(cached.data) >= limit):
            context.text_cache.move_to_end(cache_path)
            return cached.data[:limit]
    logger.debug("Cache miss, reading %s", path)
    data = safe_read_bytes(cache_path, limit)
    if data is None:
        return None
    if context is not None:
        _cache_content(context, cache_path, data, complete=len(data) < limit)
    return data


def read_text_cached(
    path: Path, limit: int = READ_TEXT_LIMIT, context: ScanContext | None = None
) -> str:
    """Return text from at most limit bytes of path."""
    data = _load_bounded_bytes(path, limit, context or get_active_context())
    if data is None:
        logger.debug("Unreadable file %s", path)
        return ""
    return data.decode("utf-8", errors="replace")


def read_json_cached(path: Path, context: ScanContext | None = None) -> dict[str, Any]:
    data = _load_bounded_bytes(path, READ_TEXT_LIMIT, context or get_active_context())
    if data is None:
        logger.debug("Unreadable or invalid JSON %s", path)
        return {}
    try:
        return json.loads(data.decode("utf-8", errors="replace"))
    except ValueError as exc:
        logger.debug("Unreadable or invalid JSON %s: %s", path, exc)
        return {}
