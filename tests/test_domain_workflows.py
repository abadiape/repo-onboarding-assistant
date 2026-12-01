import json

from analyzers.domain_workflows import (
    collect_workflow_evidence,
    consolidate_workflows,
    synthesize_domain_workflows,
    workflows_to_dict,
)
from analyzers.workflow_catalog import normalize_workflow_name
from models.architecture_model import ArchitectureModel
from models.architectural_capability import ArchitecturalCapability
from models.domain_workflow import DomainWorkflow, WorkflowEvidence
from models.models import RepositoryFile, RepositoryModel
from models.repository_archetype import ArchetypeResult, RepositoryArchetype


def _capability(name):
    return ArchitecturalCapability(
        id=name.casefold().replace(" ", "-"),
        name=name,
        description=f"{name} description",
        confidence=0.82,
        evidence_score=0.35,
    )


def _evidence_and_workflows():
    capabilities = [
        _capability(name)
        for name in (
            "Repository Analysis", "Symbol Discovery", "Relationship Resolution",
            "Framework Detection", "Call Graph Construction", "Graph Analytics",
            "Dependency Analysis", "Architectural Analysis", "Knowledge Generation",
            "Documentation Generation",
        )
    ]
    model = RepositoryModel(
        repository_name="sample",
        files=[
            RepositoryFile(path, "source", "Python")
            for path in (
                "analyzers/repository_scan.py",
                "analyzers/ast/symbols.py",
                "analyzers/ast/relationship_resolver.py",
                "analyzers/ast/frameworks.py",
                "analyzers/call_graph.py",
                "analyzers/scan_dependencies.py",
                "analyzers/architecture_analyzer.py",
                "analyzers/architectural_insights.py",
                "artifacts/knowledge_hub.py",
                "analyzers/narrative_generation.py",
            )
        ],
        directories=["analyzers", "analyzers/ast", "artifacts"],
    )
    architecture = ArchitectureModel(
        "sample",
        "tool",
        "",
        entry_points=["analyzers/onboarding_skill.py"],
    )
    flows = [
        {
            "title": "Repository Analysis Pipeline",
            "activities": ["Repository Scanning", "Symbol Discovery", "Framework Detection"],
            "representative_path": ["scan_repository", "resolve_relationships"],
            "confidence": 0.88,
        },
        {
            "title": "Architecture Analysis Pipeline",
            "activities": ["Graph Construction", "Dependency Analysis", "Hotspot Detection"],
            "representative_path": ["build_call_graph", "analyze_architecture"],
            "confidence": 0.9,
        },
        {
            "title": "Knowledge Hub Generation",
            "activities": ["Knowledge Generation", "Documentation Generation"],
            "representative_path": ["build_knowledge_hub", "render_knowledge_hub_html"],
            "confidence": 0.86,
        },
    ]
    artifacts = [
        "repository_map.json", "repository_symbols.json", "repository_knowledge.json",
        "resolution_gap_report.json", "call_graph.json", "call_graph_analysis.json",
        "dependency_graph.mmd", "architecture_map.json", "architectural_hotspots.json",
        "knowledge_hub.json", "repository_story.md", "summary.md", "learning_path.md",
    ]
    evidence = collect_workflow_evidence(
        model,
        architecture,
        capabilities,
        flows,
        ArchetypeResult(RepositoryArchetype.DEVELOPER_TOOL, 0.8),
        artifacts,
        entry_points=[{"file": "analyzers/onboarding_skill.py", "symbol": "main"}],
        hotspots=[{"file": "analyzers/architecture_analyzer.py", "symbol": "analyze"}],
    )
    return evidence, flows


def test_evidence_collection_covers_supported_signals_and_is_stable():
    evidence, _ = _evidence_and_workflows()

    assert {item.type for item in evidence} == {
        "capability", "flow", "artifact", "module", "archetype",
    }
    assert any(item.source.startswith("Architecture Analysis Pipeline :: representative path:") for item in evidence)
    assert any(item.source == "analyzers/onboarding_skill.py" for item in evidence)
    assert evidence == sorted(evidence, key=lambda item: (item.type, item.source))


