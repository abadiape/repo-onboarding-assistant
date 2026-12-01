import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyzers.business_insights import BusinessInsights
from analyzers.domain_discovery import DomainDiscovery
from analyzers.narrative_generation import BusinessNarrative, NarrativeWorkflow
from analyzers.repository_scan import scan_repository
from artifacts.knowledge_hub import build_knowledge_hub, render_knowledge_hub_html
from artifacts.knowledge_hub_data import _evidence_scope
from models.architecture_model import (
    ArchitectureComponent,
    ArchitectureModel,
    ArchitectureRelationship,
)
from models.models import RepositoryModel
from models.symbols import Evidence, Relationship


def _framework_hub(relationships_by_framework):
    relationships = []
    framework_summaries = {}
    for framework, groups in relationships_by_framework.items():
        count = 0
        for relationship_type, amount in groups.items():
            for index in range(amount):
                count += 1
                relationships.append(Relationship(
                    source_id=f"{framework}:source:{count}",
                    target_id=f"{framework}:target:{count}",
                    relationship_type=relationship_type,
                    confidence=0.9,
                    direct_observation=True,
                    evidence=[Evidence(
                        "src/routes.py", count, 3, "declaration evidence", "test-detector",
                    )],
                    framework_metadata={
                        "framework": framework,
                        "resolver_id": f"{framework}_resolver",
                        "declaration_kind": "route",
                        "resolution_status": "resolved",
                        "route": "/health",
                        "http_methods": ["GET"],
                    },
                ))
        framework_summaries[framework] = {
            "relationship_count": count,
            "detection_signals": ["imports"],
            "unresolved_count": 0,
            "ambiguous_count": 0,
            "partial_count": 0,
            "resolver_ids": [f"{framework}_resolver"],
            "diagnostic_warnings": [],
        }
    model = RepositoryModel(
        repository_name="framework-example",
        relationships=relationships,
        framework_resolution={
            "detected_frameworks": list(relationships_by_framework),
            "detected_conventions": [],
            "frameworks": framework_summaries,
        },
    )
    return build_knowledge_hub(
        model, ArchitectureModel(system_name="framework-example", system_type="application", description=""),
        DomainDiscovery(), BusinessInsights(),
        BusinessNarrative(system_name="framework-example", system_purpose="Example"), [],
    )


def test_hub_preserves_inferred_edges_and_escapes_untrusted_names():
    model = RepositoryModel(repository_name='<script>alert("x")</script>')
    architecture = ArchitectureModel(
        system_name="example", system_type="application", description="An example",
        components=[
            ArchitectureComponent(id="a", name="<Source>", type="module", description="Source"),
            ArchitectureComponent(id="b", name="Target", type="module", description="Target"),
        ],
        relationships=[
            ArchitectureRelationship(source="a", target="b", type="imports", description=""),
        ],
        execution_flows=[{"paths": [{"component_ids": ["a", "b"], "relationship_types": ["imports"]}]}],
    )
    narrative = BusinessNarrative(
        system_name="example", system_purpose="Example",
        workflows=[NarrativeWorkflow(name="Checkout", purpose="Pay", domains=["Payments"])],
    )
    hub = build_knowledge_hub(model, architecture, DomainDiscovery(), BusinessInsights(), narrative, ["summary.md"])
    assert hub["visualizations"][0]["edges"] == [
        {"source": "<Source>", "target": "Target", "label": "imports"}
    ]
    assert hub["visualizations"][1]["edges"] == hub["visualizations"][0]["edges"]
    assert hub["visualizations"][2]["edges"][0]["label"] == "associated with"
    html = render_knowledge_hub_html(hub)
    assert '<script>alert("x")</script>' not in html
    assert "&lt;Source&gt;" in html
    assert 'href="summary.md"' in html
    assert "https://" not in html
    assert "flowchart TD" not in html
    assert "<svg " in html
    assert 'href="#apis"' not in html


def test_architectural_flow_cards_escape_symbols_and_show_empty_activities():
    hub = _framework_hub({})
    hub["architecture"]["architectural_flows"] = [{
        "title": "<Flow>",
        "purpose": "Inspect <source>",
        "activities": [],
        "family_size": 2,
        "representative_path": ["main", "<symbol>"],
    }]
    html = render_knowledge_hub_html(hub)
    assert "&lt;Flow&gt;" in html
    assert "Inspect &lt;source&gt;" in html
    assert "&lt;symbol&gt;" in html
    assert "<symbol>" not in html
    assert "None identified" in html
    assert "2 execution paths" in html


