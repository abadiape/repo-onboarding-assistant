from dataclasses import asdict
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyzers.onboarding_experience import generate_onboarding_experience
from analyzers.onboarding_prioritization import build_candidate_inventory, generate_onboarding_narrative
from analyzers.architectural_insights import ArchitecturalInsights
from models.business_insights import BusinessInsights, DomainImpact
from models.models import RepositoryFile, RepositoryModel
from models.symbols import Relationship, Symbol


def test_experience_uses_existing_files_and_explains_the_learning_order():
    workflows = [{
        "name": "Repository Understanding Workflow", "description": "Collects repository knowledge.",
        "capabilities": ["Repository Analysis"], "source_modules": ["src/scan.py"],
    }]
    capabilities = [
        {"name": "Repository Analysis", "description": "Discovers the repository.",
         "source_modules": ["src/scan.py", "tests/test_scan.py", "../outside.py"]},
        {"name": "Architectural Analysis", "description": "Explains structure.",
         "source_modules": ["src/architecture.py"]},
    ]
    findings = [{"title": "Main workflow", "description": "Connects the main activities."}]
    entry_points = [{"file": "src/main.py", "symbol": "main"}]
    paths = ["README.md", "src/main.py", "src/scan.py", "src/architecture.py",
             "tests/test_scan.py", "outputs/generated.json", "src/dashboard.py"]
    model = RepositoryModel(
        repository_name="example", readme_summary="An example that helps readers.",
        files=[RepositoryFile(path, "source") for path in paths],
        directories=["src", "tests", "outputs"],
    )

    def generate(reverse=False):
        inventory = build_candidate_inventory(
            list(reversed(findings)) if reverse else findings,
            list(reversed(workflows)) if reverse else workflows,
            list(reversed(capabilities)) if reverse else capabilities,
            [], entry_points, [], [],
        )
        narrative = generate_onboarding_narrative("example", "An example.", inventory)
        return generate_onboarding_experience(model, "An example.", narrative, workflows, capabilities, findings)

    experience = generate()
    assert asdict(experience) == asdict(generate(True))
    assert experience.repository_overview.primary_workflow == workflows[0]["name"]
    assert experience.repository_overview.purpose == model.readme_summary
    assert [concept.name for concept in experience.core_concepts] == [
        "Repository Analysis", "Architectural Analysis",
    ]
    files = [item.path for item in experience.recommended_files]
    assert files == ["README.md", "src/main.py", "src/scan.py", "src/architecture.py"]
    assert all(item.reason and item.priority for item in experience.recommended_files)
    assert [step.recommended_files for step in experience.learning_path] == [
        ["README.md"], ["src/main.py"], ["src/scan.py"], ["src/architecture.py"],
    ]
    assert all(step.objective and step.expected_outcome for step in experience.learning_path)
    assert {item.path for item in experience.ignore_for_now} == {"outputs", "src/dashboard.py", "tests"}
    assert all(item.explanation for item in experience.start_here.recommendations)
    assert "score" not in str(asdict(experience)).lower()
    assert "confidence" not in str(asdict(experience)).lower()


def test_empty_repository_does_not_invent_files_or_concepts():
    narrative = generate_onboarding_narrative("empty", "", [])
    experience = generate_onboarding_experience(RepositoryModel("empty"), "", narrative, [], [], [])
    assert not experience.recommended_files
    assert not experience.learning_path
    assert not experience.core_concepts
    assert experience.repository_overview.primary_workflow == "Not identified"


