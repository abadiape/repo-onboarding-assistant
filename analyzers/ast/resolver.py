"""Resolve observed imports against the repository's symbol inventory."""
from __future__ import annotations

from collections import defaultdict
import logging
from pathlib import Path

from analyzers.ast.parser import Import, ParseResult
from analyzers.ast.python import module_name
from analyzers.ast.registry import DEFAULT_REGISTRY, ParserRegistry
from models.models import RepositoryFile
from models.symbols import CallEdge, Relationship, Symbol

logger = logging.getLogger(__name__)


def collect_symbols(
    root: Path, files: list[RepositoryFile], registry: ParserRegistry = DEFAULT_REGISTRY,
    framework_resolution: dict[str, object] | None = None,
    framework_dependencies: set[str] | None = None,
    call_edges: list[CallEdge] | None = None,
) -> tuple[list[Symbol], list[Relationship]]:
    symbols: list[Symbol] = []
    relationships: list[Relationship] = []
    imports: list[Import] = []
    parsed: list[tuple[str, ParseResult]] = []
    for file in sorted(files, key=lambda item: item.path):
        parser = registry.for_path(file.path)
        if parser is None or file.kind != "source":
            continue
        result = parser.parse(root, file.path)
        symbols.extend(result.symbols)
        relationships.extend(result.relationships)
        imports.extend(result.imports)
        if result.syntax_tree is not None:
            parsed.append((file.path, result))

    typescript_classes: dict[str, list[Symbol]] = defaultdict(list)
    for symbol in symbols:
        if symbol.language == "TypeScript" and symbol.kind == "class":
            typescript_classes[symbol.qualified_name.rsplit(".", 1)[-1]].append(symbol)
    for relationship in relationships:
        if (
            relationship.framework_metadata.get("framework") != "nestjs"
            or relationship.relationship_type not in {"DECLARES_CONTROLLER", "DECLARES_PROVIDER"}
            or not relationship.target_id.startswith("unresolved:typescript:")
        ):
            continue
        member_name = relationship.target_id.removeprefix("unresolved:typescript:")
        matches = typescript_classes.get(member_name, [])
        if len(matches) == 1:
            relationship.target_id = matches[0].id
            relationship.framework_metadata["resolution_status"] = "resolved"

    modules = [symbol for symbol in symbols if symbol.language == "Python" and symbol.kind == "module"]
    packages: dict[str, Symbol] = {}
    for module in modules:
        parent = Path(module.path).parent
        if Path(module.path).name == "__init__.py" and parent != Path("."):
            package = Symbol(
                id=f"python:package:{parent.as_posix()}",
                qualified_name=module.qualified_name, kind="package", language="Python",
                path=module.path, start_line=module.start_line, end_line=module.end_line,
                parent_symbol_id=None, visibility="private" if parent.name.startswith("_") else "public",
                evidence=module.evidence[:],
            )
            packages[parent.as_posix()] = package
    for package in packages.values():
        parent_path = Path(package.path).parent.parent.as_posix()
        parent = packages.get(parent_path)
        if parent:
            package.parent_symbol_id = parent.id
            relationships.append(Relationship(parent.id, package.id, "CONTAINS", 1.0, True, package.evidence[:]))
    for module in modules:
        package = packages.get(Path(module.path).parent.as_posix())
        if package:
            module.parent_symbol_id = package.id
            relationships.append(Relationship(package.id, module.id, "CONTAINS", 1.0, True, module.evidence[:]))
    symbols.extend(packages.values())

    by_id = {symbol.id: symbol for symbol in symbols}
    by_name: dict[str, list[Symbol]] = defaultdict(list)
    by_suffix: dict[str, list[Symbol]] = defaultdict(list)
    for symbol in symbols:
        parent = by_id.get(symbol.parent_symbol_id or "")
        if symbol.language == "Python" and (
            symbol.kind == "module" or (parent is not None and parent.kind == "module")
        ):
            by_name[symbol.qualified_name].append(symbol)
            parts = symbol.qualified_name.split(".")
            for index in range(1, len(parts)):
                by_suffix[".".join(parts[index:])].append(symbol)

    def find(name: str, *, relative: bool, module_only: bool) -> Symbol | None:
        def eligible(candidates: list[Symbol]) -> list[Symbol]:
            return [symbol for symbol in candidates if not module_only or symbol.kind == "module"]

        candidates = eligible(by_name.get(name, []))
        if not candidates and not relative:
            candidates = eligible(by_suffix.get(name, []))
        return candidates[0] if len(candidates) == 1 else None

    resolved_imports: list[tuple[Import, Relationship]] = []
    for item in imports:
        source = by_id[item.source_id]
        if source.language != "Python":
            logger.warning("Import resolution is not supported for %s", source.language)
            continue
        base = item.module
        valid_relative = True
        if item.level:
            current = module_name(source.path).split(".")
            if Path(source.path).name != "__init__.py":
                current.pop()
            if item.level > len(current):
                valid_relative = False
            else:
                current = current[:len(current) - item.level + 1]
                base = ".".join([*current, *([item.module] if item.module else [])])
        target_name = ".".join(part for part in (base, item.name if item.name != "*" else None) if part)
        target = None
        if valid_relative:
            if item.name not in (None, "*"):
                if item.level and item.name == item.module.rsplit(".", 1)[-1]:
                    target = find(base, relative=True, module_only=True)
                if target is None:
                    target = find(target_name, relative=bool(item.level), module_only=False)
                    if target is None:
                        target = find(base, relative=bool(item.level), module_only=True)
            elif target_name:
                target = find(target_name, relative=bool(item.level), module_only=True)
        unresolved = "." * item.level + ".".join(
            part for part in (item.module, item.name) if part
        )
        relationship = Relationship(
            source_id=item.source_id,
            target_id=target.id if target else f"unresolved:python:{unresolved}",
            relationship_type="IMPORTS", confidence=0.9 if target else 1.0,
            direct_observation=True, evidence=[item.evidence],
        )
        relationships.append(relationship)
        resolved_imports.append((item, relationship))
    from analyzers.ast.relationship_resolver import resolve_relationships

    relationships.extend(resolve_relationships(
        symbols, parsed, resolved_imports, framework_resolution, framework_dependencies, call_edges,
    ))
    if framework_resolution is not None:
        frameworks = framework_resolution.setdefault("frameworks", {})
        detected = set(framework_resolution.get("detected_frameworks", []))
        dependencies = framework_dependencies or set()
        dependency_frameworks = set()
        if "express" in dependencies:
            dependency_frameworks.add("express")
        if "nestjs" in dependencies or any(
            dependency.startswith("@nestjs/") for dependency in dependencies
        ):
            dependency_frameworks.add("nestjs")
        if isinstance(frameworks, dict):
            for framework in dependency_frameworks:
                frameworks.setdefault(framework, {
                    "detected": True,
                    "detection_signals": ["dependencies"],
                    "relationship_count": 0,
                    "unresolved_count": 0,
                    "ambiguous_count": 0,
                    "partial_count": 0,
                    "diagnostic_warnings": [],
                    "relationship_types": [],
                    "resolver_ids": [],
                })
        detected.update(dependency_frameworks)

        typescript_relationships = [
            item for item in relationships
            if item.framework_metadata.get("resolver_id") in {
                "typescript-express-static-v1", "typescript-nestjs-decorator-v1",
            }
        ]
        if typescript_relationships:
            if isinstance(frameworks, dict):
                by_framework: dict[str, list[Relationship]] = defaultdict(list)
                for item in typescript_relationships:
                    by_framework[str(item.framework_metadata["framework"])].append(item)
                for framework, items in by_framework.items():
                    previous = frameworks.get(framework, {})
                    summary = dict(previous) if isinstance(previous, dict) else {}
                    detection_signals = set(summary.get("detection_signals", []))
                    detection_signals.update(
                        f"{item.evidence[0].path}:{item.evidence[0].line}"
                        for item in items if item.evidence
                    )
                    summary.update({
                        "detected": True,
                        "detection_signals": sorted(detection_signals),
                        "relationship_count": len(items),
                        "unresolved_count": sum(
                            item.target_id.startswith("unresolved:")
                            or item.framework_metadata.get("resolution_status") == "unresolved"
                            for item in items
                        ),
                        "ambiguous_count": 0,
                        "partial_count": sum(
                            item.framework_metadata.get("resolution_status") == "partial"
                            for item in items
                        ),
                        "diagnostic_warnings": [],
                        "relationship_types": sorted({item.relationship_type for item in items}),
                        "resolver_ids": sorted({
                            str(item.framework_metadata["resolver_id"]) for item in items
                        }),
                    })
                    frameworks[framework] = summary
            detected.update(
                str(item.framework_metadata["framework"]) for item in typescript_relationships
            )
        framework_resolution["detected_frameworks"] = sorted(detected)
    return symbols, relationships