def test_domain_workflow_cards_render_between_capabilities_and_flows():
    hub = _framework_hub({})
    hub["architecture"]["domain_workflows"] = [{
        "id": "workflow-repository-understanding",
        "name": "<Repository Understanding Workflow>",
        "description": "Builds understanding from <evidence>.",
        "confidence": 0.92,
        "stages": [{
            "order": 1,
            "title": "Repository Scanning",
            "description": "Inventory source files.",
            "contributing_capabilities": ["Repository Analysis"],
            "contributing_flows": ["Repository Analysis Pipeline"],
        }],
        "capabilities": ["Repository Analysis", "Symbol Discovery"],
    }]
    hub["architecture"]["architectural_capabilities"] = [{
        "name": "Repository Analysis",
        "description": "Analyzes source.",
        "confidence": 0.9,
    }]
    hub["architecture"]["architectural_flows"] = [{
        "title": "Repository Analysis Flow",
        "purpose": "Analyze.",
        "activities": ["Scan"],
        "family_size": 1,
        "representative_path": ["scan"],
    }]

    html = render_knowledge_hub_html(hub)

    assert "&lt;Repository Understanding Workflow&gt;" in html
    assert "Builds understanding from &lt;evidence&gt;." in html
    assert "Repository Scanning" in html
    assert "Contributing capabilities:" in html
    assert "92%" in html
    assert html.index("<h2>Architectural Capabilities</h2>") < html.index("<h2>Domain Workflows</h2>")
    assert html.index("<h2>Domain Workflows</h2>") < html.index("<h2>Architectural Flows</h2>")


def test_findings_render_in_order_and_escape_evidence():
    hub = _framework_hub({})
    hub["architecture"]["architectural_findings"] = [{
        "title": "<Finding>", "description": "Explains <analysis>.", "confidence": 0.75,
        "evidence_sources": [{"type": "module", "name": "<scan.py>"}],
        "related_capabilities": ["<Capability>"], "related_workflows": ["Workflow"],
    }]
    html = render_knowledge_hub_html(hub)
    assert "&lt;Finding&gt;" in html and "&lt;scan.py&gt;" in html
    assert "&lt;Capability&gt;" in html and "75%" in html
    assert html.index("<h2>Architectural Findings</h2>") < html.index("<h2>Architectural Capabilities</h2>")
    assert html.index("<h2>Domain Workflows</h2>") < html.index("<h2>Architectural Flows</h2>")


def test_start_here_and_learning_path_escape_ranked_evidence():
    hub = _framework_hub({})
    item = {
        "type": "workflow", "name": "<Start>", "score": 0.75,
        "justification": "<Reason>", "evidence": [{"type": "module", "name": "<source.py>"}],
    }
    hub["onboarding_narrative"] = {
        "summary": "<Purpose>", "start_here": [item],
        "learning_path": [{"order": 1, "title": "<Stage>", "description": "First", "related_items": [item]}],
    }
    html = render_knowledge_hub_html(hub)
    assert html.index('id="overview"') < html.index('id="start-here"') < html.index('id="learning-path"')
    assert "&lt;Start&gt;" in html and "&lt;source.py&gt;" in html
    assert "&lt;Reason&gt;" in html and "&lt;Stage&gt;" in html
    assert "<source.py>" not in html


def test_flow_diagram_explains_components_and_relationship_evidence():
    model = RepositoryModel(repository_name="example")
    architecture = ArchitectureModel(
        system_name="example", system_type="application", description="Layout",
        components=[
            ArchitectureComponent("a", "Models", "domain", "Model paths may hold data.", locations=["src/model"]),
            ArchitectureComponent("b", "Providers", "integration", "Provider roles vary.", locations=["src/providers"]),
        ],
        execution_flows=[{"paths": [{
            "component_ids": ["a", "b"], "relationship_types": ["references"],
            "relationship_evidence": [["src/model/example.py:2"]],
        }]}],
    )
    hub = build_knowledge_hub(
        model, architecture, DomainDiscovery(), BusinessInsights(),
        BusinessNarrative(system_name="example", system_purpose="Example"), [],
    )
    html = render_knowledge_hub_html(hub)
    assert 'class="diagram-legend" open' in html
    assert "Model paths may hold data." in html
    assert "Provider roles vary." in html
    assert "src/model/example.py:2" in html


