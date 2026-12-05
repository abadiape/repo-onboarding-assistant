"""Architecture relationships."""
from __future__ import annotations

import re
from pathlib import Path

from analyzers.architecture_components import (
    CLASS_DECLARATION,
    alias_pattern,
    component_aliases,
    component_owner,
    source_owner,
    target_component,
)
from analyzers.architecture_concepts import concept_for_class
from analyzers.constants import IGNORED_AREAS
from analyzers.architecture_evidence import (
    DOC_EXTENSIONS,
    IGNORED_CONTEXT_AREAS,
    IMPORT_PATTERNS,
    normalized_parts,
    source_code_lines,
)
from models.architecture_model import ArchitectureComponent, ArchitectureRelationship
from models.models import RepositoryModel
from models.symbols import Relationship, Symbol

_RELATION_RULES = {
    "react": [
        ("Pages", "Components", "renders"),
        ("Pages", "Hooks", "uses"),
        ("Hooks", "State Management", "reads and updates"),
        ("Pages", "API Client Layer", "requests data through"),
    ],
    "laravel": [
        ("Routes", "Middleware", "passes through"),
        ("Middleware", "Controllers", "dispatches to"),
        ("Routes", "Controllers", "dispatches to"),
        ("Controllers", "Services", "delegates to"),
        ("Services", "Models", "uses"),
    ],
    "nestjs": [
        ("Modules", "Controllers", "registers"),
        ("Modules", "Providers", "registers"),
        ("Controllers", "Providers", "delegates to"),
        ("Guards", "Controllers", "authorizes"),
        ("Interceptors", "Controllers", "wraps"),
    ],
    "backend": [
        ("API Layer", "Controllers", "dispatches to"),
        ("Controllers", "Services", "delegates to"),
        ("Services", "Domain Layer", "applies"),
        ("Domain Layer", "Persistence Layer", "reads and writes through"),
        ("Persistence Layer", "Infrastructure Layer", "uses"),
    ],
    "runtime": [
        ("Runtime", "Registries", "discovers through"),
        ("Runtime", "Providers", "uses"),
        ("Runtime", "Skills", "executes"),
        ("Registries", "Skills", "makes available"),
        ("Registries", "Plugins", "makes available"),
        ("Skills", "Providers", "invokes"),
        ("Skills", "Artifacts", "produces"),
        ("Registries", "Artifacts", "tracks"),
        ("Artifacts", "Registries", "registers with"),
        ("Skills", "Skill Result", "returns"),
        ("Skill Result", "Artifacts", "contains"),
        ("Providers", "Model Requests", "handles"),
        ("Providers", "Model Responses", "returns"),
        ("Model Responses", "Skill Result", "populates"),
    ],
}


_RELATION_WORDS = {
    "produces": "produces",
    "produce": "produces",
    "contains": "contains",
    "executes": "executes",
    "handles": "handles",
    "tracks": "tracks",
    "track": "tracks",
    "registers": "registers",
    "uses": "uses",
    "creates": "creates",
    "provides": "provides",
    "returns": "returns",
    "populates": "populates",
    "invokes": "invokes",
    "delegates": "delegates to",
    "routes": "routes to",
    "dispatches": "dispatches to",
}


def _add_relationship(
    found: dict[tuple[str, str, str], ArchitectureRelationship],
    source: ArchitectureComponent,
    target: ArchitectureComponent,
    relation_type: str,
    confidence: float,
    evidence: str,
    description: str,
) -> None:
    if source.id == target.id:
        return
    key = (source.id, target.id, relation_type)
    relationship = found.get(key)
    if relationship is None:
        found[key] = ArchitectureRelationship(
            source=source.id,
            target=target.id,
            type=relation_type,
            description=description,
            confidence=confidence,
            evidence=[evidence],
        )
        return
    if confidence > relationship.confidence:
        relationship.confidence = confidence
        relationship.description = description
    if evidence not in relationship.evidence:
        relationship.evidence.append(evidence)


_AST_RELATION_TYPES = {
    "IMPORTS": "imports", "INHERITS": "AST inherits",
    "IMPLEMENTS": "AST implements", "DECORATES": "AST decorates",
    "REGISTERS": "AST registers", "EXPORTS": "AST exports",
    "REGISTERS_COMPONENT": "framework registers",
    "BINDS_IMPLEMENTATION": "framework binds",
    "INCLUDES_ROUTER": "framework includes",
    "DEPENDS_ON_PROVIDER": "framework depends",
    "CONFIGURES_URLCONF": "framework configures",
}


