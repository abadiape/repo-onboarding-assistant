from __future__ import annotations

import re

from analyzers.architecture_components import alias_pattern, component_aliases
from analyzers.architecture_relationships import (
    _add_ast_relationship,
    _add_ast_relationships,
    _add_document_sentence,
    _add_documented_relationships,
    _add_import_relationships,
    _add_layout_relationships,
    _add_source_references,
    _add_yaml_registrations,
    _collect_class_owners,
    _documented_relationship_type,
    _finalize_relationships,
    _is_optional_retrieval_claim,
    _match_yaml_registration,
    _reference_relation,
    _valid_ast_symbols,
)
from models.architecture_model import ArchitectureComponent, ArchitectureRelationship
from models.models import RepositoryFile, RepositoryModel
from models.symbols import Evidence, Relationship, Symbol


def _component(component_id: str, name: str, location: str) -> ArchitectureComponent:
    return ArchitectureComponent(component_id, name, "module", "desc", locations=[location])


def _symbol(symbol_id: str, path: str) -> Symbol:
    return Symbol(symbol_id, symbol_id, "class", "Python", path, 1, 1, None, "public")


def test_add_layout_relationships_uses_runtime_layout_rules():
    components = [
        _component("runtime", "Runtime", "src/runtime"),
        _component("skills", "Skills", "src/skills"),
    ]
    found: dict[tuple[str, str, str], ArchitectureRelationship] = {}

    names = _add_layout_relationships(components, None, found)

    assert names["Skills"] is components[1]
    assert ("runtime", "skills", "executes") in found


def test_valid_ast_symbols_rejects_non_source_or_ignored_symbols():
    relationship = Relationship("source", "target", "IMPORTS", 0.9, True)
    symbols = {
        "source": _symbol("source", "src/app/source.py"),
        "target": _symbol("target", "src/app/target.py"),
    }

    assert _valid_ast_symbols(
        relationship, symbols, {"src/app/source.py", "src/app/target.py"}
    ) == (symbols["source"], symbols["target"])
    assert _valid_ast_symbols(relationship, symbols, {"src/app/source.py"}) is None


def test_add_ast_relationship_creates_component_link_with_source_evidence():
    source = _symbol("source", "src/a/source.py")
    target = _symbol("target", "src/b/target.py")
    relationship = Relationship(
        "source", "target", "IMPORTS", 0.9, True,
        [Evidence("src/a/source.py", 4, 0, "from b import target", "ast")],
    )
    found: dict[tuple[str, str, str], ArchitectureRelationship] = {}

    _add_ast_relationship(
        relationship, {"source": source, "target": target},
        {"src/a/source.py", "src/b/target.py"},
        [_component("a", "A", "src/a"), _component("b", "B", "src/b")], found,
    )

    assert ("a", "b", "imports") in found
    assert found[("a", "b", "imports")].evidence == ["src/a/source.py:4 (AST import target)"]


def test_add_ast_relationships_visits_repository_relationships():
    relationship = Relationship(
        "source", "target", "IMPORTS", 0.9, True,
        [Evidence("src/a/a.py", 1, 0, "from b import b", "ast")],
    )
    model = RepositoryModel(
        "sample",
        files=[RepositoryFile("src/a/a.py", "source"), RepositoryFile("src/b/b.py", "source")],
        symbols=[_symbol("source", "src/a/a.py"), _symbol("target", "src/b/b.py")],
        relationships=[relationship],
    )
    found: dict[tuple[str, str, str], ArchitectureRelationship] = {}

    _add_ast_relationships(
        model, [_component("a", "A", "src/a"), _component("b", "B", "src/b")],
        {"src/a/a.py", "src/b/b.py"}, found,
    )

    assert ("a", "b", "imports") in found


def test_collect_class_owners_maps_declared_class_to_source_component():
    components = [_component("service", "Services", "src/services")]

    owners = _collect_class_owners(
        {"src/services/payment.py": "class PaymentService:\n    pass\n"},
        {"src/services/payment.py"}, components, None,
    )

    assert owners["PaymentService"] == {"service": components[0]}