def test_api_routes_group_methods_without_dropping_duplicate_declarations():
    def endpoint(path, method, module):
        return {
            "path": path, "method": method, "module": module, "source": module,
            "service": "", "service_method": "", "resources": [], "forced_parameters": [],
        }

    model = RepositoryModel(repository_name="example", api_inventory={"endpoints": [
        endpoint("/V1/other", "POST", "Other"),
        endpoint("/V1/zebra", "GET", "Last"),
        endpoint("/V1/<item>", "GET", "First"),
        endpoint("/V1/Banana", "POST", "Banana"),
        endpoint("/V1/<item>", "PUT", "Second"),
        endpoint("/V1/<item>", "GET", "Third"),
    ]})
    hub = build_knowledge_hub(
        model, ArchitectureModel(system_name="example", system_type="application", description=""),
        DomainDiscovery(), BusinessInsights(),
        BusinessNarrative(system_name="example", system_purpose="Example"), [],
    )
    html = render_knowledge_hub_html(hub)
    groups = html.split('<details class="card api-group">')[1:]
    assert len(groups) == 4
    assert '<span class="api-path">/V1/&lt;item&gt;</span>' in groups[0]
    assert '(3 declarations: GET, PUT)' in groups[0]
    assert groups[0].count('class="card api-card"') == 3
    assert all(name in groups[0] for name in ("First", "Second", "Third"))
    assert '<span class="api-path">/V1/Banana</span>' in groups[1]
    assert '<span class="api-path">/V1/other</span>' in groups[2]
    assert '<span class="api-path">/V1/zebra</span>' in groups[3]
    assert all(group.count('class="card api-card"') == 1 for group in groups[1:])
    assert "/V1/<item>" not in html


def test_api_inventory_is_visible_for_warnings_without_endpoints():
    model = RepositoryModel(
        repository_name="example",
        api_inventory={"endpoints": [], "warnings": ["Could not parse openapi.yaml."]},
    )
    hub = build_knowledge_hub(
        model, ArchitectureModel(system_name="example", system_type="application", description=""),
        DomainDiscovery(), BusinessInsights(),
        BusinessNarrative(system_name="example", system_purpose="Example"), [],
    )
    html = render_knowledge_hub_html(hub)
    assert 'href="#apis"' in html
    assert "Could not parse openapi.yaml." in html
    assert 'id="api-search"' not in html


def test_framework_relationships_are_complete_and_grouped_by_type():
    hub = _framework_hub({
        "fastapi": {
            "DECLARES_ROUTE": 5,
            "HANDLES_ROUTE": 5,
            "DEPENDS_ON_PROVIDER": 5,
        },
    })
    framework = hub["framework_relationships"]["frameworks"]["fastapi"]
    assert len(framework["items"]) == 15
    assert "omitted" not in framework
    assert all(item["evidence"][0]["column"] == 3 for item in framework["items"])
    html = render_knowledge_hub_html(hub)
    assert "Route declarations (5)" in html
    assert "Route handlers (5)" in html
    assert "Provider dependencies (5)" in html
    assert "15 relationships across 3 types." in html
    assert html.count('data-relationship-index=') == 15
    assert "additional relationships omitted" not in html
    assert 'class="relationship-disclosure"' not in html


def test_framework_groups_expand_semantically_and_keep_all_entries_in_html():
    hub = _framework_hub({
        "fastapi": {"DECLARES_ROUTE": 6, "HANDLES_ROUTE": 12},
    })
    html = render_knowledge_hub_html(hub)
    assert 'type="button" class="relationship-disclosure" hidden aria-expanded="false" aria-controls="framework-relationships-0-0">Show 1 more</button>' in html
    assert 'aria-controls="framework-relationships-0-1">Show 7 more</button>' in html
    assert html.count('class="relationship-disclosure"') == 2
    assert html.count('data-relationship-index=') == 18
    assert 'data-relationship-index="5" hidden' not in html
    assert "fetch(" not in html
    assert 'button.setAttribute("aria-expanded", String(!expanded));' in html
    assert 'hiddenEntries.forEach(entry => { entry.hidden = expanded; });' in html
    assert 'button.textContent = expanded' in html


