import json

import pytest

from analyzers.evidence_fusion import (
    WEIGHTS, capability_reasoning_chains, collect_evidence, findings_to_dict,
    generate_findings, normalize_concept,
)
from models.architectural_capability import ArchitecturalCapability, CapabilityEvidence
from models.architecture_model import ArchitectureModel
from models.domain_workflow import DomainWorkflow, WorkflowEvidence
from models.models import Dependency, RepositoryFile, RepositoryModel
from models.repository_archetype import ArchetypeResult, RepositoryArchetype
from models.symbols import Symbol


def _inputs():
    model = RepositoryModel(
        "example",
        files=[RepositoryFile("analyzers/repository_scan.py", "source")],
        directories=["analyzers"],
        dependencies=[Dependency("example-lib", None, "requirements.txt")],
        symbols=[Symbol(
            "scan", "scan_repository", "function", "Python",
            "analyzers/repository_scan.py", 10, 12, None, "public",
        )],
    )
    capability = ArchitecturalCapability(
        "capability-repository-analysis", "Repository Analysis", "Scans repository.",
        0.9, 0.5,
        evidence=[
            CapabilityEvidence("module", "analyzers/repository_scan.py", 0.1, 0.8, "module"),
            CapabilityEvidence("symbol", "scan_repository", 0.1, 0.8, "symbol"),
            CapabilityEvidence("artifact", "repository_map.json", 0.1, 0.8, "artifact"),
            CapabilityEvidence("flow_family", "Repository Analysis Flow", 0.1, 0.8, "flow"),
        ],
    )
    workflow = DomainWorkflow(
        "workflow-repository-understanding", "Repository Understanding Workflow",
        "Builds understanding.", 0.9, capabilities=["Repository Analysis"],
        evidence=[
            WorkflowEvidence("module", "analyzers/repository_scan.py", 0.1, 0.8),
            WorkflowEvidence("artifact", "repository_map.json", 0.1, 0.8),
            WorkflowEvidence("flow", "Repository Analysis Flow :: activity: scan", 0.1, 0.8),
        ],
    )
    flows = [{
        "title": "Repository Analysis Flow", "confidence": 0.85,
        "representative_path": ["scan_repository"],
    }]
    return model, capability, workflow, flows


def _inventory():
    model, capability, workflow, flows = _inputs()
    inventory = collect_evidence(
        model, ArchitectureModel("example", "tool", ""), [capability], [workflow], flows,
        ArchetypeResult(RepositoryArchetype.DEVELOPER_TOOL, 0.8),
        ["repository_map.json", "knowledge_hub.json", "architectural_findings.json"],
        [{"symbol": "scan_repository", "file": "analyzers/repository_scan.py"}],
        [{"symbol": "scan_repository", "file": "analyzers/repository_scan.py"}],
        {"external_dependencies": ["example-lib"]},
    )
    return inventory, capability, workflow


def test_normalization_groups_names_without_merging_entities():
    assert normalize_concept("analyzers/repository_scan.py") == normalize_concept("Repository Scanner")
    assert normalize_concept("Repository Scanner") == normalize_concept("scan_repository()")
    assert normalize_concept("analyzers.repository_scan.scan_repository") == normalize_concept("Repository Scanner")
    inventory, _, _ = _inventory()
    assert {item.type for item in inventory} == set(WEIGHTS)
    assert len({(item.type, item.name) for item in inventory}) == len(inventory)
    module = next(item for item in inventory if item.name == "analyzers/repository_scan.py" and item.type == "module")
    assert module.origins == ["architectural hotspots", "entry points", "repository files"]
    assert module.confidence == 0.84
    assert module.contribution == round(WEIGHTS["module"] * 0.84, 3)
    assert any(item.name == "requirements.txt" and "dependency overview" in item.origins for item in inventory)
    assert not any(item.name == "architectural_findings.json" for item in inventory)


def test_findings_trace_links_and_score_each_source_type_only_once():
    inventory, capability, workflow = _inventory()
    findings = generate_findings(inventory, [capability], [workflow])
    assert len(findings) == 1
    finding = findings[0]
    sources = {(item.type, item.name) for item in finding.evidence_sources}
    assert {("module", "analyzers/repository_scan.py"), ("symbol", "scan_repository"),
            ("flow", "Repository Analysis Flow"), ("artifact", "repository_map.json")} <= sources
    assert ("artifact", "knowledge_hub.json") not in sources
    assert finding.related_capabilities == ["Repository Analysis"]
    assert finding.related_workflows == [workflow.name]
    assert finding.related_flows == ["Repository Analysis Flow"]
    chain = capability_reasoning_chains(inventory, [capability])["Repository Analysis"]
    assert {"type": "module", "name": "analyzers/repository_scan.py"} in chain.supporting_evidence
    assert chain.reasoning_steps[-1].action == "identify_capability"
    assert finding.reasoning_chain.reasoning_steps[-1].action == "sum_strongest_contribution_per_type"
    assert finding.evidence_score == round(sum(
        max(item.contribution for item in finding.evidence_sources if item.type == kind)
        for kind in {item.type for item in finding.evidence_sources}
    ), 3)
    refs = {(item["type"], item["name"]) for item in finding.reasoning_chain.supporting_evidence}
    assert refs == sources
    assert all(
        (link.source["type"], link.source["name"]) in sources
        and (link.target["type"], link.target["name"]) in sources
        for link in finding.evidence_links
    )
    assert any(link.source == {"type": "module", "name": "analyzers/repository_scan.py"}
               and link.target == {"type": "capability", "name": "Repository Analysis"}
               for link in finding.evidence_links)
    first = json.dumps(findings_to_dict(findings), sort_keys=True)
    workflow.evidence.extend(workflow.evidence)
    second = json.dumps(findings_to_dict(generate_findings(list(reversed(inventory)), [capability], [workflow])), sort_keys=True)
    assert first == second
    assert len(generate_findings(inventory, [capability], [workflow, workflow])) == 1


def test_findings_require_real_linked_independent_evidence():
    inventory, capability, workflow = _inventory()
    inventory = [item for item in inventory if item.type not in {"module", "flow", "artifact", "symbol"}]
    assert generate_findings(inventory, [capability], [workflow]) == []


def test_conflicting_workflow_ids_are_rejected():
    inventory, capability, workflow = _inventory()
    conflict = DomainWorkflow(workflow.id, "Other Workflow", "Other.", 0.9)
    with pytest.raises(ValueError, match="Conflicting workflows"):
        generate_findings(inventory, [capability], [workflow, conflict])
