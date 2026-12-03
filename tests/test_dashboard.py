import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyzers.architecture_analyzer import render_execution_flow_mermaid
from analyzers.onboarding_analyzer import OnboardingInsights
from artifacts.dashboard import render_dashboard_html
from models.architecture_model import (
    ArchitectureComponent,
    ArchitectureModel,
    ArchitectureRelationship,
)
from models.models import Dependency, RepositoryModel
from models.repository_relevance import RepositoryArea, RepositoryRelevance
from models.symbols import Evidence, Relationship, Symbol


def test_dashboard_renders_mermaid_and_preserves_escaped_source():
    model = RepositoryModel(repository_name='<script>alert("x")</script>')
    insights = OnboardingInsights(
        summary="<unsafe overview>",
        learning_path=[],
    )

    dashboard = render_dashboard_html(
        model,
        insights,
        "# Summary\n\n**Important** `<script>unsafe</script>`",
        {"architecture_overview.mmd": 'flowchart TD\n  A["<unsafe>"]\n'},
    )

    assert '<script>alert("x")</script>' not in dashboard
    assert "<script>unsafe</script>" not in dashboard
    assert "&lt;script&gt;unsafe&lt;/script&gt;" in dashboard
    assert "<strong>Important</strong>" in dashboard
    assert "<code>&lt;script&gt;unsafe&lt;/script&gt;</code>" in dashboard
    assert "&lt;unsafe&gt;" in dashboard
    assert 'class="mermaid"' in dashboard
    assert "mermaid.run" in dashboard
    assert "View Source" in dashboard
    assert "Copy Mermaid" in dashboard
    assert "mermaid@11.17.2" in dashboard
    assert "<link rel=" not in dashboard
    assert 'id="learning-path"' not in dashboard


def test_dashboard_formats_overview_learning_path_and_summary_evidence():
    insights = OnboardingInsights(
        summary="Explore `repo-name`.",
        learning_path=[{
            "step": "1", "title": "Inspect the entry point",
            "detail": "Read `src/main.py` before tracing a call.",
        }],
    )
    dashboard = render_dashboard_html(
        RepositoryModel(repository_name="example"),
        insights,
        "## Main Components\n\n- **Worker** — Processes jobs. Evidence: `src/worker.py:1`.",
        {},
    )

    assert "<p class=\"overview\">Explore <code>repo-name</code>.</p>" in dashboard
    assert "Read <code>src/main.py</code> before tracing a call." in dashboard
    assert '<details class="summary-evidence"><summary>Supporting evidence</summary>' in dashboard
    assert "<code>src/worker.py:1</code>" in dashboard


def test_dashboard_shows_magento_association_fallback():
    architecture = ArchitectureModel(
        system_name="shop", system_type="application", description="", frameworks=["Magento"],
        components=[ArchitectureComponent("a", "Observers", "extension", ""),
                    ArchitectureComponent("b", "Models", "domain", "")],
        relationships=[ArchitectureRelationship("a", "b", "imports", "")],
    )
    diagram = render_execution_flow_mermaid(architecture)
    dashboard = render_dashboard_html(
        RepositoryModel(repository_name="shop"), OnboardingInsights(summary=""),
        "", {"execution_flow.mmd": diagram}, architecture,
    )
    assert "Associations only - not a verified execution sequence or runtime calls" in dashboard
    assert "a --&gt;|imports| b" in dashboard


def test_dashboard_qualifies_framework_evidence_scope():
    model = RepositoryModel(
        repository_name="example",
        relationships=[
            Relationship("source", "target", "DECLARES_ROUTE", 1.0, True,
                         [Evidence("tests/fixtures/app.py", 1, 0, "route", "test")],
                         {"framework": "fastapi"}),
        ],
        framework_resolution={"frameworks": {"fastapi": {"relationship_count": 1}}},
    )
    dashboard = render_dashboard_html(model, OnboardingInsights(summary=""), "", {})
    assert "Evidence scope: Test fixtures only" in dashboard
    assert "tests/fixtures/app.py:1" in dashboard


