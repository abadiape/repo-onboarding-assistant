import json
import re
import shutil
import subprocess
import sys
from html import escape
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
from artifacts.redaction import redact_payload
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


def test_critical_module_names_are_qualified_when_paths_collide():
    hub = _framework_hub({})
    hub["critical_modules"] = [
        {
            "name": name, "path": path, "tier": "Supporting", "rationale": "Evidence",
            "domains": [], "business_impact": "Unknown", "recommendation": "Read",
        }
        for name, path in (
            ("Api", "src/app/code/Mirasvit/Indexer/Api"),
            ("Api", "src/app/code/Omnipro/Seo/Api"),
            ("Core", "src/app/code/Mirasvit/Core"),
            ("Core", "src/app/code/Omnipro/Core"),
        )
    ]

    html = render_knowledge_hub_html(hub)
    critical_modules = html.split("<h3>Module candidates</h3>", 1)[1].split("</article>", 1)[0]

    assert "<li>Api (Mirasvit/Indexer/Api)</li>" in critical_modules
    assert "<li>Api (Omnipro/Seo/Api)</li>" in critical_modules
    assert "<li>Core (Mirasvit/Core)</li>" in critical_modules
    assert "<li>Core (Omnipro/Core)</li>" in critical_modules
    assert '<a href="#modules">Module Candidates</a>' in html
    section = _section(html, "modules")
    assert "<h2>Module Candidates</h2>" in section
    assert "No business-domain matches were inferred" in section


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
    hub["artifact_sizes"] = {"summary.md": 1536}

    section = _section(render_knowledge_hub_html(hub), "artifacts")
    assert '<th scope="row"><a href="summary.md">summary.md</a></th>' in section
    assert "<td>Overview of &lt;repository&gt; &amp; setup.</td>" in section
    assert '<th scope="col">Size</th>' in section
    assert '<td title="1536 bytes">1.5 KiB</td>' in section
    assert '<a href="unknown%20%3Cfile%3E.json">unknown &lt;file&gt;.json</a>' in section
    assert "<td>Description unavailable.</td><td>Unavailable</td>" in section

    hub["artifacts"] = []
    assert "No artifacts are available." in _section(render_knowledge_hub_html(hub), "artifacts")


@pytest.mark.parametrize(("size", "warning"), [(25 * 1024 * 1024 - 1, False), (25 * 1024 * 1024, True)])
def test_large_relationship_artifact_warns_at_reference_and_in_explorer(size, warning):
    hub = _framework_hub({})
    hub["artifacts"] = ["repository_knowledge.json"]
    hub["artifact_sizes"] = {"repository_knowledge.json": size}
    item = {
        "source_name": "source", "target_name": "target", "evidence": [],
        "direct_observation": True, "confidence": 0.8,
    }
    hub["symbol_relationships"]["imports"] = {"count": 101, "items": [item] * 101}
    html = render_knowledge_hub_html(hub)
    architecture = _section(html, "architecture")
    explorer = _section(html, "artifacts")
    assert ("opening it in an editor may be slow or fail" in architecture) == warning
    assert ("Large file; may be slow to open." in explorer) == warning
    assert f'title="{size} bytes"' in explorer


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
    assert ('<p><strong>Representative path:</strong></p><ol class="representative-path">'
            '<li><code>main</code></li><li><code>&lt;symbol&gt;</code></li></ol>') in html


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


@pytest.mark.parametrize("has_artifact", [False, True])
def test_execution_path_limit_highlights_full_artifact_when_available(has_artifact):
    hub = _framework_hub({})
    hub["artifacts"] = ["execution_flows.json"] if has_artifact else []
    hub["architecture"]["resolved_execution_flows"] = [{
        "name": f"Path {index}", "entry_point": {"symbol_id": str(index), "type": "Script"},
        "steps": [{"symbol": f"entry{index}", "role": "logic", "file": "app.py"}],
    } for index in range(13)]
    section = _section(render_knowledge_hub_html(hub), "architecture")
    assert "Showing 12 of 13 execution paths." in section
    assert "Path 11" in section and "Path 12" not in section
    assert ('<a href="execution_flows.json"><code>execution_flows.json</code></a>' in section) == has_artifact
    assert ("The full list is not available in this report." in section) != has_artifact


@pytest.mark.parametrize("count", [2, 3, 6, 101])
def test_architectural_layer_components_are_readable_and_bounded(count):
    hub = _framework_hub({})
    hub["artifacts"] = ["architecture_map.json"]
    components = [{
        "id": f"item{index}", "name": f"Component <{index}>",
        "type": "application", "description": "A useful role.",
        "locations": [f"src/<{index}>.py"],
    } for index in range(count)]
    description = " ".join(
        f'{item["name"]}: {item["description"]} Example: {item["locations"][0]}.'
        for item in components
    )
    hub["architecture"]["components"] = components
    hub["architecture"]["layers"] = [{
        "name": "Application Layer", "description": description,
        "components": [item["id"] for item in components],
    }]
    html = render_knowledge_hub_html(hub)
    section = html.split('<div class="block" id="arch-layers">', 1)[1].split(
        '<div class="block" id="arch-components">', 1,
    )[0]
    assert "<strong>Component &lt;0&gt;</strong> — A useful role." in section
    assert "<code>src/&lt;0&gt;.py</code>" in section
    assert section.count("<li>") == min(count, 100)
    if count > 2:
        initial, more = section.split('<details class="layer-more">', 1)
        assert initial.count("<li>") == 2
        assert "Component &lt;1&gt;" in initial
        assert "Component &lt;2&gt;" not in initial
        assert f'<b class="layer-more-label">Show {min(count, 100) - 2} more components</b>' in more
        assert '<b class="layer-less-label">Show less</b></summary>' in more
        assert "Component &lt;2&gt;" in more
        assert more.index("Component &lt;2&gt;") < more.index('class="layer-collapse" hidden>Show less</button>')
    else:
        assert "layer-more" not in section
    if count > 100:
        assert "This report includes 100 of 101 components." in section
        assert '<a href="architecture_map.json"><code>architecture_map.json</code></a>' in section
        assert "Component &lt;100&gt;" not in section