def _add_layout_relationships(
    components: list[ArchitectureComponent], framework: str | None,
    found: dict[tuple[str, str, str], ArchitectureRelationship],
) -> dict[str, ArchitectureComponent]:
    names = {component.name: component for component in components}
    runtime_names = {
        "Registries", "Plugins", "Skills", "Artifacts", "Providers",
        "Skill Result", "Model Requests", "Model Responses",
    }
    rule_set = framework or ("runtime" if runtime_names & names.keys() else "backend")
    for source_name, target_name, relation_type in _RELATION_RULES.get(rule_set, []):
        source, target = names.get(source_name), names.get(target_name)
        if source and target:
            _add_relationship(
                found, source, target, relation_type, 0.55,
                f"layout convention: {source.name} -> {target.name}",
                f"Inferred from {rule_set} framework/layout conventions.",
            )
    return names


def _valid_ast_symbols(
    relationship: Relationship, symbols: dict[str, Symbol], source_paths: set[str]
) -> tuple[Symbol, Symbol] | None:
    source, target = symbols.get(relationship.source_id), symbols.get(relationship.target_id)
    if not source or not target or source.path not in source_paths or target.path not in source_paths:
        return None
    ignored = IGNORED_AREAS | IGNORED_CONTEXT_AREAS
    if set(normalized_parts(source.path)) & ignored or set(normalized_parts(target.path)) & ignored:
        return None
    return source, target


def _add_ast_relationship(
    relationship: Relationship, symbols: dict[str, Symbol], source_paths: set[str],
    components: list[ArchitectureComponent],
    found: dict[tuple[str, str, str], ArchitectureRelationship],
) -> None:
    relation_type = _AST_RELATION_TYPES.get(relationship.relationship_type)
    if not relation_type:
        return
    if (
        relationship.relationship_type == "DEPENDS_ON_PROVIDER"
        and relationship.framework_metadata.get("framework") != "fastapi"
    ):
        return
    pair = _valid_ast_symbols(relationship, symbols, source_paths)
    if not pair:
        return
    source_symbol, target_symbol = pair
    owner = source_owner(source_symbol.path, components)
    target_owner = source_owner(target_symbol.path, components)
    if not owner or not target_owner:
        return
    for evidence in relationship.evidence:
        _add_relationship(
            found, owner, target_owner, relation_type, relationship.confidence,
            f"{evidence.path}:{evidence.line} (AST "
            f"{relationship.relationship_type.lower().removesuffix('s')} "
            f"{target_symbol.qualified_name})",
            "Static AST relationship between local component symbols; not runtime execution.",
        )


def _add_ast_relationships(
    model: RepositoryModel, components: list[ArchitectureComponent], source_paths: set[str],
    found: dict[tuple[str, str, str], ArchitectureRelationship],
) -> None:
    symbols = {symbol.id: symbol for symbol in model.symbols}
    for relationship in model.relationships:
        _add_ast_relationship(relationship, symbols, source_paths, components, found)


def _collect_class_owners(
    files: dict[str, str], source_paths: set[str],
    components: list[ArchitectureComponent], framework: str | None,
) -> dict[str, dict[str, ArchitectureComponent]]:
    owners: dict[str, dict[str, ArchitectureComponent]] = {}
    by_name = {component.name: component for component in components}
    for path, content in files.items():
        if path not in source_paths or (owner := source_owner(path, components)) is None:
            continue
        code = "\n".join(line for _, line in source_code_lines(content))
        for class_name in CLASS_DECLARATION.findall(code):
            concept = concept_for_class(class_name, framework)
            component = by_name.get(concept[0]) if concept else None
            component = component or owner
            owners.setdefault(class_name, {})[component.id] = component
    return owners


