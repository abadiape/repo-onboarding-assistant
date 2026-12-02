import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyzers.business_insights import BusinessInsights
from analyzers.domain_discovery import DomainDiscovery
from analyzers.narrative_generation import BusinessNarrative, NarrativeWorkflow
from analyzers.repository_scan import scan_repository
from artifacts.knowledge_hub import _diagram, build_knowledge_hub, render_knowledge_hub_html
from artifacts.knowledge_hub_data import _evidence_scope
from models.architecture_model import (
    ArchitectureComponent,
    ArchitectureModel,
    ArchitectureRelationship,
)
from models.models import RepositoryModel
from models.symbols import Evidence, Relationship


def _section(html, section_id):
    start = html.index(f'<section id="{section_id}">')
    return html[start:html.index("</section>", start) + len("</section>")]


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


@pytest.mark.parametrize("optional_views", [False, True])
def test_navigation_groups_related_views_and_keeps_artifacts_last(optional_views):
    hub = _framework_hub({})
    if optional_views:
        hub["repository_archetype"] = {
            "archetype": "business_application", "confidence": 0.8, "evidence": [],
        }
        hub["workflows"] = [{
            "name": "Checkout", "purpose": "Complete a purchase.", "domains": [], "modules": [],
        }]
        hub["critical_modules"] = [{
            "name": "app", "tier": "core", "path": "app.py", "rationale": "Entry",
            "domains": [], "business_impact": "Unknown", "recommendation": "Read",
        }]
        hub["api_inventory"] = {"endpoints": [], "warnings": ["API warning"]}
        hub["visualizations"][0]["edges"] = [{"source": "a", "target": "b", "label": "uses"}]
    html = render_knowledge_hub_html(hub)
    nav = html.split('<nav aria-label="Knowledge Hub views">', 1)[1].split("</nav>", 1)[0]
    links = re.findall(r'href="#([^"]+)"', nav)

    expected = ["overview", "capabilities-workflows"]
    if optional_views:
        expected.append("business")
    expected += ["learning-path", "week", "architecture"]
    if optional_views:
        expected.append("visualizations")
    expected.append("framework-relationships")
    if optional_views:
        expected += ["modules", "apis"]
    expected.append("artifacts")
    assert links == expected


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


def test_artifact_explorer_shows_descriptions_and_preserves_safe_links():
    hub = _framework_hub({})
    hub["artifacts"] = ["summary.md", "unknown <file>.json"]
    hub["artifact_descriptions"] = {"summary.md": "Overview of <repository> & setup."}

    section = _section(render_knowledge_hub_html(hub), "artifacts")
    assert '<dt><a href="summary.md">summary.md</a></dt>' in section
    assert "<dd>Overview of &lt;repository&gt; &amp; setup.</dd>" in section
    assert '<a href="unknown%20%3Cfile%3E.json">unknown &lt;file&gt;.json</a>' in section
    assert "<dd>Description unavailable.</dd>" in section

    hub["artifacts"] = []
    assert "No artifacts are available." in _section(render_knowledge_hub_html(hub), "artifacts")


def test_architecture_diagram_groups_destinations_by_source_and_type():
    hub = _framework_hub({})
    edges = [
        {"source": "Analyzers", "label": "imports", "target": "Artifacts", "evidence": ["src/a.py:1"]},
        {"source": "Analyzers", "label": "imports", "target": "Domain Layer"},
        {"source": "Analyzers", "label": "constructs", "target": "Domain Layer"},
        {"source": "Analyzers", "label": "constructs", "target": "Modules"},
        {"source": "Analyzers", "label": "constructs", "target": "Registries"},
        {"source": "Other", "label": "uses", "target": "<Target>"},
    ]
    hub["visualizations"][0]["edges"] = edges
    html = render_knowledge_hub_html(hub)
    visualization = _section(html, "visualizations")
    svg = ElementTree.fromstring(visualization[visualization.index("<svg "):visualization.index("</svg>") + 6])
    assert "Analyzers imports Domain Layer" in svg.get("aria-label")
    assert "Other uses <Target>" in svg.get("aria-label")
    ns = {"svg": "http://www.w3.org/2000/svg"}
    rows = svg.findall('.//svg:g[@class="architecture-relationship-row"]', ns)
    assert len(rows) == 3
    sources = [row.find('svg:text[@class="architecture-source"]', ns) for row in rows]
    assert [" ".join(element.itertext()) for element in sources] == ["Analyzers", "Analyzers", "Other"]
    labels = [row.find('svg:text[@class="architecture-label"]', ns) for row in rows]
    assert [" ".join(label.itertext()) for label in labels] == ["imports", "constructs", "uses"]
    for row, label in zip(rows, labels):
        arrow = row.find("svg:path", ns)
        arrow_y = int(arrow.get("d").split()[1])
        assert int(label.get("y")) < arrow_y
        assert 250 < int(label.get("x")) < 470
    targets = [" ".join(row.find('svg:text[@class="architecture-targets"]', ns).itertext()) for row in rows]
    assert targets == ["Artifacts Domain Layer", "Domain Layer Modules Registries", "<Target>"]
    assert "src/a.py:1" in visualization
    assert hub["visualizations"][0]["edges"] == edges