def test_dashboard_framework_relationships_use_readable_labels_and_keep_details():
    model = RepositoryModel(
        repository_name="example",
        relationships=[
            Relationship(
                "source", "target", "DECLARES_ROUTE", 0.9, True,
                [Evidence("tests/fixtures/app.py", 4, 2, "@app.get('/items')", "fastapi_resolver")],
                {
                    "framework": "fastapi",
                    "route": "/items",
                    "http_methods": ["GET"],
                    "resolver_id": "fastapi_resolver",
                    "resolution_status": "resolved",
                },
            ),
        ],
        framework_resolution={
            "frameworks": {
                "fastapi": {
                    "relationship_count": 1,
                    "detection_signals": ["imports"],
                    "unresolved_count": 0,
                    "ambiguous_count": 0,
                    "partial_count": 0,
                },
            },
        },
    )

    dashboard = render_dashboard_html(model, OnboardingInsights(summary=""), "", {})

    assert "<strong>FastAPI</strong>" in dashboard
    assert "Route declaration" in dashboard
    assert "<code>GET /items</code>" in dashboard
    assert "Source, resolution, and declaration details" in dashboard
    assert "source</code>" in dashboard and "target</code>" in dashboard
    assert "tests/fixtures/app.py:4" in dashboard
    assert "confidence 90% (heuristic)" in dashboard


def test_dashboard_hides_empty_sections_and_navigation():
    dashboard = render_dashboard_html(
        RepositoryModel(repository_name="empty"), OnboardingInsights(summary=""),
        "  \n", {"empty.mmd": " \n"}, ArchitectureModel("empty", "application", ""),
    )
    for anchor in (
        "overview", "summary", "components", "diagrams", "learning-path", "languages",
        "frameworks", "framework-relationships", "dependencies", "call-graph",
    ):
        assert f'id="{anchor}"' not in dashboard
        assert f'href="#{anchor}"' not in dashboard
    assert '<nav aria-label="Dashboard sections">' not in dashboard
    assert "No project-specific module boundaries were inferred." not in dashboard


def test_dashboard_shows_populated_sections_and_matching_navigation():
    model = RepositoryModel(
        repository_name="example", languages=["Python"], frameworks=["FastAPI"],
        locked_dependencies=[Dependency("example", "1.0", "lockfile")],
        framework_resolution={"frameworks": {"fastapi": {
            "relationship_count": 0, "detection_signals": ["import fastapi"],
        }}},
    )
    architecture = ArchitectureModel(
        "example", "application", "",
        repository_relevance=RepositoryRelevance(areas=[
            RepositoryArea("<Module>", "app/<module>", "module"),
        ]),
    )
    dashboard = render_dashboard_html(
        model, OnboardingInsights(summary="Overview", learning_path=[
            {"step": "1", "title": "Learn", "detail": "Read code."},
        ]),
        "# Summary", {"flow.mmd": "flowchart TD\n  A --> B"}, architecture,
    )
    for anchor in (
        "overview", "summary", "components", "diagrams", "learning-path", "languages",
        "frameworks", "framework-relationships", "dependencies",
    ):
        assert f'id="{anchor}"' in dashboard
        assert f'href="#{anchor}"' in dashboard
    assert "&lt;Module&gt;" in dashboard and "app/&lt;module&gt;" in dashboard
    assert "Signals detected; no supported declarations found." in dashboard
    assert "example" in dashboard and "1 distinct packages" in dashboard


def test_dashboard_retains_observed_conventions_and_sparse_call_graph():
    model = RepositoryModel(
        repository_name="example",
        symbols=[Symbol("main", "main", "module", "Python", "main.py", 1, 1, None, "public")],
        framework_resolution={"detected_conventions": ["static_registration"]},
    )
    dashboard = render_dashboard_html(model, OnboardingInsights(summary=""), "", {})
    assert 'id="call-graph"' in dashboard and 'href="#call-graph"' in dashboard
    assert "Symbols in catalog" in dashboard and "Isolated symbols: 1" in dashboard
    assert "Top Fan-In Symbols" not in dashboard and "Top Fan-Out Symbols" not in dashboard
    assert "Detected conventions:" in dashboard and "Static Registration" in dashboard
    assert 'id="framework-relationships"' in dashboard
