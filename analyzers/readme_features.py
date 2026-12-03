"""Find README feature statements and conservative source-code investigation leads."""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from analyzers.constants import READ_TEXT_LIMIT
from analyzers.repository_relevance import classify_path
from models.models import RepositoryModel
from models.symbols import Symbol

_FEATURE_HEADING = re.compile(
    r"^(?:(?:key|main|core)\s+)?(?:features|capabilities|functionality)$", re.IGNORECASE,
)
_GENERIC_WORDS = {
    "a", "an", "and", "by", "cloud", "design", "engine", "enterprise", "feature", "features",
    "for", "global", "management", "native", "of", "orchestration", "ready", "the", "with",
}
_LIMIT = 30
_READ_LIMIT = READ_TEXT_LIMIT


def _words(text: str) -> set[str]:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", text)
    words = set()
    for word in re.findall(r"[a-z0-9]+", text.casefold()):
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us")):
            word = word[:-1]
        if len(word) >= 3 and word not in _GENERIC_WORDS:
            words.add(word)
    return words


def _plain_markdown(text: str) -> str:
    text = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", text)
    return re.sub(r"\s+", " ", text.replace("`", "").replace("**", "").strip())


def _claims(text: str) -> list[tuple[str, str, int]]:
    claims: list[tuple[str, str, int]] = []
    feature_level = 0
    in_fence = False
    for line_number, line in enumerate(text.splitlines(), 1):
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        heading = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if heading:
            level = len(heading.group(1))
            if feature_level and level <= feature_level:
                feature_level = 0
            if not feature_level and _FEATURE_HEADING.fullmatch(heading.group(2).strip().rstrip(":")):
                feature_level = level
            continue
        if not feature_level:
            continue
        bullet = re.match(r"^ {0,3}[-*+]\s+(.+)$", line)
        if not bullet:
            continue
        value = bullet.group(1).strip()
        bold = re.match(r"^\*\*(.+?)\*\*\s*[:—–-]?\s*(.*)$", value)
        if bold:
            title, detail = bold.groups()
        elif len(value) <= 80:
            title, detail = value, ""
        else:
            continue
        title, detail = _plain_markdown(title), _plain_markdown(detail)
        if title:
            claims.append((title, detail, line_number))
    return claims


def _source_index(symbols: list[Symbol]) -> dict[str, list[Symbol]]:
    index: dict[str, list[Symbol]] = {}
    for symbol in symbols:
        path = PurePosixPath(symbol.path)
        if (
            symbol.kind not in {"class", "function", "method"}
            or classify_path(symbol.path)[1] != "application"
            or any(part.startswith(".") or part.casefold() in {"migrations", "fixtures"} for part in path.parts)
            or path.name.casefold().startswith("test_")
            or path.name.casefold().endswith("_test.py")
        ):
            continue
        for word in _words(symbol.qualified_name.rsplit(".", 1)[-1]):
            index.setdefault(word, []).append(symbol)
    return index


def _source_leads(title: str, index: dict[str, list[Symbol]]) -> list[dict[str, object]]:
    words = _words(title)
    if not words or any(word not in index for word in words):
        return []
    candidates = index[min(words, key=lambda word: len(index[word]))]
    matches = [
        symbol for symbol in candidates
        if words <= _words(symbol.qualified_name.rsplit(".", 1)[-1])
    ]
    matches.sort(key=lambda symbol: (
        _words(symbol.qualified_name.rsplit(".", 1)[-1]) != words,
        symbol.kind != "class",
        PurePosixPath(symbol.path).name != "models.py",
        len(PurePosixPath(symbol.path).parts),
        symbol.path.casefold(),
        symbol.start_line,
        symbol.qualified_name,
    ))
    leads: list[dict[str, object]] = []
    seen_paths: set[str] = set()
    for symbol in matches:
        if symbol.path not in seen_paths:
            leads.append({"symbol": symbol.qualified_name, "path": symbol.path, "line": symbol.start_line})
            seen_paths.add(symbol.path)
            if len(leads) == 2:
                break
    return leads


def readme_features(model: RepositoryModel) -> dict[str, object]:
    """Return bounded README statements and name-matched source leads, not verified claims."""
    if not model.root_path:
        return {"items": [], "omitted": 0}
    paths = sorted(
        item.path for item in model.files
        if len(PurePosixPath(item.path).parts) == 1
        and item.path.casefold() in {"readme.md", "readme.markdown"}
    )
    if not paths:
        return {"items": [], "omitted": 0}
    path = paths[0]
    with (Path(model.root_path) / path).open(encoding="utf-8", errors="replace") as readme:
        text = readme.read(_READ_LIMIT + 1)
    truncated = len(text) > _READ_LIMIT
    claims = _claims(text[:_READ_LIMIT])
    if not claims:
        return {"items": [], "omitted": 0}
    index = _source_index(model.symbols)
    items = [
        {"title": title, "description": detail, "path": path, "line": line, "verification": "unverified",
         "source_leads": _source_leads(title, index)}
        for title, detail, line in claims[:_LIMIT]
    ]
    return {"items": items, "omitted": max(0, len(claims) - _LIMIT), "read_truncated": truncated}