def test_architecture_diagram_splits_large_groups_without_dropping_destinations():
    edges = [
        {"source": "A very long source component name", "label": "imports", "target": f"Module{index:03}"}
        for index in range(60)
    ]
    edges.append({"source": "Other", "label": "uses", "target": "Z" * 100})
    visualization = {"title": "Architecture relationships", "edges": edges, "omitted": 4}
    html = _diagram(visualization, 0, group_relationships=True)
    svg = ElementTree.fromstring(html[html.index("<svg "):html.index("</svg>") + 6])
    ns = {"svg": "http://www.w3.org/2000/svg"}
    rows = svg.findall('.//svg:g[@class="architecture-relationship-row"]', ns)
    assert len(rows) > 2
    targets = [row.find('svg:text[@class="architecture-targets"]', ns) for row in rows]
    text = " ".join(" ".join(target.itertext()) for target in targets)
    assert all(f"Module{index:03}" in text for index in range(60))
    labels = [" ".join(row.find('svg:text[@class="architecture-label"]', ns).itertext()) for row in rows]
    assert labels == ["imports"] * (len(rows) - 1) + ["uses"]
    assert "".join(targets[-1].itertext()) == "Z" * 100
    assert all(len(span.text or "") <= 14 for target in targets for span in target)
    assert "4 additional associations are omitted" in html


@pytest.mark.parametrize("group_relationships", [False, True])
def test_diagram_distinguishes_sources_destinations_and_labels(group_relationships):
    visualization = {
        "title": "Relationships",
        "edges": [{"source": "Source", "target": "Destination", "label": "uses"}],
        "omitted": 0,
    }
    html = _diagram(visualization, 0, group_relationships=group_relationships)
    svg = ElementTree.fromstring(html[html.index("<svg "):html.index("</svg>") + 6])
    ns = {"svg": "http://www.w3.org/2000/svg"}
    style = svg.find("svg:style", ns).text
    classes = ("architecture-source", "architecture-targets", "architecture-label") if group_relationships else (
        "diagram-source", "diagram-target", "diagram-label",
    )
    for css_class in classes:
        assert svg.find(f'.//*[@class="{css_class}"]', ns) is not None
        assert f".{css_class}" in style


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


def test_execution_paths_share_starting_steps_and_keep_distinct_branches():
    hub = _framework_hub({})

    def step(symbol):
        return {"symbol_id": symbol, "symbol": symbol, "role": "logic", "file": "app.py"}

    def flow(name, entry_type, symbols, entry_id="main"):
        return {
            "name": name, "entry_point": {"symbol_id": entry_id, "type": entry_type},
            "steps": [step(symbol) for symbol in symbols],
            "narrative": "Repeated narrative",
        }

    hub["architecture"]["resolved_execution_flows"] = [
        flow("Main", "CLI Command", ["main", "shared", "first"]),
        flow("Main (path 2)", "CLI Command", ["main", "shared", "<second>"]),
        flow("Main (path 3)", "CLI Command", ["main", "shared"]),
        flow("Main", "Python Script", ["main", "shared", "first"]),
        flow("Other", "CLI Command", ["other", "work"], "other"),
    ]

    html = render_knowledge_hub_html(hub)
    section = html.split('<div class="block" id="arch-execution-flows">', 1)[1].split(
        '<div class="block" id="arch-dependencies">', 1,
    )[0]
    assert '<div class="stack">' in section
    assert section.count("<strong>main</strong>") == 1
    assert section.count("<strong>shared</strong>") == 1
    assert section.count("<strong>first</strong>") == 1
    assert "<strong>&lt;second&gt;</strong>" in section
    assert '<ol start="3">' in section
    assert "Path ends at the shared steps." in section
    assert "Entry point: CLI Command, Python Script" in section
    assert "Repeated narrative" not in section
    assert "<strong>other</strong>" in section


