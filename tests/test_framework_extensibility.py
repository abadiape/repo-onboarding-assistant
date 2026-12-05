import ast
import json
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyzers.architecture_analyzer import extract_architecture
from analyzers.ast import frameworks
from analyzers.ast.relationship_resolver import Context
from analyzers.repository_scan import scan_repository
from models.models import RepositoryModel
from models.symbols import Relationship
from skills.onboarding_skill import run_onboarding


FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_resolver_repo"
SOURCE = "controllers/synthetic_app.py"


class SyntheticResolver:
    framework = "synthetic-framework"
    resolver_id = "synthetic_contract"

    def __init__(self) -> None:
        self.detected = False
        self.resolved = False

    def detect(self, contexts: list[Context]) -> bool:
        self.detected = any(
            context.path == SOURCE and any(
                isinstance(node, ast.ClassDef) and node.name == "SyntheticApplication"
                for node in context.declarations
            )
            for context in contexts
        )
        return self.detected

    def detection_signals(self, contexts: list[Context]) -> list[str]:
        return [
            f"class {context.path}:{node.lineno}"
            for context in contexts if context.path == SOURCE
            for node in context.declarations
            if isinstance(node, ast.ClassDef) and node.name == "SyntheticApplication"
        ]

    def resolve(self, contexts: list[Context]) -> list[Relationship]:
        self.resolved = True
        relationships = []
        for context in contexts:
            if context.path != SOURCE:
                continue
            for node, source in context.declarations.items():
                if not isinstance(node, ast.ClassDef) or node.name != "SyntheticApplication":
                    continue
                for decorator in node.decorator_list:
                    if not (
                        isinstance(decorator, ast.Call)
                        and isinstance(decorator.func, ast.Name)
                        and decorator.func.id == "synthetic_bind"
                        and len(decorator.args) == 1
                        and isinstance(decorator.args[0], ast.Name)
                    ):
                        continue
                    target = context.resolve(decorator.args[0], context.scope[node])
                    relationships.append(Relationship(
                        source.id, target, "REGISTERS", 0.9, True,
                        [context.evidence(decorator, self.resolver_id)],
                        {
                            "framework": self.framework,
                            "resolver_id": self.resolver_id,
                            "declaration_kind": "synthetic_binding",
                            "resolution_status": "resolved",
                            "contract_tag": "synthetic-example",
                        },
                    ))
        return relationships


def _synthetic_relationships(model: RepositoryModel) -> list[Relationship]:
    return [
        item for item in model.relationships
        if item.framework_metadata.get("framework") == SyntheticResolver.framework
    ]


