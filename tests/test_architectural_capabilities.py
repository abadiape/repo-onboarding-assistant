import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyzers.architectural_capabilities import (
    _score,
    capabilities_to_dict,
    collect_capability_evidence,
    discover_architectural_capabilities,
    extract_architectural_capabilities,
)
from analyzers.capability_catalog import CapabilityDefinition, normalize_capability_name
from models.architecture_model import ArchitectureModel
from models.models import RepositoryFile, RepositoryModel
from models.repository_archetype import ArchetypeResult, RepositoryArchetype
from models.symbols import Symbol
from skills.onboarding_skill import run_onboarding


def _repository():
    return RepositoryModel(
        repository_name="sample",
        files=[
            RepositoryFile("analyzers/repository_scan.py", "source", "Python"),
            RepositoryFile("models/repository.py", "source", "Python"),
        ],
        directories=["analyzers", "models"],
        symbols=[
            Symbol(
                "scan", "scan_repository", "function", "Python",
                "analyzers/repository_scan.py", 1, 5, None, "public",
            ),
        ],
    )


def test_evidence_collection_normalizes_modules_symbols_artifacts_and_flows():
    evidence = collect_capability_evidence(
        _repository(),
        ArchitectureModel(
            "sample", "tool", "", entry_points=["scan_repository"],
        ),
        ArchetypeResult(RepositoryArchetype.DEVELOPER_TOOL, 0.8),
        architectural_flows=[{
            "title": "Repository Scanning Flow",
            "activities": ["Repository Scanning"],
            "representative_path": ["scan_repository"],
        }],
        artifact_names=["repository_map.json"],
        entry_points=[{"symbol": "scan_repository", "reason": "CLI entry"}],
        hotspots=[{"symbol": "scan_repository", "reason": "high fan-in"}],
        execution_flows=[{
            "name": "Repository Analysis Pipeline",
            "steps": [{"symbol": "scan_repository"}],
        }],
    )
    kinds = {item.type for item in evidence}
    assert {"module", "symbol", "artifact", "workflow", "flow_family", "archetype"} <= kinds
    assert evidence == sorted(evidence, key=lambda item: (item.type, item.source, item.reason))


def test_capability_matching_requires_independent_evidence_and_aggregates_sources():
    module_only = extract_architectural_capabilities([
        _evidence("module", "analyzers/repository_scan.py"),
    ])
    assert not module_only

    capabilities = discover_architectural_capabilities(
        _repository(),
        ArchitectureModel("sample", "tool", ""),
        architectural_flows=[{
            "title": "Repository Scanning Flow",
            "activities": ["Repository Scanning"],
            "representative_path": ["scan_repository"],
        }],
        artifact_names=["repository_map.json"],
    )
    repository_analysis = next(item for item in capabilities if item.name == "Repository Analysis")
    assert "analyzers/repository_scan.py" in repository_analysis.source_modules
    assert "scan_repository" in repository_analysis.source_symbols
    assert "repository_map.json" in repository_analysis.source_artifacts
    assert "Repository Scanning Flow" in repository_analysis.source_flows
    assert len(repository_analysis.inferred_from) >= 3
    assert repository_analysis.confidence > 0
    assert repository_analysis.evidence_score > 0
    assert "scanning files" in repository_analysis.description
    assert all(item.reason and item.contribution > 0 for item in repository_analysis.evidence)


def test_score_rises_with_independent_evidence_types():
    module = _evidence("module", "repository_scan.py")
    symbol = _evidence("symbol", "scan_repository")
    artifact = _evidence("artifact", "repository_map.json")
    base_score, base_confidence = _score([module, symbol])
    expanded_score, expanded_confidence = _score([module, symbol, artifact])
    assert expanded_score > base_score
    assert expanded_confidence > base_confidence


def test_generated_artifact_and_archetype_alone_do_not_imply_a_capability():
    capabilities = extract_architectural_capabilities([
        _evidence("artifact", "repository_knowledge.json"),
        _evidence("archetype", "framework"),
    ])
    assert capabilities == []


def _evidence(kind, source):
    from models.architectural_capability import CapabilityEvidence

    return CapabilityEvidence(kind, source, 0.1, 0.7, source)


def test_aliases_consolidate_and_capability_serialization_is_deterministic():
    assert normalize_capability_name("Repository Scanning") == "Repository Analysis"
    capabilities = discover_architectural_capabilities(
        _repository(),
        ArchitectureModel("sample", "tool", ""),
        artifact_names=["repository_map.json"],
    )
    first = json.dumps(capabilities_to_dict(capabilities), sort_keys=True)
    second = json.dumps(capabilities_to_dict(capabilities), sort_keys=True)
    assert first == second
    assert sum(item.name == "Repository Analysis" for item in capabilities) == 1


