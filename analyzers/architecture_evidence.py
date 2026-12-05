"""Architecture evidence."""
from __future__ import annotations

import re
from pathlib import Path

from analyzers.constants import (
    CONFIG_FILES,
    EVIDENCE_FILE_BYTES,
    EVIDENCE_MAX_FILES,
    EVIDENCE_TOTAL_CHARS,
    IGNORED_AREAS,
    SOURCE_SCAN_FILE_BYTES,
    SOURCE_SCAN_MAX_CANDIDATES,
    SOURCE_SCAN_TOTAL_BYTES,
    TOP_K_MEDIUM,
    TOP_K_WIDE,
)
from analyzers.safe_io import safe_join, safe_read_bytes
from models.models import RepositoryModel

DOC_EXTENSIONS = {".md", ".rst", ".txt"}


class EvidenceStore:
    """Cache architecture evidence under one byte budget for a scan."""

    def __init__(
        self, root: Path, max_total_bytes: int = SOURCE_SCAN_TOTAL_BYTES
    ) -> None:
        self.root = root
        self.max_total_bytes = max_total_bytes
        self.bytes_read = 0
        self._contents: dict[str, bytes] = {}

    @property
    def remaining_bytes(self) -> int:
        return max(0, self.max_total_bytes - self.bytes_read)

    def contains(self, relative_path: str) -> bool:
        return relative_path in self._contents

    def read(self, relative_path: str, limit: int) -> bytes | None:
        if limit < 0:
            return None
        if relative_path in self._contents:
            return self._contents[relative_path][:limit]
        read_limit = min(limit, self.remaining_bytes)
        if read_limit <= 0:
            return None
        path = safe_join(self.root, relative_path)
        if path is None:
            return None
        content = safe_read_bytes(path, read_limit)
        if content is None:
            return None
        self._contents[relative_path] = content
        self.bytes_read += len(content)
        return content


_CONFIG_EXTENSIONS = {
    ".conf", ".ini", ".json", ".properties", ".toml", ".xml", ".yaml", ".yml",
}


IGNORED_CONTEXT_AREAS = {
    "test", "tests", "example", "examples", "build", "dist", "vendor",
    "node_modules", "outputs", "templates",
}


IMPORT_PATTERNS = (
    (re.compile(r"^\s*from\s+([.\w/]+)\s+import\b"), "imports"),
    (re.compile(r"^\s*import\s+([.\w/]+)(?:\s+as\b|$)"), "imports"),
    (re.compile(r"\bexport\b[^\n;]*?\bfrom\s*[\"']([^\"']+)[\"']"), "re-exports"),
    (re.compile(r"\bimport\b[^\n;]*?\bfrom\s*[\"']([^\"']+)[\"']"), "imports"),
    (re.compile(r"\b(?:import|require|include)\s*(?:\(\s*)?[\"']([^\"']+)[\"']"), "imports"),
    (re.compile(r"^\s*(?:using|use)\s+([\w\\.*]+)\s*;?"), "imports"),
)


def normalized_parts(path: str) -> list[str]:
    return [part.lower().replace("-", "_") for part in path.replace("\\", "/").split("/") if part]


def is_config_file(path: Path, kind: str) -> bool:
    return (
        kind == "manifest"
        or path.name.lower() in CONFIG_FILES
        or (kind == "file" and path.suffix.lower() in _CONFIG_EXTENSIONS)
    )


def source_code_lines(content: str) -> list[tuple[int, str]]:
    code_lines = []
    quote_delimiter: str | None = None
    in_block_comment = False
    for line_number, original_line in enumerate(content.splitlines(), 1):
        line = original_line
        if in_block_comment:
            if "*/" not in line:
                continue
            line = line.split("*/", 1)[1]
            in_block_comment = False
        if quote_delimiter:
            if quote_delimiter not in line:
                continue
            line = line.split(quote_delimiter, 1)[1]
            quote_delimiter = None
        if "/*" in line:
            before, after = line.split("/*", 1)
            if "*/" in after:
                line = before + after.split("*/", 1)[1]
            else:
                line = before
                in_block_comment = True
        if line.lstrip().startswith(("#", "//", "*")):
            continue
        for delimiter in ('"""', "'''"):
            if delimiter in line:
                before, after = line.split(delimiter, 1)
                if delimiter in after:
                    line = before + after.split(delimiter, 1)[1]
                else:
                    line = before
                    quote_delimiter = delimiter
        line = re.split(r"\s+(?:#|//)", line, maxsplit=1)[0].strip()
        if line:
            code_lines.append((line_number, line))
    return code_lines