def _add_import_relationships(
    files: dict[str, str], source_paths: set[str], components: list[ArchitectureComponent],
    found: dict[tuple[str, str, str], ArchitectureRelationship],
) -> None:
    for path, content in files.items():
        if path not in source_paths or (owner := source_owner(path, components)) is None:
            continue
        for line_number, line in source_code_lines(content):
            for pattern, relation_type in IMPORT_PATTERNS:
                match = pattern.search(line)
                if match:
                    imported_path = match.group(1)
                    target = target_component(imported_path, path, components, source_paths)
                    if target:
                        _add_relationship(
                            found, owner, target, relation_type, 0.9,
                            f"{path}:{line_number} (import {imported_path})",
                            "Lexically detected an import or re-export of a local component module.",
                        )
                    break


def _reference_relation(
    line: str, class_name: str, framework: str | None, target: ArchitectureComponent
) -> tuple[str, float]:
    if re.search(r"\b(?:register|bind|provide|providers|inject)\b", line, re.IGNORECASE):
        return "registers", 0.88
    if re.search(r"\bextends\b", line, re.IGNORECASE):
        return "extends", 0.86
    if re.search(r"\bimplements\b", line, re.IGNORECASE):
        return "implements", 0.86
    if re.search(rf"\bnew\s+{re.escape(class_name)}\b|\b{re.escape(class_name)}\s*\(", line):
        return "constructs", 0.84
    concept = concept_for_class(class_name, framework)
    if re.search(rf"->\s*{re.escape(class_name)}\b", line) and concept and concept[0] == target.name:
        return "returns", 0.82
    if re.search(rf"[:<]\s*{re.escape(class_name)}\b", line):
        return "depends on", 0.78
    return "references", 0.65


def _add_source_references(
    files: dict[str, str], source_paths: set[str], class_owners: dict[str, dict[str, ArchitectureComponent]],
    components: list[ArchitectureComponent], framework: str | None,
    found: dict[tuple[str, str, str], ArchitectureRelationship],
) -> None:
    for path, content in files.items():
        if path not in source_paths or (owner := source_owner(path, components)) is None:
            continue
        for line_number, line in source_code_lines(content):
            if re.match(r"\s*(?:from\s+\S+\s+import|import\s+)", line):
                continue
            for class_name, targets in class_owners.items():
                if len(targets) != 1 or not re.search(rf"\b{re.escape(class_name)}\b", line):
                    continue
                for target in targets.values():
                    if target.id == owner.id:
                        continue
                    relation, confidence = _reference_relation(line, class_name, framework, target)
                    _add_relationship(
                        found, owner, target, relation, confidence,
                        f"{path}:{line_number} (reference to {class_name})",
                        "Lexically detected a cross-component type or class reference.",
                    )


def _add_yaml_registrations(
    files: dict[str, str], source_paths: set[str],
    class_owners: dict[str, dict[str, ArchitectureComponent]],
    components: list[ArchitectureComponent],
    found: dict[tuple[str, str, str], ArchitectureRelationship],
) -> None:
    for path, content in files.items():
        if path in source_paths or Path(path).suffix.lower() not in {".yaml", ".yml"}:
            continue
        owner = component_owner(path, components)
        if not owner:
            continue
        indent_scope: int | None = None
        for line_number, line in enumerate(content.splitlines(), 1):
            stripped, indent = line.strip(), len(line) - len(line.lstrip())
            if not stripped or stripped.startswith("#"):
                continue
            if indent_scope is not None and indent <= indent_scope:
                indent_scope = None
            if re.match(r"^(?:providers|bindings|registrations)\s*:", stripped, re.IGNORECASE):
                indent_scope = indent
            elif indent_scope is not None:
                _match_yaml_registration(
                    path, line_number, stripped, owner, class_owners, found
                )


def _match_yaml_registration(
    path: str, line_number: int, stripped: str, owner: ArchitectureComponent,
    class_owners: dict[str, dict[str, ArchitectureComponent]],
    found: dict[tuple[str, str, str], ArchitectureRelationship],
) -> None:
    for class_name, targets in class_owners.items():
        if len(targets) != 1 or not re.search(rf"\b{re.escape(class_name)}\b", stripped):
            continue
        target = next(iter(targets.values()))
        _add_relationship(
            found, owner, target, "registers", 0.75,
            f"{path}:{line_number} (registration of {class_name})",
            "A configuration registration names a component class.",
        )


def _documented_relationship_type(sentence: str, source_end: int, target_start: int) -> str | None:
    relation_text = sentence[source_end:target_start].lower()
    return next(
        (relation for verb, relation in _RELATION_WORDS.items()
         if re.search(rf"\b{verb}\b", relation_text)),
        None,
    )