def test_architectural_layer_bottom_control_collapses_its_own_list():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to exercise layer disclosures")
    html = render_knowledge_hub_html(_framework_hub({}))
    script = html.split("<script>", 1)[1].split("</script>", 1)[0]
    harness = """
const vm = require("node:vm");
const script = require("node:fs").readFileSync(0, "utf8");
const details = [0, 1].map(() => {
  const button = {hidden: true, addEventListener(name, callback) { this.click = callback; }};
  const summary = {focus() { this.focused = true; }, scrollIntoView() { this.scrolled = true; }};
  return {open: true, button, summary, querySelector(selector) {
    return selector === ".layer-collapse" ? button : summary;
  }};
});
const document = {
  querySelectorAll(selector) { return selector === ".layer-more" ? details : []; },
  querySelector() { return null; },
  getElementById() { return null; }
};
vm.runInNewContext(script, {document, location: {hash: ""}, window: {addEventListener() {}}});
if (details.some(detail => detail.button.hidden)) throw new Error("collapse button hidden");
details[0].button.click();
if (details[0].open || !details[1].open || !details[0].summary.focused || !details[0].summary.scrolled) {
  throw new Error("incorrect collapse or focus state");
}
"""
    result = subprocess.run([node, "-e", harness], input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_architectural_layer_keeps_non_generated_description():
    hub = _framework_hub({})
    hub["architecture"]["components"] = [{
        "id": "present", "name": "Present", "type": "domain",
        "description": "Different description.", "locations": [],
    }]
    hub["architecture"]["layers"] = [{
        "name": "Layer", "description": "Unique <layer> explanation.",
        "components": ["present"],
    }]
    section = _section(render_knowledge_hub_html(hub), "architecture")
    assert "Unique &lt;layer&gt; explanation." in section


def test_architectural_layer_stays_readable_after_generated_text_redaction():
    hub = _framework_hub({})
    components = [
        {
            "id": "set-password",
            "name": "Set Password",
            "type": "application",
            "description": "Provides the public Set Password functionality.",
            "locations": ["saleor/graphql/account/mutations/set_password.py"],
        },
        {
            "id": "app",
            "name": "App",
            "type": "application",
            "description": "Provides the public App functionality.",
            "locations": ["saleor/graphql/app/dataloaders/app.py"],
        },
    ]
    description = " ".join(
        f'{item["name"]}: {item["description"]}'
        + (f' Example: {item["locations"][0]}.' if item["locations"] else "")
        for item in components
    )
    redacted_description, redactions = redact_payload(description)
    assert redactions == 1
    hub["architecture"]["components"] = components
    hub["architecture"]["layers"] = [{
        "name": "Application Layer",
        "description": redacted_description,
        "components": [item["id"] for item in components],
    }]

    html = render_knowledge_hub_html(hub)
    section = html.split('<div class="block" id="arch-layers">', 1)[1].split(
        '<div class="block" id="arch-components">', 1,
    )[0]
    assert "<li><strong>Set Password</strong> — Provides the public Set Password functionality." in section
    assert "<li><strong>App</strong> — Provides the public App functionality." in section
    assert "<p>Set Password: [REDACTED]" not in section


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
    assert "Expand a relationship type to see its evidence." in section
    assert "Five examples are shown initially; use Show more for additional examples." in section
    card = section.split('<details class="card symbol-relationship-group">', 1)[1].split("</details>", 1)[0]
    assert card.startswith("<summary><h3>Inheritance (7)</h3></summary>")
    assert 'aria-controls="symbol-relationships-2">Show 2 more</button>' in card
    assert "evidence 6" in section
    assert 'data-relationship-index="6" hidden' not in section

    group["items"] = group["items"][:5]
    group["count"] = 5
    section = _section(render_knowledge_hub_html(hub), "architecture")
    assert 'class="relationship-disclosure"' not in section
    assert "Five examples are shown initially; use Show more for additional examples." not in section


def test_symbol_relationships_show_separate_escaped_endpoints_and_evidence():
    hub = _framework_hub({})
    hub["symbol_relationships"]["imports"] = {"count": 2, "items": [
        {"source_name": "app.<source>", "target_name": "unresolved:python:<target>",
         "evidence": [{"path": "src/<app>.py", "line": 7, "detector": "test",
                       "extract": "import <target>"}],
         "direct_observation": True, "confidence": 0.9},
        {"source_name": "app.other", "target_name": "app.target", "evidence": [],
         "direct_observation": False, "confidence": 0.5},
    ]}
    section = _section(render_knowledge_hub_html(hub), "architecture")
    assert '<strong>From:</strong> <code>app.&lt;source&gt;</code>' in section
    assert '<strong>To:</strong> <code>unresolved:python:&lt;target&gt;</code>' in section
    assert '<strong>Evidence:</strong> <code>src/&lt;app&gt;.py:7</code> (test)' in section
    assert '<strong>Source excerpt:</strong> <code>import &lt;target&gt;</code>' in section
    assert "observed syntax, confidence 0.9" in section
    assert "inferred, confidence 0.5" in section and "Evidence unavailable." in section


def test_major_component_locations_are_individually_highlighted():
    hub = _framework_hub({})
    hub["architecture"]["components"] = [{
        "id": "component", "name": "Component", "description": "Description",
        "locations": ["src/<one>.py", "src/two.py", "src/three.py"],
    }, {
        "name": "Components", "description": "UI.", "locations": ["ui/components"],
    }, {
        "name": "Other", "description": "Other.", "locations": [],
    }]
    section = _section(render_knowledge_hub_html(hub), "architecture")
    assert ('<ul class="source-location-list">'
            '<li><code>src/&lt;one&gt;.py</code></li>'
            '<li><code>src/two.py</code></li></ul>') in section
    assert "src/three.py" not in section
    components = section.split("<h3>Components</h3>", 1)[1].split("</article>", 1)[0]
    assert '<p><strong>Example locations:</strong> <code>ui/components</code></p>' in components
    assert "source-location-list" not in components
    other = section.split("<h3>Other</h3>", 1)[1].split("</article>", 1)[0]
    assert "Example locations:" not in other


@pytest.mark.parametrize("count", [100, 101, 1000])
def test_symbol_relationships_limit_inline_evidence_but_preserve_full_data(count):
    hub = _framework_hub({})
    hub["artifacts"] = ["repository_knowledge.json"]
    items = [{
        "source_name": f"source:{index}", "target_name": f"target:{index}",
        "evidence": [{"path": "src/app.py", "line": index, "detector": "test", "extract": "evidence"}],
        "direct_observation": True, "confidence": 0.8,
    } for index in range(count)]
    hub["symbol_relationships"]["imports"] = {"count": count, "items": items}
    section = _section(render_knowledge_hub_html(hub), "architecture")
    assert f"Imports ({count})" in section
    assert section.count("data-relationship-index=") == 100
    assert "Show 95 more" in section and "source:99" in section
    assert "source:100" not in section
    assert (f"This report includes 100 of {count} relationships." in section) == (count > 100)
    assert ('href="repository_knowledge.json"' in section) == (count > 100)
    if count > 100:
        assert 'download>repository_knowledge.json</a> under <code>imports</code>' in section
    assert len(hub["symbol_relationships"]["imports"]["items"]) == count


@pytest.mark.parametrize("artifacts", [[], ["knowledge_hub.json"]])
def test_relationship_limit_uses_available_artifacts_only(artifacts):
    hub = _framework_hub({})
    hub["artifacts"] = artifacts
    item = {
        "source_name": "source", "target_name": "target", "evidence": [],
        "direct_observation": True, "confidence": 0.8,
    }
    hub["symbol_relationships"]["imports"] = {"count": 101, "items": [item] * 101}
    section = _section(render_knowledge_hub_html(hub), "architecture")
    assert ("Complete relationship data is not available in this report." in section) == (not artifacts)
    assert 'href="repository_knowledge.json"' not in section
    assert ('href="knowledge_hub.json" download' in section) == bool(artifacts)


def test_relationship_disclosures_toggle_independently():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to exercise relationship disclosures")
    html = render_knowledge_hub_html(_framework_hub({}))
    script = html.split("<script>", 1)[1].split("</script>", 1)[0]
    harness = """
const vm = require("node:vm");
const script = require("node:fs").readFileSync(0, "utf8");
const lists = [7, 6, 100].map(count => Array.from({length: count}, () => ({hidden: false})));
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
check(lists[2].filter(entry => entry.hidden).length === 95);
check(!buttons[0].hidden);
buttons[2].click();
check(lists[2].every(entry => !entry.hidden));
buttons[2].click();
check(lists[2].filter(entry => entry.hidden).length === 95);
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


def test_representative_flow_cards_hide_only_identity_matching_suffixes():
    def flow(path, ids, title="Args Parsing Flow", purpose="Shared parsing."):
        return {
            "title": title, "purpose": purpose, "representative_path": path,
            "activities": [], "family_size": 1,
            "evidence_paths": [{"steps": [
                {"symbol": symbol, "symbol_id": identity}
                for symbol, identity in zip(path, ids)
            ]}],
        }

    short = flow(["parse_args", "get_params"], ["parse", "params"])
    longer = flow(["make_context", "parse_args", "get_params"], ["context", "parse", "params"])
    different_identity = flow(["parse_args", "get_params"], ["other-parse", "other-params"])
    different_branch = flow(["parse_args", "make_parser"], ["parse", "parser"])
    other_purpose = flow(["parse_args", "get_params"], ["parse", "params"], purpose="Different purpose.")
    hub = _framework_hub({})
    hub["artifacts"] = ["architectural_flows.json"]
    hub["architecture"]["architectural_flows"] = [
        short, different_identity, longer, different_branch, other_purpose,
    ]

    html = render_knowledge_hub_html(hub)
    section = _section(html, "capabilities-workflows")
    assert section.count("<h4>Args Parsing Flow</h4>") == 4
    assert "make_context" in section and "make_parser" in section
    assert "Different purpose." in section
    architecture = _section(html, "architecture")
    assert architecture.count("<h3>Args Parsing Flow</h3>") == 4
    assert '<a href="architectural_flows.json"><code>architectural_flows.json</code></a>' in architecture


def test_architectural_flows_preserve_different_evidence_summaries():
    def flow(path, ids, activities, family_size):
        return {
            "title": "Flow", "purpose": "Shared parsing.", "representative_path": path,
            "activities": activities, "family_size": family_size,
            "evidence_paths": [{"steps": [
                {"symbol": symbol, "symbol_id": identity}
                for symbol, identity in zip(path, ids)
            ]}],
        }

    hub = _framework_hub({})
    hub["architecture"]["architectural_flows"] = [
        flow(["context", "parse"], ["context", "parse"], ["Parse"], 2),
        flow(["parse"], ["parse"], ["Parse"], 1),
        flow(["parse"], ["parse"], ["Other"], 2),
        flow(["parse"], ["parse"], ["Parse"], 2),
    ]
    html = render_knowledge_hub_html(hub)
    architecture = _section(html, "architecture")
    assert architecture.count("<h3>Flow</h3>") == 3
    assert "<strong>Evidence:</strong> 1 execution paths" in architecture
    assert "<strong>Activities:</strong> Other" in architecture
    assert "Similar summaries are omitted" in architecture
    assert "architectural_flows.json</code></a>" not in architecture


def test_representative_flow_cards_keep_unverified_identities_and_fill_limit():
    def flow(title, path, evidence):
        return {
            "title": title, "purpose": "Shared parsing.", "representative_path": path,
            "activities": [], "family_size": 1, "evidence_paths": evidence,
        }

    def evidence(*ids):
        return {"steps": [
            {"symbol": symbol, "symbol_id": identity}
            for symbol, identity in zip(["context", "parse"], ids)
        ]}

    base = flow("Parsing", ["context", "parse"], [evidence("ctx", "parse")])
    hub = _framework_hub({})
    hub["architecture"]["architectural_flows"] = [
        base, base.copy(), base.copy(), base.copy(), base.copy(),
        flow("Unverified", ["context", "parse"], [evidence("ctx", None)]),
        flow("Distinct", ["other"], [{"steps": [{"symbol": "other", "symbol_id": "other"}]}]),
    ]
    section = _section(render_knowledge_hub_html(hub), "capabilities-workflows")
    assert section.count("<h4>Parsing</h4>") == 1
    assert "<h4>Unverified</h4>" in section
    assert "<h4>Distinct</h4>" in section

    hub["architecture"]["architectural_flows"] = [
        base,
        flow("Parsing", ["context", "parse"], [evidence("ctx", "parse"), evidence("ctx", "different")]),
        flow("Parsing", ["context", "parse"], [evidence("ctx", None)]),
    ]
    section = _section(render_knowledge_hub_html(hub), "capabilities-workflows")
    assert section.count("<h4>Parsing</h4>") == 3


def test_findings_render_in_order_and_escape_evidence():
    hub = _framework_hub({})
    hub["architecture"]["architectural_findings"] = [{
        "title": "<Finding>", "description": "Explains <analysis>.", "confidence": 0.75,
        "evidence_sources": [{"type": "module", "name": "<scan.py>"}],
        "related_capabilities": ["<Capability>"], "related_workflows": ["Workflow"],
    }]
    hub["architecture"]["architectural_capabilities"] = [{
        "name": "Capability", "description": "Description", "confidence": 0.8,
    }]
    hub["architecture"]["domain_workflows"] = [{
        "name": "Workflow", "description": "Description", "confidence": 0.8,
    }]
    hub["architecture"]["architectural_flows"] = [{
        "title": "Flow", "purpose": "Description", "activities": [],
        "family_size": 1, "representative_path": [],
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
    hub["onboarding_experience"]["core_concepts"] = [{
        "name": "Concept", "explanation": "Useful concept.", "importance": "",
    }]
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
    assert 'hash === "important-findings" ? (document.getElementById("workflow-findings")' in html


def test_business_domain_starting_points_use_evidence_and_hide_empty_guidance():
    hub = _framework_hub({})
    base = {"description": "Description", "rationale": "Reason", "business_impact": "High",
            "starting_module": None, "learning_order": []}
    hub["business_domains"] = [
        {**base, "name": "Payments", "source_locations": ["shop/payment/<models>.py", "shop/payment/service.py"]},
        {**base, "name": "Loyalty", "source_locations": []},
        {**base, "name": "Catalog", "starting_module": "Catalog", "learning_order": ["Catalog", "Products"]},
    ]
    section = _section(render_knowledge_hub_html(hub), "business")
    payments = section.split("<h3>Payments</h3>", 1)[1].split("</article>", 1)[0]
    loyalty = section.split("<h3>Loyalty</h3>", 1)[1].split("</article>", 1)[0]
    catalog = section.split("<h3>Catalog</h3>", 1)[1].split("</article>", 1)[0]
    assert "shop/payment/&lt;models&gt;.py" in payments and "matched by path name" in payments
    assert "shop/payment/service.py" in payments and "Learning order:" not in payments
    assert "Start with:" not in loyalty and "Learning order:" not in loyalty
    assert "<strong>Start with:</strong> Catalog" in catalog
    assert "<strong>Learning order:</strong> Catalog, Products" in catalog


def test_related_source_files_are_separate_escaped_list_items_in_both_views():
    hub = _framework_hub({})
    base = {"description": "Description", "rationale": "Reason", "business_impact": "High",
            "starting_module": None, "learning_order": []}
    hub["business_domains"] = [
        {**base, "name": "Shipping", "source_locations": [
            "shipping/start.py", "shipping/<first>.py", "shipping/second.py",
        ]},
        {**base, "name": "Payments", "source_locations": ["payment/start.py", "payment/only.py"]},
        {**base, "name": "Loyalty", "source_locations": []},
    ]
    html = render_knowledge_hub_html(hub)
    for section_id in ("overview", "business"):
        section = _section(html, section_id)
        shipping = section.split("<h3>Shipping</h3>", 1)[1].split("</article>", 1)[0]
        assert '<strong>Related source files:</strong>' in shipping
        assert ('<ul class="source-location-list">'
                '<li><code>shipping/&lt;first&gt;.py</code></li>'
                '<li><code>shipping/second.py</code></li></ul>') in shipping
        payments = section.split("<h3>Payments</h3>", 1)[1].split("</article>", 1)[0]
        assert '<ul class="source-location-list"><li><code>payment/only.py</code></li></ul>' in payments
        loyalty = section.split("<h3>Loyalty</h3>", 1)[1].split("</article>", 1)[0]
        assert "Related source files:" not in loyalty


def test_business_workflow_modules_are_shown_only_when_inferred_in_both_views():
    hub = _framework_hub({})
    hub["workflows"] = [
        {"name": "Without modules", "purpose": "Explore.", "domains": ["Orders"], "modules": []},
        {"name": "With modules", "purpose": "Explore.", "domains": ["Payments"], "modules": ["<Payments>"]},
    ]
    html = render_knowledge_hub_html(hub)
    for section_id in ("overview", "business"):
        section = _section(html, section_id)
        without_modules = section.split("<h3>Without modules</h3>", 1)[1].split("</article>", 1)[0]
        with_modules = section.split("<h3>With modules</h3>", 1)[1].split("</article>", 1)[0]
        assert "<strong>Modules:</strong>" not in without_modules
        assert "<strong>Associated domains:</strong> Orders" in without_modules
        assert "<strong>Modules:</strong> &lt;Payments&gt;" in with_modules


@pytest.mark.parametrize(
    "business_workflow,architectural_workflow,technical",
    [(True, False, False), (True, True, False), (False, False, False),
     (True, False, True), (False, False, True)],
)
def test_business_workflow_leads_are_linked_only_when_the_business_view_exists(
    business_workflow, architectural_workflow, technical,
):
    hub = _framework_hub({})
    hub["repository_archetype"] = {
        "archetype": "library" if technical else "business_application",
        "confidence": 0.8, "evidence": [],
    }
    hub["workflows"] = (
        [{"name": "<Business lead>", "purpose": "Explore.", "domains": [], "modules": []}]
        if business_workflow else []
    )
    hub["onboarding_experience"]["core_concepts"] = []
    hub["onboarding_experience"]["important_findings"] = []
    hub["architecture"]["architectural_capabilities"] = []
    hub["architecture"]["entry_points"] = []
    hub["architecture"]["architectural_flows"] = []
    hub["architecture"]["domain_workflows"] = (
        [{"name": "Evidence workflow", "description": "Evidence.", "confidence": 0.8}]
        if architectural_workflow else []
    )

    html = render_knowledge_hub_html(hub)
    section = _section(html, "capabilities-workflows")
    linked = business_workflow and not technical
    assert ('href="#business-workflows"' in section) == linked
    assert ('id="business-workflows"' in html) == linked
    assert ('href="#arch-workflows"' in section) == architectural_workflow
    assert ("No capability or workflow evidence was inferred." in section) == (
        not linked and not architectural_workflow
    )
    if linked:
        assert "heuristic associations" in section
        assert "not verified execution sequences" in section
        assert "&lt;Business lead&gt;" not in section
        assert "&lt;Business lead&gt;" in _section(html, "business")


def test_workflows_retains_findings_when_no_workflows_are_available():
    hub = _framework_hub({})
    hub["onboarding_experience"]["important_findings"] = [
        {"title": "Finding only", "explanation": "Useful observation."},
    ]
    html = render_knowledge_hub_html(hub)
    section = _section(html, "capabilities-workflows")
    assert "No workflows were inferred." not in section
    assert '<h3>Workflows</h3>' not in section
    assert 'href="#workflows"' not in section
    assert 'id="workflow-findings"' in section
    assert "Finding only" in section and "Useful observation." in section
    assert 'href="#arch-workflows"' not in section


@pytest.mark.parametrize("missing", [False, True])
def test_learning_path_hides_empty_ignore_for_now(missing):
    hub = _framework_hub({})
    if missing:
        hub["onboarding_experience"].pop("ignore_for_now", None)
    else:
        hub["onboarding_experience"]["ignore_for_now"] = []

    section = _section(render_knowledge_hub_html(hub), "learning-path")
    assert "Ignore For Now" not in section
    assert "No specific areas identified to defer." not in section


def test_observed_route_declarations_escape_content_and_handle_partial_routes():
    hub = _framework_hub({})
    hub["architecture"]["entry_points"] = [
        {"type": "FastAPI Route", "route": "/<users>", "http_methods": ["GET"],
         "symbol": "main.<list>", "file": "main.py"},
        {"type": "Flask Route", "symbol": "main.partial", "file": "main.py"},
        {"type": "CLI Command", "symbol": "main.cli", "file": "main.py"},
    ]
    hub["architecture"]["architectural_flows"] = [{
        "title": "Flow", "purpose": "Trace.", "activities": [], "family_size": 1,
        "representative_path": ["main.<handler>", "app.User"],
    }]
    section = _section(render_knowledge_hub_html(hub), "capabilities-workflows")
    assert "GET /&lt;users&gt;" in section and "main.&lt;list&gt;" in section
    assert "Method not inferred Path not inferred" in section
    assert "main.cli" not in section
    assert 'id="core-concepts"' not in section and 'href="#core-concepts"' not in section
    assert 'id="workflows"' not in section and 'href="#workflows"' not in section
    assert 'href="#arch-entry-points"' in section
    assert 'href="#arch-architectural-flows"' in section
    assert '<li><code>main.&lt;handler&gt;</code></li><li><code>app.User</code></li>' in section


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
    assert "No core concepts were inferred." not in section
    assert "Capability only" in section and "Still available." in section
    assert 'id="core-concepts"' in section and 'href="#core-concepts"' in section


@pytest.mark.parametrize("has_capability,has_workflow", [(False, False), (False, True), (True, False)])
def test_empty_capability_and_workflow_sections_and_jump_links_are_hidden(has_capability, has_workflow):
    hub = _framework_hub({})
    hub["onboarding_experience"]["core_concepts"] = (
        [{"name": "Concept", "explanation": "Evidence.", "importance": ""}]
        if has_capability else []
    )
    hub["architecture"]["architectural_capabilities"] = []
    hub["architecture"]["domain_workflows"] = (
        [{"name": "Workflow", "description": "Evidence.", "confidence": 0.8}]
        if has_workflow else []
    )
    hub["onboarding_experience"]["important_findings"] = []
    hub["architecture"]["entry_points"] = []
    hub["architecture"]["architectural_flows"] = []

    section = _section(render_knowledge_hub_html(hub), "capabilities-workflows")
    assert ('id="core-concepts"' in section) == has_capability
    assert ('href="#core-concepts"' in section) == has_capability
    assert ('id="workflows"' in section) == has_workflow
    assert ('href="#workflows"' in section) == has_workflow
    assert "No core concepts were inferred." not in section
    assert "No workflows were inferred." not in section
    assert ('class="section-jump"' in section) == (has_capability or has_workflow)
    if not has_capability and not has_workflow:
        assert "No capability or workflow evidence was inferred." in section


def test_human_onboarding_sections_escape_content_without_ranking_metadata():
    hub = _framework_hub({})
    experience = hub["onboarding_experience"]
    experience["core_concepts"] = [{"name": "Concept", "explanation": "Evidence", "importance": ""}]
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
    assert "No specific files identified." not in learning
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


def test_repository_guide_deduplicates_document_topics_and_escapes_routes():
    hub = _framework_hub({})
    hub["repository_archetype"] = {"archetype": "unknown", "confidence": 0, "evidence": []}
    hub["technical_topics"] = [
        {"title": "First", "evidence": ["README.md:4", "src/a.py"]},
        {"title": "Second", "evidence": ["README.md:9", "src/b.py"]},
        {"title": "Third", "evidence": ["README.md:20"]},
    ]
    hub["architecture"]["entry_points"] = [{
        "type": "FastAPI Route", "route": "/<user>", "http_methods": ["GET"],
        "symbol": "main.<handler>", "file": "main.py",
    }]
    guide = _section(render_knowledge_hub_html(hub), "overview")
    assert "README.md:4" in guide and "README.md:9" not in guide
    assert "Third" not in guide and "src/a.py" in guide and "src/b.py" in guide
    assert "GET /&lt;user&gt;" in guide and "main.&lt;handler&gt;" in guide
    assert "Static route declarations:</strong> 1 in main.py" in guide
    assert "Inferred archetype: Unknown" not in guide


def test_repository_guide_separates_inferred_archetype_label_and_value():
    hub = _framework_hub({})
    hub["repository_archetype"] = {
        "archetype": "business_application", "confidence": 0.8, "evidence": [],
    }

    guide = _section(render_knowledge_hub_html(hub), "overview")

    assert (
        '<h3>Inferred archetype:</h3>'
        '<p class="archetype-result"><strong>Business Application</strong></p>'
    ) in guide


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
    hub["architecture"]["entry_points"] = [{
        "type": "Script", "symbol": "main", "file": "main.py",
    }]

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


@pytest.mark.parametrize(("route", "readable"), [
    (r"^plugins/(?P<plugin_id>[.0-9A-Za-z_\-]+)/", "plugins/{plugin_id}/"),
    (r"^thumbnail/(?P<id>[\w-]+)/(?P<size>\d+)/(?:(?P<format>[a-zA-Z]+)/)?",
     "thumbnail/{id}/{size}/[{format}/]"),
    (r"^\.well-known/jwks.json$", ".well-known/jwks{any character}json"),
    (r"^\^v1\.0/file.$", "^v1.0/file{any character}"),
    (r"^search/<script>&$", "search/<script>&"),
])
def test_django_regex_entry_points_show_readable_patterns_and_exact_original(route, readable):
    hub = _framework_hub({})
    hub["architecture"]["entry_points"] = [{
        "type": "Django View", "symbol": "app.view", "file": "app/views.py",
        "route": route, "route_syntax": "regex",
    }]
    section = _section(render_knowledge_hub_html(hub), "architecture")
    assert f"<strong>Route pattern:</strong> <code>{escape(readable)}</code>" in section
    assert "Simplified declaration; matching constraints and parent prefixes are not shown." in section
    assert "<summary>Original regular expression</summary>" in section
    assert escape(route) in section


@pytest.mark.parametrize("route", [r"^(foo|bar)/$", r"^(?P<name>(foo|bar))/$"])
def test_complex_and_literal_django_routes_preserve_original_meaning(route):
    hub = _framework_hub({})
    hub["architecture"]["entry_points"] = [
        {"type": "Django View", "symbol": "app.complex", "file": "app/views.py",
         "route": route, "route_syntax": "regex"},
        {"type": "Django View", "symbol": "app.literal", "file": "app/views.py",
         "route": "^literal/$", "route_syntax": "path"},
    ]
    section = _section(render_knowledge_hub_html(hub), "architecture")
    escaped_route = escape(route)
    assert f"<strong>Route regular expression:</strong> <code>{escaped_route}</code>" in section
    assert "<strong>Route:</strong> <code>^literal/$</code>" in section
    assert "<strong>Route pattern:</strong>" not in section


def test_legacy_django_regex_declaration_uses_evidence_without_guessing_aliases():
    hub = _framework_hub({})
    hub["architecture"]["entry_points"] = [
        {"type": "Django View", "symbol": "app.direct", "file": "app/views.py",
         "route": r"^items/$", "evidence": "re_path(r'^items/$', view)"},
        {"type": "Django View", "symbol": "app.alias", "file": "app/views.py",
         "route": r"^items/$", "evidence": "regex_route(r'^items/$', view)"},
    ]
    section = _section(render_knowledge_hub_html(hub), "architecture")
    assert "<strong>Route pattern:</strong> <code>items/</code>" in section
    assert "<strong>Route:</strong> <code>^items/$</code>" in section


@pytest.mark.parametrize("has_artifact", [False, True])
def test_major_components_explains_architecture_map_location(has_artifact):
    hub = _framework_hub({})
    hub["artifacts"] = ["architecture_map.json"] if has_artifact else []
    hub["architecture"]["components"] = [
        {"id": f"component-{index}", "name": f"Component {index}", "description": "Description", "locations": []}
        for index in range(13)
    ]
    section = _section(render_knowledge_hub_html(hub), "architecture")
    assert "Showing 12 of 13 components." in section
    assert ('<a href="architecture_map.json"><code>architecture_map.json</code></a>' in section) == has_artifact
    assert ("complete architecture map is not available" in section) != has_artifact


@pytest.mark.parametrize(("size", "warning"), [
    (None, False),
    (5 * 1024 * 1024, False),
    (25 * 1024 * 1024 - 1, False),
    (25 * 1024 * 1024, True),
])
def test_major_components_warns_only_for_large_architecture_map(size, warning):
    hub = _framework_hub({})
    hub["artifacts"] = ["architecture_map.json"]
    hub["artifact_sizes"] = {"architecture_map.json": size} if size is not None else {}
    hub["architecture"]["components"] = [
        {"id": f"component-{index}", "name": f"Component {index}", "description": "Description", "locations": []}
        for index in range(13)
    ]
    section = _section(render_knowledge_hub_html(hub), "architecture")
    components = section.split('<div class="block" id="arch-components">', 1)[1]
    assert "Showing 12 of 13 components." in components
    assert ("Large file (25.0 MiB): opening it in an editor may be slow or fail" in components) == warning


@pytest.mark.parametrize("missing", [False, True])
def test_architecture_hides_empty_evidence_sections_and_jump_links(missing):
    hub = _framework_hub({})
    architecture = hub["architecture"]
    fields = {
        "entry_points": [], "architectural_findings": [], "architectural_capabilities": [],
        "domain_workflows": [], "architectural_flows": [], "critical_components": [],
        "architectural_hotspots": [{"kind": "architectural_component"}],
        "resolved_execution_flows": [], "suggested_learning_path": [],
        "dependency_overview": {
            "frameworks": [], "data_stores": [], "external_dependencies": [],
            "component_count": 0, "relationship_count": 0,
            "resolved_call_count": 0, "total_call_count": 0, "note": "Static evidence.",
        },
    }
    for key, value in fields.items():
        if missing:
            architecture.pop(key, None)
        else:
            architecture[key] = value
    html = render_knowledge_hub_html(hub)
    section = _section(html, "architecture")
    for anchor in (
        "arch-entry-points", "arch-findings", "arch-capabilities", "arch-workflows",
        "arch-architectural-flows", "arch-critical-components", "arch-hotspots",
        "arch-execution-flows", "arch-dependencies", "arch-learning-path",
    ):
        assert f'id="{anchor}"' not in section
        assert f'href="#{anchor}"' not in section


def test_architecture_keeps_populated_evidence_and_jump_links():
    hub = _framework_hub({})
    architecture = hub["architecture"]
    architecture.update({
        "entry_points": [{"type": "Script", "symbol": "main", "file": "main.py"}],
        "architectural_findings": [{"title": "Finding", "description": "Evidence", "confidence": 0.8}],
        "architectural_capabilities": [{"name": "Capability", "description": "Evidence", "confidence": 0.8}],
        "domain_workflows": [{"name": "Workflow", "description": "Evidence", "confidence": 0.8}],
        "architectural_flows": [{"title": "Flow", "purpose": "Evidence", "activities": [],
                                 "family_size": 1, "representative_path": []}],
        "critical_components": [{"symbol": "component", "reason": "Evidence"}],
        "architectural_hotspots": [{"kind": "symbol", "symbol": "hotspot", "reason": "Evidence"}],
        "resolved_execution_flows": [{"name": "Path", "steps": [], "entry_point": {}}],
        "dependency_overview": {"total_call_count": 1},
        "suggested_learning_path": [{"title": "Learn", "detail": "Evidence"}],
    })
    section = _section(render_knowledge_hub_html(hub), "architecture")
    for anchor in (
        "arch-entry-points", "arch-findings", "arch-capabilities", "arch-workflows",
        "arch-architectural-flows", "arch-critical-components", "arch-hotspots",
        "arch-execution-flows", "arch-dependencies", "arch-learning-path",
    ):
        assert f'id="{anchor}"' in section
        assert f'href="#{anchor}"' in section


def test_architecture_observation_entry_points_are_separate_and_escaped():
    paths = ["manage.py", "path/with,comma.py", "src/<entry>.py", "extra.py"]
    model = RepositoryModel(repository_name="example")
    architecture = ArchitectureModel(
        system_name="example", system_type="application", description="",
        entry_points=paths,
    )
    hub = build_knowledge_hub(
        model, architecture, DomainDiscovery(), BusinessInsights(),
        BusinessNarrative(system_name="example", system_purpose="Example"), [],
    )
    observations = hub["architecture"]["observations"]
    assert "Potential entry points: " + ", ".join(paths[:3]) + "." in observations
    assert hub["architecture"]["observation_entry_points"] == paths[:3]
    hub["architecture"]["observations"].append("Other <evidence>.")

    html = render_knowledge_hub_html(hub)
    section = _section(html, "architecture")
    evidence = section.split('<div class="block" id="arch-observations">', 1)[1].split("</div>", 1)[0]

    assert (
        '<li>Potential entry points:<ul class="source-location-list">'
        '<li><code>manage.py</code></li>'
        '<li><code>path/with,comma.py</code></li>'
        '<li><code>src/&lt;entry&gt;.py</code></li></ul></li>'
    ) in evidence
    assert "<li>Other &lt;evidence&gt;.</li>" in evidence
    assert "extra.py" not in evidence
    assert ".source-location-list li:nth-child(even)" in html
    assert ".source-location-list li:nth-child(odd)" in html


def test_architecture_observations_preserve_legacy_text_without_structured_paths():
    hub = _framework_hub({})
    hub["architecture"]["observations"] = ["Potential entry points: a.py, b.py."]
    hub["architecture"].pop("observation_entry_points", None)

    section = _section(render_knowledge_hub_html(hub), "architecture")

    assert "<li>Potential entry points: a.py, b.py.</li>" in section


def test_architecture_learning_path_uses_alternating_rows_for_detail_items():
    hub = _framework_hub({})
    hub["architecture"]["suggested_learning_path"] = [
        {"title": "Start <here>", "detail": "Read `a` (path,one.py), `b` (path.py).",
         "detail_prefix": "Read", "detail_items": ["`a` (path,one.py)", "`b` (<path>.py)"],
         "detail_suffix": "."},
        {"title": "Explore", "detail": "Follow `c`, `d` into dependencies.",
         "detail_prefix": "Follow", "detail_items": ["`c`", "`d`"],
         "detail_suffix": " into dependencies."},
        {"title": "Single", "detail": "Read `single.py`."},
    ]

    html = render_knowledge_hub_html(hub)
    architecture = _section(html, "architecture")
    learning = architecture.split('<div class="block" id="arch-learning-path">', 1)[1].split("</div>", 1)[0]

    assert (
        '<ol><li><strong>Start &lt;here&gt;</strong> — Read:'
        '<ul class="source-location-list"><li><code>a</code> (path,one.py)</li>'
        '<li><code>b</code> (&lt;path&gt;.py)</li></ul></li>'
        '<li><strong>Explore</strong> — Follow:'
        '<ul class="source-location-list"><li><code>c</code></li>'
        '<li><code>d</code></li></ul>into dependencies.</li>'
        '<li><strong>Single</strong> — Read `single.py`.</li></ol>'
    ) in learning
    assert ".source-location-list li:nth-child(odd):not(:only-child)" in html
    assert ".source-location-list li:nth-child(even)" in html


def test_architecture_jump_links_select_their_view_and_scroll_to_target():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to exercise the generated navigation script")

    hub = _framework_hub({})
    hub["repository_archetype"] = {
        "archetype": "business_application", "confidence": 0.8, "evidence": [],
    }
    hub["workflows"] = [{"name": "Lead", "purpose": "Explore.", "domains": [], "modules": []}]
    html = render_knowledge_hub_html(hub)
    assert 'id="business-workflows"' in _section(html, "business")
    jump_links = _section(html, "architecture").split('<div class="section-jump"', 1)[1].split("</div>", 1)[0]
    anchors = re.findall(r'href="#([^"]+)"', jump_links)
    assert anchors
    for anchor in anchors:
        assert f'id="{anchor}"' in html

    script = html.split("<script>", 1)[1].split("</script>", 1)[0]
    harness = """
const vm = require("node:vm");
const { script, anchors } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
function run(initialHash, hasFindings = false) {
  const sections = ["overview", "architecture", "learning-path", "capabilities-workflows", "business"].map(id => ({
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
  targets["business-workflows"] = {
    closest: () => sections[4],
    scrollIntoView: () => { scrolled = "business-workflows"; }
  };
  if (hasFindings) {
    targets["workflow-findings"] = {
      closest: () => sections[3],
      scrollIntoView: () => { scrolled = "workflow-findings"; }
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
check(run("#business-workflows"), "business", "business-workflows");
check(run("#important-findings"), "capabilities-workflows", "workflows");
check(run("#important-findings", true), "capabilities-workflows", "workflow-findings");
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
    section = _section(html, "framework-relationships")
    assert "How to explore" in section
    assert "<strong>Show more</strong>" not in section


def test_framework_groups_expand_semantically_and_keep_all_entries_in_html():
    hub = _framework_hub({
        "fastapi": {"DECLARES_ROUTE": 6, "HANDLES_ROUTE": 12},
    })
    html = render_knowledge_hub_html(hub)
    assert 'type="button" class="relationship-disclosure" hidden aria-expanded="false" aria-controls="framework-relationships-0-0">Show 1 more</button>' in html
    assert 'aria-controls="framework-relationships-0-1">Show 7 more</button>' in html
    assert html.count('class="relationship-disclosure"') == 2
    assert "Use <strong>Show more</strong> to reveal additional examples within a relationship type." in _section(html, "framework-relationships")
    assert html.count('data-relationship-index=') == 18
    assert 'data-relationship-index="5" hidden' not in html
    assert "fetch(" not in html
    assert 'button.setAttribute("aria-expanded", String(!expanded));' in html
    assert 'hiddenEntries.forEach(entry => { entry.hidden = expanded; });' in html
    assert 'button.textContent = expanded' in html


def test_framework_relationships_limit_each_type_and_link_complete_data():
    hub = _framework_hub({"pytest": {"USES_FIXTURE": 101, "PARAMETRIZES_TEST": 2}})
    hub["artifacts"] = ["repository_knowledge.json"]
    hub["artifact_sizes"] = {"repository_knowledge.json": 30 * 1024 * 1024}
    section = _section(render_knowledge_hub_html(hub), "framework-relationships")
    assert "Fixture uses (101)" in section
    assert "Parameterized tests (2)" in section
    assert section.count("data-relationship-index=") == 102
    assert "Show 95 more" in section
    assert "This report includes 100 of 101 relationships." in section
    assert 'href="repository_knowledge.json"' in section
    assert "Large file (30.0 MiB): opening it in an editor may be slow or fail" in section
    assert "<code>framework_relationships_by_type.USES_FIXTURE</code>" in section
    assert len(hub["framework_relationships"]["frameworks"]["pytest"]["items"]) == 103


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
    assert "How to explore" not in _section(empty_html, "framework-relationships")

    detected_without_relationships = _framework_hub({"fastapi": {}})
    detected_html = render_knowledge_hub_html(detected_without_relationships)
    assert "FastAPI" in detected_html and "0 relationships" in detected_html
    assert "no supported declarations were found" in detected_html
    assert 'class="relationship-disclosure"' not in detected_html
    assert "How to explore" not in _section(detected_html, "framework-relationships")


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