def test_add_import_relationships_finds_local_component_import():
    components = [
        _component("api", "API", "src/api"),
        _component("service", "Services", "src/services"),
    ]
    found: dict[tuple[str, str, str], ArchitectureRelationship] = {}

    _add_import_relationships(
        {"src/api/main.py": "from src.services.billing import invoice\n"},
        {"src/api/main.py", "src/services/billing.py"}, components, found,
    )

    assert ("api", "service", "imports") in found


def test_reference_relation_identifies_registration_and_type_relationships():
    target = _component("service", "Services", "src/services")

    assert _reference_relation("container.register(PaymentService)", "PaymentService", None, target) == (
        "registers", 0.88
    )
    assert _reference_relation("value = PaymentService()", "PaymentService", None, target) == (
        "constructs", 0.84
    )


def test_add_source_references_records_cross_component_class_use():
    source = _component("api", "API", "src/api")
    target = _component("service", "Services", "src/services")
    found: dict[tuple[str, str, str], ArchitectureRelationship] = {}

    _add_source_references(
        {"src/api/main.py": "service = PaymentService()\n"},
        {"src/api/main.py"},
        {"PaymentService": {"service": target}},
        [source, target], None, found,
    )

    assert ("api", "service", "constructs") in found


def test_match_yaml_registration_adds_configuration_relationship():
    owner = _component("config", "Config", "config")
    target = _component("service", "Services", "src/services")
    found: dict[tuple[str, str, str], ArchitectureRelationship] = {}

    _match_yaml_registration(
        "config/services.yaml", 3, "PaymentService", owner,
        {"PaymentService": {"service": target}}, found,
    )

    assert ("config", "service", "registers") in found


def test_add_yaml_registrations_scopes_matches_to_registration_blocks():
    owner = _component("config", "Config", "config")
    target = _component("service", "Services", "src/services")
    found: dict[tuple[str, str, str], ArchitectureRelationship] = {}

    _add_yaml_registrations(
        {"config/services.yaml": "providers:\n  PaymentService: {}\n"},
        {"src/services/payment.py"}, {"PaymentService": {"service": target}},
        [owner, target], found,
    )

    assert ("config", "service", "registers") in found


def test_documented_relationship_type_reads_verb_between_components():
    sentence = "The API provides the Services layer."
    assert _documented_relationship_type(sentence, 7, 25) == "provides"


def test_add_document_sentence_uses_component_aliases_and_documented_verb():
    tools = _component("tools", "Tools", "src/tools")
    retrieval = _component("retrieval", "Retrieval", "src/retrieval")
    aliases = {
        item.id: [re.compile(alias_pattern(alias), re.IGNORECASE) for alias in component_aliases(item)]
        for item in (tools, retrieval)
    }
    found: dict[tuple[str, str, str], ArchitectureRelationship] = {}

    _add_document_sentence("README.md", 2, "Tools provides Retrieval.", [tools, retrieval], aliases, found)

    assert ("tools", "retrieval", "provides") in found


def test_is_optional_retrieval_claim_requires_positive_documentation():
    names = {
        "Tools": _component("tools", "Tools", "src/tools"),
        "Retrieval": _component("retrieval", "Retrieval", "src/retrieval"),
    }

    assert _is_optional_retrieval_claim("README.md", "Retrieval as a tool", names)
    assert not _is_optional_retrieval_claim("README.md", "No retrieval as a tool", names)
    assert not _is_optional_retrieval_claim("src/app.py", "Retrieval as a tool", names)


def test_add_documented_relationships_extracts_documented_edges():
    tools = _component("tools", "Tools", "src/tools")
    retrieval = _component("retrieval", "Retrieval", "src/retrieval")
    model = RepositoryModel("sample", files=[RepositoryFile("README.md", "readme")])
    found: dict[tuple[str, str, str], ArchitectureRelationship] = {}

    _add_documented_relationships(
        model, {"README.md": "Tools provides Retrieval."}, [tools, retrieval],
        {"Tools": tools, "Retrieval": retrieval}, found,
    )

    assert ("tools", "retrieval", "provides") in found


def test_finalize_relationships_sorts_and_updates_source_components():
    source = _component("a", "A", "src/a")
    target = _component("b", "B", "src/b")
    found = {
        ("a", "b", "imports"): ArchitectureRelationship("a", "b", "imports", "", 0.9),
    }

    result = _finalize_relationships([source, target], found)

    assert result[0].source == "a"
    assert source.relationships[0]["target"] == "b"