def test_symbol_relationships_keep_all_evidence_and_disclose_only_extra_entries():
    relationships = [
        Relationship(
            source_id=f"source:{index}", target_id=f"target:{index}",
            relationship_type="INHERITS", confidence=0.8, direct_observation=True,
            evidence=[Evidence("src/app.py", index + 1, 0, f"evidence {index}", "test")],
        )
        for index in range(7)
    ]
    model = RepositoryModel(repository_name="example", relationships=relationships)
    hub = build_knowledge_hub(
        model, ArchitectureModel(system_name="example", system_type="application", description=""),
        DomainDiscovery(), BusinessInsights(),
        BusinessNarrative(system_name="example", system_purpose="Example"), [],
    )
    group = hub["symbol_relationships"]["inheritance"]
    assert group["count"] == len(group["items"]) == 7
    assert group["items"][-1]["evidence"][0]["extract"] == "evidence 6"

    html = render_knowledge_hub_html(hub)
    section = html.split('<div class="block" id="arch-symbol-relationships">', 1)[1].split(
        "</div></div>", 1,
    )[0]
    assert "Inheritance (7)" in section
    assert section.count("data-relationship-index=") == 7
    assert 'aria-controls="symbol-relationships-2">Show 2 more</button>' in section
    assert "evidence 6" in section
    assert 'data-relationship-index="6" hidden' not in section