def test_catalog_synonyms_merge_into_one_capability():
    catalog = (
        CapabilityDefinition(
            "Repository Analysis", "Canonical description.",
            {"module": (r"scanner",), "artifact": (r"inventory",)},
            aliases=("Repository Scanning",),
        ),
        CapabilityDefinition(
            "Repository Scanning", "Duplicate description.",
            {"workflow": (r"discovery",)},
        ),
    )
    capabilities = extract_architectural_capabilities([
        _evidence("module", "scanner.py"),
        _evidence("artifact", "inventory.json"),
        _evidence("workflow", "discovery flow"),
    ], catalog)
    assert len(capabilities) == 1
    assert capabilities[0].name == "Repository Analysis"
    assert capabilities[0].description == "Canonical description."


def test_architectural_capability_aggregates_evidence_across_modules():
    model = _repository()
    model.files.extend([
        RepositoryFile("analyzers/architecture_analyzer.py", "source", "Python"),
        RepositoryFile("analyzers/architectural_insights.py", "source", "Python"),
    ])
    model.symbols.append(Symbol(
        "architecture", "analyze_architectural_insights", "function", "Python",
        "analyzers/architectural_insights.py", 1, 5, None, "public",
    ))
    capabilities = discover_architectural_capabilities(
        model,
        ArchitectureModel("sample", "tool", ""),
        artifact_names=["architecture_map.json"],
    )
    architectural_analysis = next(item for item in capabilities if item.name == "Architectural Analysis")
    assert {
        "analyzers/architecture_analyzer.py",
        "analyzers/architectural_insights.py",
    } <= set(architectural_analysis.source_modules)
    assert "analyze_architectural_insights" in architectural_analysis.source_symbols


def test_onboarding_writes_capability_artifact_and_renders_hub(tmp_path):
    repo = tmp_path / "repo"
    (repo / "analyzers").mkdir(parents=True)
    (repo / "analyzers" / "repository_scan.py").write_text(
        "def scan_repository():\n    return build_inventory()\n"
        "\ndef build_inventory():\n    return {}\n",
        encoding="utf-8",
    )
    (repo / "app.py").write_text(
        "from analyzers.repository_scan import scan_repository\n"
        "def main():\n    return scan_repository()\n"
        "\nif __name__ == '__main__':\n    main()\n",
        encoding="utf-8",
    )
    out = tmp_path / "output"
    result = run_onboarding(repo, out, allow_outside=True)
    artifact_names = {artifact.name for artifact in result.artifacts}
    assert "architectural_capabilities.json" in artifact_names
    assert "architectural_workflows.json" in artifact_names

    capabilities_path = out / "architectural_capabilities.json"
    workflows_path = out / "architectural_workflows.json"
    capabilities = json.loads(capabilities_path.read_text(encoding="utf-8"))
    workflows = json.loads(workflows_path.read_text(encoding="utf-8"))
    hub = json.loads((out / "knowledge_hub.json").read_text(encoding="utf-8"))
    assert capabilities == hub["architecture"]["architectural_capabilities"]
    assert workflows == hub["architecture"]["domain_workflows"]
    repository_analysis = next(item for item in capabilities if item["name"] == "Repository Analysis")
    assert repository_analysis["source_modules"]
    assert repository_analysis["source_symbols"]
    html = (out / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "Architectural Capabilities" in html
    assert ('id="arch-workflows"' in html) == bool(workflows)
    assert "Evidence sources:" in html
    assert html.index("<h2>Entry Points</h2>") < html.index("<h2>Architectural Capabilities</h2>")

    original = capabilities_path.read_bytes()
    original_workflows = workflows_path.read_bytes()
    run_onboarding(repo, out, allow_outside=True)
    assert capabilities_path.read_bytes() == original
    assert workflows_path.read_bytes() == original_workflows


def test_fastapi_app_surfaces_routes_without_claiming_an_analysis_capability(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README.md").write_text(
        "# User API\n\nFastAPI is a web framework for building APIs.\n", encoding="utf-8",
    )
    (repo / "main.py").write_text(
        "from fastapi import FastAPI\n"
        "app = FastAPI()\n"
        "@app.get('/users/')\n"
        "def list_users(): return []\n"
        "@app.post('/users/')\n"
        "def create_user(): return {}\n",
        encoding="utf-8",
    )
    out = tmp_path / "output"
    run_onboarding(repo, out, allow_outside=True)
    capabilities = json.loads((out / "architectural_capabilities.json").read_text(encoding="utf-8"))
    assert not any(item["name"] == "Framework Detection" for item in capabilities)
    assert json.loads((out / "architectural_workflows.json").read_text(encoding="utf-8")) == []
    html = (out / "knowledge_hub.html").read_text(encoding="utf-8")
    section = html.split('<section id="capabilities-workflows">', 1)[1].split("</section>", 1)[0]
    assert "GET /users/" in section and "POST /users/" in section
    assert "main.list_users" in section and "main.create_user" in section
    assert "No workflows were inferred." not in section
    assert '<h3>Workflows</h3>' not in section and 'href="#workflows"' not in section
    assert 'href="#arch-workflows"' not in section
