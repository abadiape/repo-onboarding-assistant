"""Resolve observed imports against the repository's symbol inventory."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
import logging
from pathlib import Path

from analyzers.ast.parser import Import, ParseResult
from analyzers.ast.python import module_name
from analyzers.ast.registry import DEFAULT_REGISTRY, ParserRegistry
from models.models import RepositoryFile
from models.symbols import CallEdge, Relationship, Symbol

logger = logging.getLogger(__name__)


def _resolve_javascript_express_relations(
    root: Path, symbols: list[Symbol], relationships: list[Relationship],
) -> None:
    resolver_id = "javascript-express-static-v1"
    symbols_by_id = {symbol.id: symbol for symbol in symbols}
    module_paths = {
        symbol.path for symbol in symbols
        if symbol.kind == "module" and symbol.language == "JavaScript"
    }
    exports: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for relation in relationships:
        if relation.framework_metadata.get("resolver_id") != resolver_id:
            continue
        if relation.relationship_type not in {"EXPORTS_ROUTER", "EXPORTS_APPLICATION"}:
            continue
        target = symbols_by_id.get(relation.target_id)
        export_name = relation.framework_metadata.get("export_name")
        if target is not None and isinstance(export_name, str):
            exports[(target.path, export_name, relation.relationship_type)].append(target.id)

    def imported_module(importer_path: str, specifier: str) -> str | None:
        if not specifier.startswith("."):
            return None
        target = Path(importer_path).parent / specifier
        candidates = [target] if target.suffix else [
            target.with_suffix(".js"), target / "index.js",
        ]
        for candidate in candidates:
            try:
                relative = (root / candidate).resolve().relative_to(root.resolve()).as_posix()
            except ValueError:
                continue
            if relative in module_paths:
                return relative
        return None

    resolved: list[Relationship] = []
    for relation in relationships:
        metadata = relation.framework_metadata
        if (
            metadata.get("resolver_id") != resolver_id
            or relation.relationship_type not in {"MOUNTS_ROUTER", "BOOTSTRAPS_APPLICATION"}
            or (
                relation.relationship_type == "BOOTSTRAPS_APPLICATION"
                and not metadata.get("cross_module")
            )
        ):
            resolved.append(relation)
            continue
        source = symbols_by_id.get(relation.source_id)
        specifier = metadata.get("module_specifier")
        import_name = metadata.get("import_name")
        if source is None or not isinstance(specifier, str) or not isinstance(import_name, str):
            continue
        target_path = imported_module(source.path, specifier)
        if target_path is None:
            continue
        export_type = (
            "EXPORTS_ROUTER"
            if relation.relationship_type == "MOUNTS_ROUTER"
            else "EXPORTS_APPLICATION"
        )
        targets = exports.get((target_path, import_name, export_type), [])
        if len(targets) != 1:
            continue
        relation.target_id = targets[0]
        metadata["resolution_status"] = "resolved"
        metadata["target_module"] = target_path
        resolved.append(relation)
    relationships[:] = resolved

    mounts_by_parent: dict[str, list[Relationship]] = defaultdict(list)
    for relation in relationships:
        if (
            relation.relationship_type == "MOUNTS_ROUTER"
            and relation.framework_metadata.get("resolver_id") == resolver_id
            and relation.framework_metadata.get("resolution_status") == "resolved"
        ):
            mounts_by_parent[relation.source_id].append(relation)

    prefixes_by_router: dict[str, set[str | None]] = defaultdict(set)

    def joined_path(prefix: str | None, path: object) -> str | None:
        if prefix is None or not isinstance(path, str):
            return None
        parts = [part.strip("/") for part in (prefix, path) if part.strip("/")]
        return "/" + "/".join(parts) if parts else "/"

    def visit_router(
        router_id: str, prefix: str | None, visiting: frozenset[str],
    ) -> None:
        if router_id in visiting:
            return
        prefixes_by_router[router_id].add(prefix)
        for relation in mounts_by_parent.get(router_id, []):
            child = symbols_by_id.get(relation.target_id)
            if child is None or child.kind != "router":
                continue
            child_prefix = relation.framework_metadata.get("route_prefix")
            if child_prefix is not None and not isinstance(child_prefix, str):
                child_prefix = None
            visit_router(
                child.id, joined_path(prefix, child_prefix), visiting | {router_id},
            )

    for relation in relationships:
        if relation.relationship_type != "MOUNTS_ROUTER":
            continue
        parent = symbols_by_id.get(relation.source_id)
        child = symbols_by_id.get(relation.target_id)
        if parent is None or parent.kind != "application" or child is None or child.kind != "router":
            continue
        prefix = relation.framework_metadata.get("route_prefix")
        if prefix is not None and not isinstance(prefix, str):
            prefix = None
        visit_router(child.id, prefix, frozenset({parent.id}))

    route_groups: dict[str, list[Relationship]] = defaultdict(list)
    for relation in relationships:
        if (
            relation.framework_metadata.get("resolver_id") == resolver_id
            and relation.relationship_type in {"HANDLES_ROUTE", "DECLARES_ROUTE"}
            and isinstance(relation.framework_metadata.get("router_owner"), str)
        ):
            route_groups[relation.target_id].append(relation)

    removed_ids: set[int] = set()
    mounted_routes: list[Relationship] = []
    for route_id, route_relations in route_groups.items():
        owner_id = str(route_relations[0].framework_metadata["router_owner"])
        prefixes = prefixes_by_router.get(owner_id, set())
        mounted_prefixes = sorted(
            (prefix for prefix in prefixes if prefix != ""),
            key=lambda prefix: (prefix is None, prefix or ""),
        )
        if not mounted_prefixes:
            continue
        if "" not in prefixes:
            removed_ids.update(id(relation) for relation in route_relations)
        for index, prefix in enumerate(mounted_prefixes):
            mounted_id = f"{route_id}:mounted:{index}"
            for relation in route_relations:
                metadata = dict(relation.framework_metadata)
                metadata["local_route"] = metadata.get("route")
                metadata["route"] = joined_path(prefix, metadata.get("route"))
                metadata["mount_prefix"] = prefix
                mounted_routes.append(replace(
                    relation, target_id=mounted_id,
                    framework_metadata=metadata, evidence=relation.evidence[:],
                ))
    if removed_ids or mounted_routes:
        relationships[:] = [
            relation for relation in relationships if id(relation) not in removed_ids
        ]
        relationships.extend(mounted_routes)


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
        parent_dir = Path(module.path).parent
        if Path(module.path).name == "__init__.py" and parent_dir != Path("."):
            package = Symbol(
                id=f"python:package:{parent_dir.as_posix()}",
                qualified_name=module.qualified_name, kind="package", language="Python",
                path=module.path, start_line=module.start_line, end_line=module.end_line,
                parent_symbol_id=None,
                visibility="private" if parent_dir.name.startswith("_") else "public",
                evidence=module.evidence[:],
            )
            packages[parent_dir.as_posix()] = package
    for package in packages.values():
        parent_path = Path(package.path).parent.parent.as_posix()
        parent_package = packages.get(parent_path)
        if parent_package:
            package.parent_symbol_id = parent_package.id
            relationships.append(Relationship(
                parent_package.id, package.id, "CONTAINS", 1.0, True, package.evidence[:]
            ))
    for module in modules:
        module_package = packages.get(Path(module.path).parent.as_posix())
        if module_package:
            module.parent_symbol_id = module_package.id
            relationships.append(Relationship(
                module_package.id, module.id, "CONTAINS", 1.0, True, module.evidence[:]
            ))
    symbols.extend(packages.values())

    by_id = {symbol.id: symbol for symbol in symbols}
    by_name: dict[str, list[Symbol]] = defaultdict(list)
    by_suffix: dict[str, list[Symbol]] = defaultdict(list)
    for symbol in symbols:
        parent_symbol = by_id.get(symbol.parent_symbol_id or "")
        if symbol.language == "Python" and (
            symbol.kind == "module"
            or (parent_symbol is not None and parent_symbol.kind == "module")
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
    _resolve_javascript_express_relations(root, symbols, relationships)
    if framework_resolution is not None:
        frameworks = framework_resolution.setdefault("frameworks", {})
        detected_frameworks = framework_resolution.get("detected_frameworks", [])
        assert isinstance(detected_frameworks, list)
        detected = set(detected_frameworks)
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
                "javascript-express-static-v1",
            }
        ]
        if typescript_relationships:
            if isinstance(frameworks, dict):
                by_framework: dict[str, list[Relationship]] = defaultdict(list)
                for relationship in typescript_relationships:
                    by_framework[str(relationship.framework_metadata["framework"])].append(relationship)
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