def test_synthesis_maps_capabilities_and_extracts_ordered_workflow_stages():
    evidence, _ = _evidence_and_workflows()
    workflows = synthesize_domain_workflows(evidence)
    by_name = {item.name: item for item in workflows}

    assert {
        "Repository Understanding Workflow",
        "Architecture Analysis Workflow",
        "Knowledge Generation Workflow",
    } <= set(by_name)
    repository = by_name["Repository Understanding Workflow"]
    assert repository.capabilities == [
        "Framework Detection", "Relationship Resolution", "Repository Analysis", "Symbol Discovery",
    ]
    assert [stage.title for stage in repository.stages] == [
        "Repository Scanning", "Symbol Discovery",
        "Relationship Resolution", "Framework Detection",
    ]
    assert "Repository Scanning" in repository.description
    assert repository.source_flows == ["Repository Analysis Pipeline"]
    assert repository.evidence_score > 0
    assert repository.confidence > 0

    architecture = by_name["Architecture Analysis Workflow"]
    assert [stage.order for stage in architecture.stages] == list(range(1, len(architecture.stages) + 1))
    assert any(stage.contributing_capabilities for stage in architecture.stages)
    assert any(stage.contributing_flows for stage in architecture.stages)


def test_single_capability_cannot_create_a_workflow():
    evidence = [
        WorkflowEvidence("capability", "Repository Analysis", 0.2, 0.8),
        WorkflowEvidence("module", "analyzers/repository_scan.py", 0.08, 0.7),
        WorkflowEvidence("artifact", "repository_map.json", 0.17, 0.86),
    ]

    assert synthesize_domain_workflows(evidence) == []


def test_catalog_aliases_and_overlap_consolidation_keep_canonical_inventory():
    assert normalize_workflow_name("Repository Discovery Workflow") == "Repository Understanding Workflow"
    broad = DomainWorkflow(
        id="workflow-architecture-analysis",
        name="Architecture Analysis Workflow",
        description="Architecture summary",
        confidence=0.8,
        capabilities=["Call Graph Construction", "Graph Analytics", "Architectural Analysis"],
        evidence_score=0.4,
        evidence=[
            WorkflowEvidence("capability", "Call Graph Construction", 0.2, 0.8),
            WorkflowEvidence("capability", "Graph Analytics", 0.2, 0.8),
        ],
    )
    narrow = DomainWorkflow(
        id="workflow-graph-construction",
        name="Graph Construction Workflow",
        description="Graph summary",
        confidence=0.7,
        capabilities=["Call Graph Construction", "Graph Analytics"],
        evidence_score=0.3,
        evidence=[
            WorkflowEvidence("capability", "Call Graph Construction", 0.2, 0.8),
            WorkflowEvidence("capability", "Graph Analytics", 0.2, 0.8),
            WorkflowEvidence("artifact", "call_graph.json", 0.17, 0.8),
        ],
    )

    consolidated = consolidate_workflows([narrow, broad])

    assert len(consolidated) == 1
    assert consolidated[0].name == "Architecture Analysis Workflow"
    assert set(consolidated[0].capabilities) == {
        "Call Graph Construction", "Graph Analytics", "Architectural Analysis",
    }
    assert {item.type for item in consolidated[0].evidence} == {"capability", "artifact"}


def test_workflow_serialization_is_deterministic():
    evidence, _ = _evidence_and_workflows()
    workflows = synthesize_domain_workflows(evidence)

    first = json.dumps(workflows_to_dict(workflows), sort_keys=True)
    second = json.dumps(workflows_to_dict(synthesize_domain_workflows(evidence)), sort_keys=True)

    assert first == second
    assert len({item["id"] for item in workflows_to_dict(workflows)}) == len(workflows)
