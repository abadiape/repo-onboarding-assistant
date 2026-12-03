"""Path validation and bounded reads for repository evidence."""
from __future__ import annotations

import logging
from pathlib import Path, PureWindowsPath

logger = logging.getLogger(__name__)


def safe_join(root: Path, rel: str) -> Path | None:
    """Resolve a repository-relative path, rejecting traversal and symlinks."""
    relative = Path(rel)
    windows_relative = PureWindowsPath(rel)
    if (
        relative.is_absolute()
        or windows_relative.is_absolute()
        or windows_relative.drive
        or ".." in relative.parts
        or ".." in windows_relative.parts
    ):
        logger.debug("Rejected unsafe relative path: %r", rel)
        return None
    try:
        resolved_root = root.resolve()
        current = resolved_root
        for part in relative.parts:
            current /= part
            if current.is_symlink():
                logger.debug("Rejected symlinked path component: %s", current)
                return None
        resolved_path = (resolved_root / relative).resolve()
        if not resolved_path.is_relative_to(resolved_root):
            logger.debug("Rejected path outside %s: %s", resolved_root, resolved_path)
            return None
    except (OSError, RuntimeError, ValueError) as exc:
        logger.debug("Could not resolve %r under %s: %s", rel, root, exc)
        return None
    return resolved_path


def safe_read_bytes(path: Path, limit: int) -> bytes | None:
    """Read at most limit bytes from a regular, non-symlink file."""
    if limit < 0:
        logger.debug("Rejected negative read limit %d for %s", limit, path)
        return None
    try:
        if path.is_symlink() or not path.is_file():
            logger.debug("Skipped symlink or non-regular file: %s", path)
            return None
        with path.open("rb") as source:
            return source.read(limit)
    except (OSError, ValueError) as exc:
        logger.debug("Could not read %s: %s", path, exc)
        return None


def safe_read_text(path: Path, limit: int) -> str | None:
    """Read bounded UTF-8 text, returning None for unreadable or invalid data."""
    content = safe_read_bytes(path, limit)
    if content is None:
        return None
    try:
        return content.decode("utf-8")
    except (UnicodeError, ValueError) as exc:
        logger.debug("Could not decode %s as UTF-8: %s", path, exc)
        return None