def _add_document_sentence(
    path: str, line_number: int, sentence: str,
    components: list[ArchitectureComponent],
    alias_patterns: dict[str, list[re.Pattern[str]]],
    found: dict[tuple[str, str, str], ArchitectureRelationship],
) -> None:
    if not any(re.search(rf"\b{verb}\b", sentence, re.IGNORECASE) for verb in _RELATION_WORDS):
        return
    mentions = []
    for component in components:
        match = next(
            (pattern.search(sentence) for pattern in alias_patterns[component.id]
             if pattern.search(sentence)),
            None,
        )
        if match:
            mentions.append((component, match))
    for source, source_match in mentions:
        for target, target_match in mentions:
            if source.id == target.id or target_match.start() <= source_match.end():
                continue
            relation = _documented_relationship_type(
                sentence, source_match.end(), target_match.start()
            )
            if relation:
                _add_relationship(
                    found, source, target, relation, 0.82,
                    f"{path}:{line_number} (documented relationship)",
                    "Explicit relationship described in repository documentation/configuration.",
                )


def _add_documented_relationships(
    model: RepositoryModel, files: dict[str, str], components: list[ArchitectureComponent],
    names: dict[str, ArchitectureComponent],
    found: dict[tuple[str, str, str], ArchitectureRelationship],
) -> None:
    paths = {file.path: file for file in model.files}
    aliases = {
        component.id: [re.compile(alias_pattern(alias), re.IGNORECASE)
                       for alias in component_aliases(component)]
        for component in components
    }
    for path, content in files.items():
        file = paths.get(path)
        if not file or (file.kind == "source" and Path(path).suffix.lower() not in DOC_EXTENSIONS):
            continue
        for line_number, line in enumerate(content.splitlines(), 1):
            if _is_optional_retrieval_claim(path, line, names):
                _add_relationship(
                    found, names["Tools"], names["Retrieval"], "can expose as a tool", 0.82,
                    f"{path}:{line_number} (documented optional retrieval tool)",
                    "Documentation describes retrieval as a tool; its use is optional.",
                )
            for sentence in re.split(r"(?<=[.!?;])\s+", line):
                _add_document_sentence(path, line_number, sentence, components, aliases, found)


def _is_optional_retrieval_claim(
    path: str, line: str, names: dict[str, ArchitectureComponent]
) -> bool:
    return (
        Path(path).suffix.lower() in DOC_EXTENSIONS
        and "Tools" in names and "Retrieval" in names
        and bool(re.search(
            r"\b(?:rag|retrieval)(?:\s+operation)?\s+as\s+(?:an?\s+)?(?:regular\s+)?tool\b",
            line, re.IGNORECASE,
        ))
        and not bool(re.search(r"\b(?:no|not|never|without)\b", line, re.IGNORECASE))
    )


def _finalize_relationships(
    components: list[ArchitectureComponent],
    found: dict[tuple[str, str, str], ArchitectureRelationship],
) -> list[ArchitectureRelationship]:
    for component in components:
        component.relationships.clear()
    relationships = sorted(
        found.values(), key=lambda item: (-item.confidence, item.source, item.target, item.type)
    )
    for relation in relationships:
        source = next(item for item in components if item.id == relation.source)
        source.relationships.append({
            "target": relation.target, "type": relation.type,
            "confidence": relation.confidence, "evidence": relation.evidence,
        })
    return relationships


def discover_relationships(
    model: RepositoryModel,
    components: list[ArchitectureComponent],
    framework: str | None,
    files: dict[str, str],
) -> list[ArchitectureRelationship]:
    found: dict[tuple[str, str, str], ArchitectureRelationship] = {}
    names = _add_layout_relationships(components, framework, found)
    source_paths = {file.path for file in model.files if file.kind == "source"}
    _add_ast_relationships(model, components, source_paths, found)
    class_owners = _collect_class_owners(files, source_paths, components, framework)
    _add_import_relationships(files, source_paths, components, found)
    _add_source_references(files, source_paths, class_owners, components, framework, found)
    _add_yaml_registrations(files, source_paths, class_owners, components, found)
    _add_documented_relationships(model, files, components, names, found)
    return _finalize_relationships(components, found)