def test_synthetic_resolver_extends_framework_analysis_without_ast_changes(tmp_path, monkeypatch):
    baseline = scan_repository(FIXTURE)
    assert not _synthetic_relationships(baseline)
    assert not baseline.dependencies
    symbols = {symbol.qualified_name: symbol for symbol in baseline.symbols}
    source = symbols["controllers.synthetic_app.SyntheticApplication"]
    target = symbols["services.provider.Service"]
    defaults = frameworks.FRAMEWORK_RESOLVERS
    resolver = SyntheticResolver()

    with monkeypatch.context() as patch:
        patch.setattr(frameworks, "FRAMEWORK_RESOLVERS", (resolver, *reversed(defaults)))
        registry = frameworks.FrameworkResolverRegistry()
        ordering = [(item.framework, item.resolver_id) for item in registry.resolvers]
        assert ordering == sorted(ordering)
        assert registry.resolvers == frameworks.FrameworkResolverRegistry().resolvers

        model = scan_repository(FIXTURE)
        repeated = scan_repository(FIXTURE)
        assert resolver.detected and resolver.resolved
        assert [asdict(item) for item in model.symbols] == [asdict(item) for item in baseline.symbols]
        assert [
            asdict(item) for item in model.relationships
            if item.framework_metadata.get("framework") != resolver.framework
        ] == [asdict(item) for item in baseline.relationships]
        relationships = _synthetic_relationships(model)
        assert len(relationships) == 1
        relation = relationships[0]
        assert (relation.source_id, relation.target_id, relation.relationship_type) == (
            source.id, target.id, "REGISTERS",
        )
        assert relation.confidence == 0.9 and relation.direct_observation
        assert relation.framework_metadata == {
            "framework": "synthetic-framework",
            "resolver_id": "synthetic_contract",
            "declaration_kind": "synthetic_binding",
            "resolution_status": "resolved",
            "contract_tag": "synthetic-example",
        }
        assert len(relation.evidence) == 1
        evidence = relation.evidence[0]
        assert (evidence.path, evidence.line, evidence.column, evidence.detector) == (
            SOURCE, 4, 1, "synthetic_contract",
        )
        assert evidence.extract == "@synthetic_bind(Service)"

        summary = model.framework_resolution["frameworks"]["synthetic-framework"]
        assert model.framework_resolution["detected_frameworks"] == ["synthetic-framework"]
        assert summary["detection_signals"] == ["class controllers/synthetic_app.py:5"]
        assert summary["resolver_ids"] == ["synthetic_contract"]
        assert summary["relationship_count"] == 1
        assert model.framework_resolution == repeated.framework_resolution
        assert [asdict(item) for item in relationships] == [
            asdict(item) for item in _synthetic_relationships(repeated)
        ]
        assert RepositoryModel.from_dict(model.to_dict()).to_dict() == model.to_dict()

        architecture = extract_architecture(model)
        edges = [item for item in architecture.relationships if item.type == "AST registers"]
        assert len(edges) == 1
        assert any("controllers/synthetic_app.py:4" in item for item in edges[0].evidence)
        assert [
            asdict(item) for item in architecture.relationships if item.type != "AST registers"
        ] == [asdict(item) for item in extract_architecture(baseline).relationships]
        assert all(
            "AST registers" not in path["relationship_types"]
            for flow in architecture.execution_flows for path in flow["paths"]
        )

        output = tmp_path / "output"
        run_onboarding(FIXTURE, output, allow_outside=True)
        knowledge = (output / "repository_knowledge.json").read_bytes()
        payload = json.loads(knowledge)
        assert json.loads((output / "repository_symbols.json").read_text()) == {"symbols": payload["symbols"]}
        serialized = asdict(relation)
        assert serialized in payload["relationships"]
        assert serialized in payload["framework_relationships"]
        assert serialized in payload["framework_relationships_by_type"]["REGISTERS"]
        assert payload["framework_resolution"]["frameworks"]["synthetic-framework"] == summary
        hub = json.loads((output / "knowledge_hub.json").read_text(encoding="utf-8"))
        item = hub["framework_relationships"]["frameworks"]["synthetic-framework"]["items"][0]
        assert item["framework_metadata"] == serialized["framework_metadata"]
        assert item["evidence"] == serialized["evidence"]
        html = (output / "knowledge_hub.html").read_text(encoding="utf-8")
        assert "Synthetic-Framework" in html
        assert "synthetic-example" in html
        assert "controllers/synthetic_app.py:4" in html

    assert frameworks.FRAMEWORK_RESOLVERS is defaults
    assert scan_repository(FIXTURE).to_dict() == baseline.to_dict()
    assert resolver not in frameworks.FrameworkResolverRegistry().resolvers


def test_resolvers_without_optional_detection_signals_remain_supported():
    class MinimalResolver:
        framework = "minimal"
        resolver_id = "minimal"

        def detect(self, contexts: list[Context]) -> bool:
            return True

        def resolve(self, contexts: list[Context]) -> list[Relationship]:
            return []

    registry = frameworks.FrameworkResolverRegistry((MinimalResolver(),))
    summary = frameworks.summarize_framework_resolution([], [], registry)
    assert summary["detected_frameworks"] == ["minimal"]
    assert summary["frameworks"]["minimal"]["detection_signals"] == []
    assert not frameworks.FrameworkResolverRegistry(()).resolvers