def read_model_sources(
    model: RepositoryModel, *, evidence_store: EvidenceStore | None = None
) -> str:
    if not model.root_path:
        return ""
    root = Path(model.root_path).resolve()
    store = evidence_store or EvidenceStore(root)
    selected: list[str] = []
    for file in model.files:
        relative_path = Path(file.path)
        name = relative_path.name.lower()
        parts = normalized_parts(file.path)
        if set(parts) & IGNORED_CONTEXT_AREAS:
            continue
        is_document = relative_path.suffix.lower() in DOC_EXTENSIONS and (
            name.startswith("readme") or "architecture" in name or "design" in name or "docs" in parts
        )
        if (
            (is_document or is_config_file(relative_path, file.kind) or file.kind in {"ci", "docker"})
            and not relative_path.is_absolute()
            and ".." not in relative_path.parts
        ):
            selected.append(relative_path.as_posix())
    texts: list[str] = []
    for relative in sorted(set(selected))[:EVIDENCE_MAX_FILES]:
        content = store.read(relative, EVIDENCE_FILE_BYTES)
        if content is None:
            continue
        texts.append(content.decode("utf-8", errors="replace"))
        if sum(map(len, texts)) >= EVIDENCE_TOTAL_CHARS:
            break
    return "\n".join(texts)[:EVIDENCE_TOTAL_CHARS]


def read_relationship_sources(
    model: RepositoryModel, *, evidence_store: EvidenceStore | None = None
) -> dict[str, str]:
    if not model.root_path:
        return {}
    root = Path(model.root_path).resolve()
    store = evidence_store or EvidenceStore(root)
    selected: list[str] = []
    for file in model.files:
        relative_path = Path(file.path)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            continue
        parts = normalized_parts(file.path)
        if set(parts) & IGNORED_CONTEXT_AREAS:
            continue
        if file.kind == "source" and not set(parts) & IGNORED_AREAS:
            selected.append(relative_path.as_posix())
            continue
        name = relative_path.name.lower()
        is_document = relative_path.suffix.lower() in DOC_EXTENSIONS and (
            name.startswith("readme") or "architecture" in name or "design" in name or "docs" in parts
        )
        if is_document or is_config_file(relative_path, file.kind) or file.kind in {"ci", "docker"}:
            selected.append(relative_path.as_posix())

    selected_paths = set(selected)
    kinds = {file.path: file.kind for file in model.files}
    priority = sorted(
        (path for path in selected_paths if
         (Path(path).name.lower().startswith("readme") and len(Path(path).parts) == 1)
         or path in model.entry_points
         or (len(Path(path).parts) == 1 and is_config_file(Path(path), kinds[path]))),
        key=lambda path: (len(Path(path).parts), path),
    )
    public = sorted(
        (path for path in selected_paths - set(priority)
         if Path(path).name.lower() in {"__init__.py", "index.ts", "index.js", "lib.rs"}),
        key=lambda path: (len(Path(path).parts), path),
    )
    documentation = sorted(
        path for path in selected_paths - set(priority)
        if Path(path).suffix.lower() in DOC_EXTENSIONS
    )
    priority = list(dict.fromkeys([*priority, *public[:TOP_K_WIDE], *documentation[:TOP_K_MEDIUM]]))
    remaining_paths = set(selected) - set(priority)
    groups: dict[str, list[str]] = {}
    for path in sorted(remaining_paths):
        groups.setdefault(str(Path(path).parent), []).append(path)
    ordered = priority[:]
    while groups:
        for directory in sorted(groups):
            ordered.append(groups[directory].pop(0))
            if not groups[directory]:
                del groups[directory]

    contents: dict[str, str] = {}
    candidates = ordered[:SOURCE_SCAN_MAX_CANDIDATES]
    for index, relative in enumerate(candidates):
        cached = store.contains(relative)
        if not cached and store.remaining_bytes <= 0:
            break
        remaining_bytes = store.remaining_bytes
        read_limit = SOURCE_SCAN_FILE_BYTES if cached else min(
            SOURCE_SCAN_FILE_BYTES,
            remaining_bytes,
            max(1024, remaining_bytes // (len(candidates) - index)),
        )
        data = store.read(relative, read_limit)
        if data is None:
            continue
        contents[relative] = data.decode("utf-8", errors="replace")
    return contents


def public_imports(path: str, content: str) -> list[tuple[int, str]]:
    name = Path(path).name
    if name not in {"__init__.py", "index.js", "index.ts"}:
        return []
    imports = []
    for number, line in source_code_lines(content):
        if name != "__init__.py" and not re.search(r"\bexport\b", line):
            continue
        for pattern, _ in IMPORT_PATTERNS:
            match = pattern.search(line)
            if match:
                imports.append((number, match.group(1)))
                break
    return imports