def test_learning_path_uses_safe_entry_call_import_and_business_evidence():
    paths = [
        "README.md", ".worktree/README.md", ".semgrep/check.py", "src/main.py",
        "src/service.py", "src/database.py", "src/payment/models.py",
        "src/payment/payment.spec.ts",
    ]
    symbols = [
        Symbol(name, name, "function", "Python", path, 1, 1, None, "public")
        for name, path in [
            ("main", "src/main.py"), ("service", "src/service.py"),
            ("database", "src/database.py"), ("tool", ".semgrep/check.py"),
            ("spec", "src/payment/payment.spec.ts"),
        ]
    ]
    model = RepositoryModel(
        "example", files=[RepositoryFile(path, "source") for path in paths],
        symbols=symbols,
        relationships=[
            Relationship("main", "service", "IMPORTS", 1.0, True),
            Relationship("main", "database", "IMPORTS", 1.0, True),
            Relationship("main", "tool", "IMPORTS", 1.0, True),
            Relationship("main", "spec", "IMPORTS", 1.0, True),
        ],
    )
    hidden = {"type": "Python Script", "file": ".semgrep/check.py", "symbol": "tool", "symbol_id": "tool"}
    entry = {"type": "Flask Route", "file": "src/main.py", "symbol": "main", "symbol_id": "main",
             "route": "/<items>", "http_methods": ["GET"]}
    architecture = ArchitecturalInsights(
        entry_points=[hidden, entry],
        execution_flows=[{
            "entry_point": entry,
            "steps": [{"symbol": "main", "file": "src/main.py"},
                      {"symbol": "service", "file": "src/service.py"}],
        }],
        dependency_overview={"data_stores": ["PostgreSQL"], "external_dependencies": []},
    )
    business = BusinessInsights(domain_impacts=[
        DomainImpact("Payments", 0.8, "Critical", "High", "Payment matters.",
                     source_locations=["src/payment/models.py"]),
        DomainImpact("Loyalty", 0.4, "Low", "Low", "Documentation only."),
    ])
    inventory = build_candidate_inventory([], [], [], [], [hidden, entry], [], [])
    narrative = generate_onboarding_narrative("example", "Example", inventory)
    experience = generate_onboarding_experience(
        model, "Example", narrative, [], [], [],
        architectural_insights=architecture, business_insights=business,
    )
    stages = {stage.title: stage for stage in experience.learning_path}
    assert stages["Understand the repository purpose"].recommended_files == ["README.md"]
    assert stages["Follow an entry point"].recommended_files == ["src/main.py"]
    assert "GET /<items>" in stages["Follow an entry point"].objective
    assert stages["Trace a local call path"].recommended_files == ["src/service.py"]
    assert "`main` → `service`" in stages["Trace a local call path"].objective
    assert "not a runtime trace" in stages["Trace a local call path"].objective
    assert stages["Inspect local dependencies"].recommended_files == ["src/database.py"]
    assert stages["Explore the Payments domain"].recommended_files == ["src/payment/models.py"]
    assert "Explore the Loyalty domain" not in stages
    assert "PostgreSQL" in stages["Review persistence and integrations"].objective
    assert not any(path.startswith(".") for item in experience.recommended_files for path in [item.path])


@pytest.mark.parametrize(("route", "syntax", "expected"), [
    (r"^\.well-known/jwks.json$", "regex",
     "route pattern `.well-known/jwks{any character}json`"),
    (r"^items/(?P<id>\d+)/$", "regex", "route pattern `items/{id}/`"),
    (r"^items/(?:(?P<format>[a-z]+)/)?$", "regex", "route pattern `items/[{format}/]`"),
    (r"^(foo|bar)/$", "regex", r"route regular expression `^(foo|bar)/$`"),
    ("^literal/$", "path", "route declaration `^literal/$`"),
])
def test_learning_path_displays_django_routes_without_misrepresenting_regex(route, syntax, expected):
    entry = {
        "type": "Django View", "file": "src/main.py", "symbol": "view",
        "route": route, "route_syntax": syntax,
    }
    model = RepositoryModel("example", files=[RepositoryFile("src/main.py", "source")])
    narrative = generate_onboarding_narrative("example", "", [])
    architecture = ArchitecturalInsights(entry_points=[entry])
    experience = generate_onboarding_experience(
        model, "", narrative, [], [], [], architectural_insights=architecture,
    )
    objective = next(step.objective for step in experience.learning_path if step.title == "Follow an entry point")
    assert expected in objective
    if syntax == "regex" and "route pattern" in expected:
        assert "matching constraints and parent prefixes" in objective
    assert entry["route"] == route


def test_learning_path_recognizes_legacy_django_regex_evidence():
    entry = {
        "type": "Django View", "file": "src/main.py", "symbol": "view",
        "route": r"^items/$", "evidence": "re_path(r'^items/$', view)",
    }
    model = RepositoryModel("example", files=[RepositoryFile("src/main.py", "source")])
    narrative = generate_onboarding_narrative("example", "", [])
    experience = generate_onboarding_experience(
        model, "", narrative, [], [], [],
        architectural_insights=ArchitecturalInsights(entry_points=[entry]),
    )
    objective = next(step.objective for step in experience.learning_path if step.title == "Follow an entry point")
    assert "route pattern `items/`" in objective