def test_framework_disclosure_ids_are_unique_and_unknown_types_are_readable():
    hub = _framework_hub({
        "fastapi": {"CUSTOM_RELATIONSHIP": 6},
        "pytest": {"CUSTOM_RELATIONSHIP": 6},
    })
    html = render_knowledge_hub_html(hub)
    assert "Custom relationship (6)" in html
    assert 'aria-controls="framework-relationships-0-0"' in html
    assert 'aria-controls="framework-relationships-1-0"' in html
    assert html.count('id="framework-relationships-0-0"') == 1
    assert html.count('id="framework-relationships-1-0"') == 1


def test_framework_relationship_html_preserves_uncertainty_and_evidence():
    hub = _framework_hub({"fastapi": {"DECLARES_ROUTE": 3}})
    relationships = hub["framework_relationships"]["frameworks"]["fastapi"]["items"]
    relationships[0]["source_id"] = "unresolved:consumer"
    relationships[0]["source_name"] = "unresolved:consumer"
    relationships[0]["framework_metadata"]["resolution_status"] = "unresolved"
    relationships[1]["framework_metadata"]["receiver_resolution_status"] = "ambiguous"
    relationships[2]["framework_metadata"]["resolution_status"] = "partial"
    relationships[2]["framework_metadata"]["declaration_kind"] = "partial"
    html = render_knowledge_hub_html(hub)
    assert "unresolved:consumer" in html
    assert "unresolved" in html
    assert "resolved; receiver ambiguous" in html
    assert "partial" in html
    assert "declaration kind: partial" in html
    assert "src/routes.py:1:3 (test-detector)" in html
    assert "declaration evidence" in html
    assert "confidence 0.9" in html
    assert "observed declaration" in html
    assert "Resolver: fastapi_resolver" in html
    assert "route: /health" in html
    assert "http methods: GET" in html


def test_framework_relationship_html_displays_known_empty_routes():
    hub = _framework_hub({
        "fastapi": {
            "DECLARES_ROUTE": 3,
            "HANDLES_ROUTE": 1,
            "INCLUDES_ROUTER": 1,
        },
    })
    relationships = hub["framework_relationships"]["frameworks"]["fastapi"]["items"]
    declarations = [
        item for item in relationships if item["relationship_type"] == "DECLARES_ROUTE"
    ]
    include = next(
        item for item in relationships if item["relationship_type"] == "INCLUDES_ROUTER"
    )
    handler = next(
        item for item in relationships if item["relationship_type"] == "HANDLES_ROUTE"
    )
    declarations[0]["framework_metadata"]["route"] = ""
    declarations[1]["framework_metadata"]["route"] = None
    declarations[2]["framework_metadata"]["route"] = "products/<int:product_id>/"
    include["framework_metadata"]["route"] = ""
    del handler["framework_metadata"]["route"]

    html = render_knowledge_hub_html(hub)

    assert 'route: &quot;&quot; (empty)' in html
    assert 'route prefix: &quot;&quot; (no additional prefix)' in html
    assert "route: products/&lt;int:product_id&gt;/" in html
    assert "route: products/<int:product_id>/" not in html
    assert "route: None" not in html


def test_framework_relationship_empty_states_are_neutral():
    empty = _framework_hub({})
    empty_html = render_knowledge_hub_html(empty)
    assert "No supported framework or registration conventions were detected." in empty_html
    assert 'class="relationship-disclosure"' not in empty_html

    detected_without_relationships = _framework_hub({"fastapi": {}})
    detected_html = render_knowledge_hub_html(detected_without_relationships)
    assert "Fastapi (0)" in detected_html
    assert "no supported declarations were found" in detected_html
    assert 'class="relationship-disclosure"' not in detected_html