def test_relationship_disclosures_toggle_independently():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to exercise relationship disclosures")
    html = render_knowledge_hub_html(_framework_hub({}))
    script = html.split("<script>", 1)[1].split("</script>", 1)[0]
    harness = """
const vm = require("node:vm");
const script = require("node:fs").readFileSync(0, "utf8");
const lists = [7, 6].map(count => Array.from({length: count}, () => ({hidden: false})));
const buttons = lists.map((entries, index) => ({
  hidden: true, attrs: {"aria-controls": "list-" + index, "aria-expanded": "false"},
  getAttribute(name) { return this.attrs[name]; },
  setAttribute(name, value) { this.attrs[name] = value; },
  addEventListener(name, callback) { this.click = callback; }
}));
const document = {
  querySelectorAll(selector) { return selector === ".relationship-disclosure" ? buttons : []; },
  querySelector() { return null; },
  getElementById(id) {
    const index = Number(id.slice(5));
    return id.startsWith("list-") ? {querySelectorAll: () => lists[index]} : null;
  }
};
vm.runInNewContext(script, {document, location: {hash: ""}, window: {addEventListener() {}}});
function check(condition) { if (!condition) throw new Error("disclosure state mismatch"); }
check(lists[0].filter(entry => entry.hidden).length === 2);
check(lists[1].filter(entry => entry.hidden).length === 1);
check(!buttons[0].hidden);
buttons[0].click();
check(lists[0].every(entry => !entry.hidden));
check(lists[1][5].hidden);
check(buttons[0].attrs["aria-expanded"] === "true" && buttons[0].textContent === "Show less");
buttons[0].click();
check(lists[0][5].hidden && lists[0][6].hidden);
check(buttons[0].attrs["aria-expanded"] === "false" && buttons[0].textContent === "Show 2 more");
"""
    result = subprocess.run([node, "-e", harness], input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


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


def test_architecture_confidence_badges_show_values_and_thresholds():
    hub = _framework_hub({})
    hub["architecture"]["architectural_capabilities"] = [
        {"name": "High", "description": "High confidence.", "confidence": 0.8},
        {"name": "Rounded", "description": "Rounded confidence.", "confidence": 0.799},
        {"name": "Lower", "description": "Lower confidence.", "confidence": 0.794},
    ]
    hub["architecture"]["domain_workflows"] = [
        {"name": "Workflow", "description": "Description.", "confidence": 0.93},
    ]
    hub["architecture"]["architectural_findings"] = [
        {"title": "Finding", "description": "Description.", "confidence": 0.56},
    ]

    html = render_knowledge_hub_html(hub)
    assert html.count('<span class="badge badge-high">Confidence: 80%</span>') == 2
    assert '<span class="badge">Confidence: 79%</span>' in html
    assert '<span class="badge badge-high">Confidence: 93%</span>' in html
    assert '<span class="badge">Confidence: 56%</span>' in html
    assert "Confidence is a heuristic, not a probability or ranking." in html


def test_workflows_combine_findings_without_repeating_matching_descriptions():
    hub = _framework_hub({})
    hub["architecture"]["domain_workflows"] = [
        {"name": "<Main Workflow>", "description": "Explains <work>.", "confidence": 0.8,
         "stages": [{"title": "<First stage>", "description": "Inspect <inputs>."}],
         "capabilities": ["<Shared capability>"]},
        {"name": "Other Workflow", "description": "Another workflow.", "confidence": 0.8},
    ]
    hub["onboarding_experience"]["important_findings"] = [
        {"title": "<Main Workflow>", "explanation": "Explains <work>."},
        {"title": "<Main Workflow>", "explanation": "Additional <insight>."},
        {"title": "<Separate finding>", "explanation": "A distinct observation."},
    ]
    html = render_knowledge_hub_html(hub)
    section = _section(html, "capabilities-workflows")
    assert 'href="#capabilities-workflows">Capabilities &amp; Workflows</a>' in html
    assert '<h2>Capabilities &amp; Workflows</h2>' in section
    assert section.index('id="core-concepts"') < section.index('id="workflows"')
    assert 'href="#core-concepts">Capabilities</a>' in section
    assert 'href="#workflows">Workflows</a>' in section
    assert 'href="#important-findings"' not in html and 'id="important-findings"' not in html
    assert section.count("&lt;Main Workflow&gt;") == 1
    assert section.count("Explains &lt;work&gt;.") == 1
    assert "Additional &lt;insight&gt;." in section
    assert "Other Workflow" in section
    assert "&lt;Separate finding&gt;" in section and "A distinct observation." in section
    assert "Stages and contributing capabilities" in section
    assert "&lt;First stage&gt;" in section and "Inspect &lt;inputs&gt;." in section
    assert "Contributing capabilities:" in section and "&lt;Shared capability&gt;" in section
    assert '<a href="#arch-workflows">Explore workflow evidence in Architecture &amp; Evidence</a>' in section
    assert 'hash === "important-findings" ? "workflows"' in html


def test_workflows_retains_findings_when_no_workflows_are_available():
    hub = _framework_hub({})
    hub["onboarding_experience"]["important_findings"] = [
        {"title": "Finding only", "explanation": "Useful observation."},
    ]
    html = render_knowledge_hub_html(hub)
    section = _section(html, "capabilities-workflows")
    assert "No workflows were inferred." in section
    assert "Finding only" in section and "Useful observation." in section


def test_combined_view_keeps_distinct_capabilities_and_shared_workflows():
    hub = _framework_hub({})
    hub["onboarding_experience"]["core_concepts"] = [{
        "name": "Dependency Analysis", "explanation": "Inspects dependencies.",
        "importance": "Useful to understand.",
    }]
    hub["architecture"]["domain_workflows"] = [
        {"name": "Dependency Analysis Workflow", "description": "Explains dependency discovery.",
         "confidence": 0.8, "capabilities": ["Dependency Analysis"]},
        {"name": "Architecture Analysis Workflow", "description": "Explains architecture discovery.",
         "confidence": 0.8, "capabilities": ["Dependency Analysis"]},
    ]

    section = _section(render_knowledge_hub_html(hub), "capabilities-workflows")
    assert "Inspects dependencies." in section and "Useful to understand." in section
    assert "Explains dependency discovery." in section and "Explains architecture discovery." in section
    assert section.count("<strong>Contributing capabilities:</strong> Dependency Analysis") == 2


def test_core_concepts_combine_capabilities_and_preserve_distinct_context():
    hub = _framework_hub({})
    hub["onboarding_experience"]["core_concepts"] = [
        {"name": "<Foundation>", "explanation": "A short explanation.",
         "importance": "Learn <this> first."},
        {"name": "Second", "explanation": "Onboarding context.",
         "importance": "Why this matters."},
        {"name": "Concept only", "explanation": "An independent concept.",
         "importance": "Useful to know."},
    ]
    hub["architecture"]["architectural_capabilities"] = [
        {"name": "<foundation>", "description": "A short explanation. The <extended> detail.",
         "confidence": 0.9},
        {"name": "Second", "description": "A distinct capability explanation.", "confidence": 0.8},
        {"name": "Extra capability", "description": "Additional capability.", "confidence": 0.7},
    ]
    html = render_knowledge_hub_html(hub)
    section = _section(html, "capabilities-workflows")
    assert 'href="#capabilities-workflows">Capabilities &amp; Workflows</a>' in html
    assert 'href="#capabilities"' not in html and 'id="capabilities"' not in html
    assert section.count("&lt;Foundation&gt;") == 1
    assert section.count("A short explanation.") == 1
    assert "The &lt;extended&gt; detail." in section and "Learn &lt;this&gt; first." in section
    assert "A distinct capability explanation." in section and "Onboarding context." in section
    assert "Why this matters." in section and "An independent concept." in section
    assert section.index("Concept only") < section.index("Extra capability")
    assert '<a href="#arch-capabilities">See capability evidence in Architecture &amp; Evidence</a>' in section
    assert 'hash === "capabilities" ? "core-concepts"' in html


def test_core_concepts_shows_capabilities_when_no_concepts_are_inferred():
    hub = _framework_hub({})
    hub["architecture"]["architectural_capabilities"] = [{
        "name": "Capability only", "description": "Still available.", "confidence": 0.8,
    }]
    html = render_knowledge_hub_html(hub)
    section = _section(html, "capabilities-workflows")
    assert "No core concepts were inferred." in section
    assert "Capability only" in section and "Still available." in section


def test_human_onboarding_sections_escape_content_without_ranking_metadata():
    hub = _framework_hub({})
    experience = hub["onboarding_experience"]
    experience["start_here"]["recommendations"] = [{"title": "<Start>", "explanation": "<Reason>"}]
    experience["learning_path"] = [{
        "title": "<Stage>", "objective": "First", "recommended_files": ["<source.py>"],
        "expected_outcome": "Done",
    }]
    html = render_knowledge_hub_html(hub)
    assert html.index('id="overview"') < html.index('id="core-concepts"') < html.index('id="learning-path"')
    assert "&lt;Start&gt;" in html and "&lt;source.py&gt;" in html
    assert "&lt;Reason&gt;" in html and "&lt;Stage&gt;" in html
    assert "<source.py>" not in html
    onboarding_html = _section(html, "capabilities-workflows") + _section(html, "learning-path")
    assert "confidence" not in onboarding_html.lower() and "score" not in onboarding_html.lower()


def test_first_week_is_a_guided_sequence_and_formats_inline_paths():
    hub = _framework_hub({})
    hub["learning_path"] = [
        {"title": "<Find the entry point>", "detail": "Start with `src/<main>.py`, then ask <owner>."},
        {"title": "Trace a workflow", "detail": "Follow one example through the application."},
    ]

    html = render_knowledge_hub_html(hub)
    week_start = html.index('<section id="week">')
    week = html[week_start:html.index("</section>", week_start)]

    assert "<h2>Your First Week</h2>" in week
    assert "Build understanding one step at a time." in week
    assert '<div class="stack week-plan">' in week
    assert '<article class="card day"><span>Day 1</span><div>' in week
    assert "<h3>&lt;Find the entry point&gt;</h3>" in week
    assert "<code>src/&lt;main&gt;.py</code>" in week
    assert "then ask &lt;owner&gt;." in week
    assert "Start with `src/" not in week
    assert '<a href="#learning-path">Learning Path</a>' in week


def test_learning_path_includes_file_reasons_and_deferred_areas():
    hub = _framework_hub({})
    experience = hub["onboarding_experience"]
    experience["learning_path"] = [
        {"title": "First", "objective": "Learn", "recommended_files": ["<main.py>", "unknown.py"],
         "expected_outcome": "Understand"},
        {"title": "Next", "objective": "Explore", "recommended_files": [], "expected_outcome": "Done"},
    ]
    experience["recommended_files"] = [
        {"path": "<main.py>", "reason": "Read the <entry point>", "priority": "High"},
        {"path": "extra.py", "reason": "Explore more", "priority": "Medium"},
    ]
    experience["ignore_for_now"] = [{"path": "<fixtures>", "reason": "Not needed yet"}]

    html = render_knowledge_hub_html(hub)
    learning = _section(html, "learning-path")
    assert 'href="#learning-path">Learning Path</a>' in html
    assert 'href="#read-files"' not in html and 'id="read-files"' not in html
    assert "Read the &lt;entry point&gt; &mdash; <code>&lt;main.py&gt;</code>" in learning
    assert "Priority: High" in learning
    assert "<code>unknown.py</code>" in learning
    assert "No specific files identified." in learning
    assert "<h2>Additional Files</h2>" in learning
    assert "Explore more &mdash; <code>extra.py</code>" in learning
    assert learning.count("&lt;main.py&gt;") == 1
    assert "<h2>Ignore For Now</h2>" in learning and "&lt;fixtures&gt;: Not needed yet" in learning
    assert 'hash === "read-files" ? "learning-path"' in html


def test_learning_path_combines_starting_advice_without_repeating_stages():
    hub = _framework_hub({})
    experience = hub["onboarding_experience"]
    experience["start_here"] = {
        "rationale": "Begin with the <basics>.",
        "recommendations": [
            {"title": "Explore Main Workflow", "explanation": "A useful <workflow>."},
            {"title": "Read README.md", "explanation": "Read the introduction."},
            {"title": "Follow src/main.py", "explanation": "Trace the entry point."},
            {"title": "Learn Analysis", "explanation": "Understand the system."},
            {"title": "Learn Design", "explanation": "A distinct <tip>."},
        ],
    }
    experience["learning_path"] = [
        {"title": "Purpose", "objective": "Learn why", "recommended_files": ["README.md"],
         "expected_outcome": "Understand"},
        {"title": "Entry", "objective": "Trace", "recommended_files": ["src/main.py"],
         "expected_outcome": "Follow execution"},
        {"title": "Explore Analysis", "objective": "Understand the system.", "recommended_files": [],
         "expected_outcome": "Know the system"},
        {"title": "Explore Design", "objective": "Learn design.", "recommended_files": [],
         "expected_outcome": "Know the design"},
    ]
    experience["recommended_files"] = [
        {"path": "README.md", "reason": "Repository introduction.", "priority": "High"},
    ]
    html = render_knowledge_hub_html(hub)
    learning = _section(html, "learning-path")
    assert 'href="#start-here"' not in html and 'id="start-here"' not in html
    assert '<a href="#learning-path">Start the learning path</a>' in html
    assert "Begin with the &lt;basics&gt;." in learning
    assert "Explore Main Workflow" in learning and "A useful &lt;workflow&gt;." in learning
    assert "Read README.md" not in learning and "Follow src/main.py" not in learning
    assert learning.count("Understand the system.") == 1
    assert "A distinct &lt;tip&gt;." in learning
    assert "Repository introduction. &mdash; <code>README.md</code>" in learning
    assert "Trace the entry point. &mdash; <code>src/main.py</code>" in learning
    assert 'hash === "start-here" ? "learning-path"' in html


def test_starting_advice_survives_without_learning_stages():
    hub = _framework_hub({})
    hub["onboarding_experience"]["learning_path"] = []
    hub["onboarding_experience"]["start_here"]["recommendations"] = [
        {"title": "Ask a maintainer", "explanation": "Confirm the purpose."},
    ]
    html = render_knowledge_hub_html(hub)
    learning = _section(html, "learning-path")
    assert "Ask a maintainer" in learning and "Confirm the purpose." in learning
    assert "No evidence-backed learning stages were inferred." in learning


@pytest.mark.parametrize("technical", [True, False])
def test_repository_guide_combines_overviews_without_repeating_purpose(technical):
    hub = _framework_hub({})
    hub["onboarding_experience"]["repository_overview"].update({
        "summary": "A unique introduction.",
        "purpose": "A unique introduction. It helps contributors.",
        "primary_workflow": "Main workflow",
        "primary_capability": "Core capability",
    })
    hub["overview"]["purpose"] = "A unique introduction."
    if technical:
        hub["repository_archetype"] = {
            "archetype": "library", "confidence": 0.8, "evidence": ["<classification evidence>"],
        }
        hub["technical_topics"] = [{"title": "Public APIs", "evidence": ["<api.py>"]}]
    else:
        hub["overview"]["business_focus"] = ["<Payments>"]

    html = render_knowledge_hub_html(hub)
    guide = _section(html, "overview")
    assert '<a href="#overview">Repository Guide</a>' in html
    assert "<h2>Repository Guide</h2>" in guide
    assert 'id="analysis-overview"' not in html and 'href="#analysis-overview"' not in html
    assert guide.count("A unique introduction.") == 1
    assert "It helps contributors." in guide
    assert "Main workflow" in guide and "Core capability" in guide
    assert "<summary>Analysis details</summary>" in guide
    assert "Learning path" in guide
    if technical:
        assert "&lt;classification evidence&gt;" in guide and "&lt;api.py&gt;" in guide
    else:
        assert "&lt;Payments&gt;" in guide
    assert 'hash === "analysis-overview" ? "overview" : hash' in html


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


def test_architecture_view_explains_how_to_read_and_links_to_sections():
    hub = _framework_hub({})

    html = render_knowledge_hub_html(hub)
    architecture_start = html.index('<section id="architecture">')
    architecture = html[architecture_start:html.index("</section>", architecture_start)]

    assert "<h2>Architecture &amp; Evidence</h2>" in architecture
    assert "How to use this view" in architecture
    assert "Treat these static inferences as a guide for exploration, not a runtime trace." in architecture
    assert 'href="#arch-entry-points"' in architecture
    assert 'id="arch-entry-points"' in architecture
    assert 'href="#arch-learning-path"' in architecture
    assert 'href="#framework-relationships"' in architecture


def test_architecture_jump_links_select_their_view_and_scroll_to_target():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to exercise the generated navigation script")

    html = render_knowledge_hub_html(_framework_hub({}))
    jump_links = _section(html, "architecture").split('<div class="section-jump"', 1)[1].split("</div>", 1)[0]
    anchors = re.findall(r'href="#([^"]+)"', jump_links)
    assert anchors
    for anchor in anchors:
        assert f'id="{anchor}"' in html

    script = html.split("<script>", 1)[1].split("</script>", 1)[0]
    harness = """
const vm = require("node:vm");
const { script, anchors } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
function run(initialHash) {
  const sections = ["overview", "architecture", "learning-path", "capabilities-workflows"].map(id => ({
    id, hidden: false, closest: () => sections.find(section => section.id === id)
  }));
  const links = sections.map(section => ({
    hash: "#" + section.id,
    setAttribute(name, value) { this[name] = value; },
    removeAttribute(name) { delete this[name]; }
  }));
  let scrolled = null;
  const targets = Object.fromEntries(anchors.map(id => [id, {
    closest: () => sections[1],
    scrollIntoView: () => { scrolled = id; }
  }]));
  for (const id of ["core-concepts", "workflows"]) {
    targets[id] = {
      closest: () => sections[3],
      scrollIntoView: () => { scrolled = id; }
    };
  }
  const handlers = {};
  const location = {hash: initialHash};
  const document = {
    querySelectorAll(selector) {
      if (selector === "main > section") return sections;
      if (selector === "nav a") return links;
      return [];
    },
    querySelector() { return null; },
    getElementById(id) { return sections.find(section => section.id === id) || targets[id] || null; }
  };
  vm.runInNewContext(script, {document, location, window: {
    addEventListener(name, handler) { handlers[name] = handler; }
  }});
  return {sections, links, location, handlers, getScrolled: () => scrolled};
}
function check(state, selected, scrolled) {
  const visible = state.sections.filter(section => !section.hidden).map(section => section.id);
  if (visible.join() !== selected || state.getScrolled() !== scrolled ||
      state.links.find(link => link["aria-current"] === "page")?.hash !== "#" + selected) {
    throw new Error(JSON.stringify({visible, scrolled: state.getScrolled(), selected}));
  }
}
for (const anchor of anchors) {
  const state = run("#architecture");
  state.location.hash = "#" + anchor;
  state.handlers.hashchange();
  check(state, "architecture", anchor);
  check(run("#" + anchor), "architecture", anchor);
}
check(run("#read-files"), "learning-path", null);
check(run("#core-concepts"), "capabilities-workflows", "core-concepts");
check(run("#capabilities"), "capabilities-workflows", "core-concepts");
check(run("#workflows"), "capabilities-workflows", "workflows");
check(run("#important-findings"), "capabilities-workflows", "workflows");
check(run("#missing"), "overview", null);
"""
    result = subprocess.run(
        [node, "-e", harness],
        input=json.dumps({"script": script, "anchors": anchors}),
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr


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
    assert "<strong>Resolver:</strong> fastapi_resolver" in html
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
    assert "FastAPI" in detected_html and "0 relationships" in detected_html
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