@pytest.mark.parametrize(("path", "scope", "label"), [
    ("app/routes.py", "primary_source", "Primary source only"),
    ("test_routes.py", "test", "Tests only"),
    ("tests/test_routes.py", "test", "Tests only"),
    ("tests/fixtures/framework_repo/routes.py", "test_fixture", "Test fixtures only"),
    ("examples/routes.py", "example", "Examples only"),
    ("samples/routes.py", "example", "Examples only"),
    ("docs/routes.py", "documentation", "Documentation only"),
])
def test_framework_scope_from_actual_declarations(tmp_path, path, scope, label):
    source = tmp_path / path
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(
        'from fastapi import FastAPI\napp = FastAPI()\n'
        '@app.get("/health")\ndef health():\n    pass\n',
        encoding="utf-8",
    )
    model = scan_repository(tmp_path)
    hub = build_knowledge_hub(
        model, ArchitectureModel(system_name="example", system_type="application", description=""),
        DomainDiscovery(), BusinessInsights(),
        BusinessNarrative(system_name="example", system_purpose="Example"), [],
    )
    group = hub["framework_relationships"]["frameworks"]["fastapi"]
    assert group["relationship_count"] > 0
    assert group["scope_counts"] == {scope: group["relationship_count"]}
    assert "FastAPI" not in model.frameworks
    html = render_knowledge_hub_html(hub)
    assert f"Evidence scope:</strong> {label}" in html
    assert "Test-fixture or example evidence does not mean" in html
    assert "runtime activation, reachability, deployment, execution order, or a call graph" in html
    assert path in html


@pytest.mark.parametrize(("path", "scope"), [
    ("tests/fixtures/a.py", "test_fixture"),
    ("tests/test_fixtures.py", "test"),
    ("app/fixtures/seed.py", "other"),
    ("docs/conf.py", "documentation"),
    ("vendor/tests/fixtures/a.py", "other"),
    ("build/tests/a.py", "other"),
    ("config/app.py", "other"),
    ("", "other"),
    ("../src/app.py", "other"),
    ("/src/app.py", "other"),
])
def test_evidence_scope_mapping_is_conservative(path, scope):
    assert _evidence_scope(path) == scope


def test_mixed_and_missing_evidence_are_counted_without_duplicate_relationships():
    hub = _framework_hub({"fastapi": {"DECLARES_ROUTE": 4}})
    group = hub["framework_relationships"]["frameworks"]["fastapi"]
    relations = [
        Relationship(
            source_id=item["source_id"], target_id=item["target_id"],
            relationship_type=item["relationship_type"], confidence=item["confidence"],
            direct_observation=item["direct_observation"], framework_metadata=item["framework_metadata"],
            evidence=[Evidence(**evidence) for evidence in item["evidence"]],
        )
        for item in group["items"]
    ]
    relations[0].evidence.extend([
        Evidence("tests/fixtures/app.py", 1, 0, "route", "test"),
        Evidence("tests/fixtures/other.py", 1, 0, "route", "test"),
    ])
    relations[1].evidence = [Evidence("tests/fixtures/app.py", 1, 0, "route", "test")]
    relations[2].evidence = [Evidence("", 1, 0, "", "test")]
    relations[3].evidence = []
    model = RepositoryModel(
        repository_name="mixed", relationships=relations,
        framework_resolution={"frameworks": {"fastapi": {"relationship_count": 4}}},
    )
    hub = build_knowledge_hub(
        model, ArchitectureModel(system_name="mixed", system_type="application", description=""),
        DomainDiscovery(), BusinessInsights(),
        BusinessNarrative(system_name="mixed", system_purpose="Example"), [],
    )
    group = hub["framework_relationships"]["frameworks"]["fastapi"]
    assert group["scope_counts"] == {"primary_source": 1, "test_fixture": 2, "other": 2}
    assert len(group["items"]) == 4
    html = render_knowledge_hub_html(hub)
    assert "Mixed: Primary source 1 · Test fixtures 2 · Other 2" in html
    assert html.count("Source location unavailable") >= 2
    assert "scope counts may overlap" in html.lower()


def test_actual_framework_declarations_in_mixed_scopes(tmp_path):
    source = (
        'from fastapi import FastAPI\napp = FastAPI()\n'
        '@app.get("/health")\ndef health():\n    pass\n'
    )
    for path in ("app/routes.py", "tests/fixtures/example/routes.py"):
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(source, encoding="utf-8")
    model = scan_repository(tmp_path)
    hub = build_knowledge_hub(
        model, ArchitectureModel(system_name="example", system_type="application", description=""),
        DomainDiscovery(), BusinessInsights(),
        BusinessNarrative(system_name="example", system_purpose="Example"), [],
    )
    group = hub["framework_relationships"]["frameworks"]["fastapi"]
    counts = group["scope_counts"]
    assert set(counts) == {"primary_source", "test_fixture"}
    assert sum(counts.values()) == group["relationship_count"]
    assert "Mixed: Primary source" in render_knowledge_hub_html(hub)
