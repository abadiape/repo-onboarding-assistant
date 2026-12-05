import json

import pytest

from analyzers.repository_archetype import analyze_repository_archetype
from analyzers.repository_scan import scan_repository
from analyzers.technical_onboarding import TechnicalTopic, repository_purpose, technical_plan
from models.models import RepositoryModel
from models.repository_archetype import RepositoryArchetype
from skills.onboarding_skill import run_onboarding


@pytest.mark.parametrize(("description", "expected"), [
    ("A web framework for building APIs.", "framework"),
    ("A simple HTTP library.", "library"),
    ("A developer tool for repository analysis.", "developer_tool"),
    ("An AI agent platform for tools and skills.", "ai_agent_platform"),
    ("An e-commerce platform.", "business_application"),
    ("A command-line tool.", "cli_tool"),
    ("A software development kit SDK.", "sdk"),
    ("An ETL pipeline.", "data_pipeline"),
    ("Infrastructure as code.", "infrastructure"),
])
def test_classification_from_readme_with_evidence(tmp_path, description, expected):
    (tmp_path / "README.md").write_text(f"# Example\n\n{description}\n", encoding="utf-8")
    result = analyze_repository_archetype(scan_repository(tmp_path))
    assert result.archetype.value == expected
    assert 0 < result.confidence <= 1
    assert result.evidence


def test_unknown_and_alternatives():
    assert analyze_repository_archetype(RepositoryModel("sample")).archetype == RepositoryArchetype.UNKNOWN
    model = RepositoryModel("example", readme_summary="A web framework and HTTP client library")
    result = analyze_repository_archetype(model)
    assert result.archetype == RepositoryArchetype.FRAMEWORK
    assert result.alternatives[0].archetype == RepositoryArchetype.LIBRARY


def test_readme_archetype_evidence_includes_complete_matching_sentence(tmp_path):
    repo = tmp_path / "example"
    repo.mkdir()
    (repo / "README.md").write_text(
        "# Example\n\n"
        "Repository Onboarding Assistant is a repository intelligence and onboarding\n"
        "platform. It builds reusable repository knowledge.\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)
    hub = json.loads((out / "knowledge_hub.json").read_text())
    sentence = "Repository Onboarding Assistant is a repository intelligence and onboarding platform."
    assert f"README summary: {sentence}" in hub["repository_archetype"]["evidence"]
    assert sentence in (out / "knowledge_hub.html").read_text()


def test_markdown_badge_reference_definitions_do_not_leak_into_guide_or_architecture(tmp_path):
    repo = tmp_path / "nestjs-starter"
    repo.mkdir()
    (repo / "README.md").write_text(
        '<p align="center"><img src="logo.svg" alt="Logo"></p>\n\n'
        "[![Sponsor][sponsor-badge]][sponsor] "
        "[![TypeScript version][ts-badge]][typescript-7-0] "
        "[![Node.js version][nodejs-badge]][nodejs] "
        "[![APLv2][license-badge]][license] "
        "[![Build Status - GitHub Actions][gha-badge]][gha-ci]\n\n"
        "[circleci-image]: https://img.shields.io/circleci/build/example?token=abc123\n"
        "[circleci-url]: https://circleci.com/gh/example\n\n"
        '<p align="center">A progressive <a href="https://nodejs.org">Node.js</a> '
        "framework for scalable server-side applications.</p>\n",
        encoding="utf-8",
    )
    output = tmp_path / "output"
    run_onboarding(repo, output, allow_outside=True)

    hub = json.loads((output / "knowledge_hub.json").read_text(encoding="utf-8"))
    purpose = hub["onboarding_experience"]["repository_overview"]["purpose"]
    architecture_description = hub["architecture"]["description"]

    assert purpose == "A progressive Node.js framework for scalable server-side applications."
    assert architecture_description == purpose
    html = (output / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "Purpose:</strong> A progressive Node.js framework" in html
    assert "circleci-image" not in html and "circleci-url" not in html


def test_rst_link_in_readme_purpose_is_readable_in_guide_and_architecture(tmp_path):
    repo = tmp_path / "django-contact-form"
    repo.mkdir()
    (repo / "README.md").write_text(
        "Full code accompanying `Django contact form tutorial <https://example.com/>`_.\n",
        encoding="utf-8",
    )
    output = tmp_path / "output"
    run_onboarding(repo, output, allow_outside=True)

    hub = json.loads((output / "knowledge_hub.json").read_text(encoding="utf-8"))
    purpose = "Full code accompanying Django contact form tutorial."
    assert hub["onboarding_experience"]["repository_overview"]["purpose"] == purpose
    assert hub["architecture"]["description"] == purpose
    html = (output / "knowledge_hub.html").read_text(encoding="utf-8")
    guide = html.split('<section id="overview">', 1)[1].split("</section>", 1)[0]
    architecture = html.split('<section id="architecture">', 1)[1].split("</section>", 1)[0]
    assert f"Purpose:</strong> {purpose}" in guide
    assert purpose in architecture
    assert "`_" not in guide and "`_" not in architecture


def test_readme_evidence_preserves_the_sentence_that_actually_matched():
    model = RepositoryModel(
        "example",
        readme_summary="A general introduction. It provides a developer tool for analyzing code.",
    )
    result = analyze_repository_archetype(model)
    assert "README summary: It provides a developer tool for analyzing code." in result.evidence
    assert "README summary: A general introduction." not in result.evidence


def test_archetype_evidence_deduplicates_same_readme_sentence():
    sentence = "An ecommerce store for CCN developed in Magento 2."
    model = RepositoryModel("casacuesta", readme_summary=sentence)

    result = analyze_repository_archetype(model)

    assert result.evidence.count(f"README summary: {sentence}") == 1


def test_dependency_framework_description_does_not_classify_the_project(tmp_path):
    (tmp_path / "README.md").write_text(
        "# User API\n\nA small API. FastAPI is a powerful web framework for building APIs.\n",
        encoding="utf-8",
    )
    (tmp_path / "main.py").write_text("from fastapi import FastAPI\n", encoding="utf-8")
    model = scan_repository(tmp_path)
    assert "fastapi" in model.framework_resolution["detected_frameworks"]
    assert analyze_repository_archetype(model).archetype == RepositoryArchetype.UNKNOWN

    model.readme_summary += " This project is a web framework for custom applications."
    assert analyze_repository_archetype(model).archetype == RepositoryArchetype.FRAMEWORK


@pytest.mark.parametrize(("description", "expected"), [
    ("a developer tool for developers", "developer tool"),
    ("repository intelligence and onboarding platform", "onboarding"),
])
def test_readme_evidence_does_not_hide_truncation_for_long_sentences(description, expected):
    model = RepositoryModel(
        "example",
        readme_summary="Intro " * 100 + description + " " + "details " * 100,
    )
    result = analyze_repository_archetype(model)
    excerpt = next(item for item in result.evidence if item.startswith("README summary:"))
    assert expected in excerpt
    assert excerpt.startswith("README summary: ...")
    assert excerpt.endswith("...")


def test_technical_hub_does_not_infer_commerce_from_incidental_terms(tmp_path):
    repo = tmp_path / "client"
    (repo / "src" / "client").mkdir(parents=True)
    (repo / "README.md").write_text(
        "# Example\n\nAn HTTP client library.\n\n## Examples\n\n"
        "Send an order and search products using the API.\n", encoding="utf-8",
    )
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "client"\ndescription = "HTTP client for integrations"\n',
        encoding="utf-8",
    )
    (repo / "src" / "client" / "api.py").write_text("", encoding="utf-8")
    (repo / "src" / "client" / "adapters.py").write_text("", encoding="utf-8")
    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)
    hub = json.loads((out / "knowledge_hub.json").read_text())
    domain_map = json.loads((out / "domain_map.json").read_text())
    assert hub["repository_archetype"]["archetype"] == "library"
    assert hub["repository_archetype"]["evidence"]
    assert not hub["business_domains"] and not domain_map["domains"]
    assert hub["overview"]["purpose"] == "HTTP client for integrations"
    assert hub["learning_path"][0]["title"] == "Public APIs"
    html = (out / "knowledge_hub.html").read_text()
    assert "Public APIs" in html and "Integration Points" in html
    story = (out / "repository_story.md").read_text()
    assert "public APIs, core modules, and extension points" in story
    assert 'id="business"' not in html
    assert "Business focus" not in html
    assert "No actionable business workflows" not in html
    assert 'id="modules"' not in html
    for name in ("business_story.md", "business_insights.md", "repository_story.md", "learning_path.md"):
        text = (out / name).read_text().lower()
        assert "business workflow" not in text and "customer journey" not in text


def test_skill_topics_can_be_supported_by_documentation(tmp_path):
    repo = tmp_path / "agent"
    (repo / "docs").mkdir(parents=True)
    (repo / "README.md").write_text("# Agent\n\nAn AI agent platform.\n", encoding="utf-8")
    (repo / "docs" / "guide.md").write_text("Skills generate artifacts.\n", encoding="utf-8")
    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)
    hub = json.loads((out / "knowledge_hub.json").read_text())
    topics = {item["title"]: item["evidence"] for item in hub["technical_topics"]}
    assert "docs/guide.md:1" in topics["Skills"]
    assert "docs/guide.md:1" in topics["Artifact System"]


def test_purpose_ignores_pronouns_and_later_readme_sections(tmp_path):
    (tmp_path / "README.md").write_text(
        "# Example\n\nA tool for analyzing repositories. It is a standalone skill.\n\n"
        "## Details\n\nThis project is a library, not a production service.\n",
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "example"\ndescription = "Repository analysis tool"\n',
        encoding="utf-8",
    )
    assert repository_purpose(scan_repository(tmp_path), "") == "Repository analysis tool"


@pytest.mark.parametrize("document_retrieval", [True, False])
def test_agent_hub_uses_public_api_and_only_documented_optional_retrieval(tmp_path, document_retrieval):
    repo = tmp_path / "harness"
    files = {
        "README.md": (
            "# Agent Harness — a tool-enabled AI agent platform\n\n"
            "Agent uses Tools.\n"
            + ("RAG as tool is optional.\n" if document_retrieval else "")
        ),
        "src/harness/__init__.py": (
            "from harness.agent import Agent\n"
            "from harness.tools import ToolRegistry\n"
        ),
        "src/harness/agent.py": "class Agent:\n    pass\n",
        "src/harness/tools.py": "class ToolRegistry:\n    pass\n",
        "src/harness/rag/retriever.py": "class Retriever:\n    pass\n",
    }
    for path, content in files.items():
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    out = tmp_path / "generated"
    run_onboarding(repo, out, allow_outside=True)
    hub = json.loads((out / "knowledge_hub.json").read_text())
    architecture = json.loads((out / "architecture_map.json").read_text())
    assert "src/harness/__init__.py" in architecture["public_api_entry_points"]
    assert "src/harness/__init__.py" in hub["learning_path"][0]["detail"]
    assert "src/harness/__init__.py" in (out / "first_day_briefing.md").read_text()
    assert "tool-enabled AI agent platform" in architecture["description"]
    retrieval_edges = [
        edge for edge in hub["visualizations"][1]["edges"]
        if edge["target"] == "Retrieval"
    ]
    assert bool(retrieval_edges) is document_retrieval
    if document_retrieval:
        assert retrieval_edges[0]["source"] == "Tools"
        assert "optional" in retrieval_edges[0]["label"]
        assert any("README.md:4" in item for item in retrieval_edges[0]["evidence"])
        diagram = (out / "execution_flow.mmd").read_text()
        assert "opt Optional integration" in diagram
        assert "Public API: src/harness/__init__.py" in diagram


def test_public_package_api_is_recommended_even_with_cli_entrypoint(tmp_path):
    repo = tmp_path / "tool"
    files = {
        "README.md": "# Tool\n\nA developer tool for repository analysis.\n",
        "cli.py": "print('hello')\n",
        "src/tool/__init__.py": "from tool.api import run\n",
        "src/tool/api.py": "def run():\n    pass\n",
        "src/other/__init__.py": "from external_package import thing\n",
    }
    for path, content in files.items():
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    out = tmp_path / "generated"
    run_onboarding(repo, out, allow_outside=True)
    architecture = json.loads((out / "architecture_map.json").read_text())
    hub = json.loads((out / "knowledge_hub.json").read_text())
    assert "cli.py" in architecture["entry_points"]
    assert architecture["public_api_entry_points"] == ["src/tool/__init__.py"]
    assert "src/tool/__init__.py" in hub["learning_path"][0]["detail"]


def test_technical_plan_deduplicates_document_references_without_padding():
    plan = technical_plan(RepositoryArchetype.FRAMEWORK, [
        TechnicalTopic("Core Abstractions", ["README.md:6"]),
        TechnicalTopic("Request Lifecycle", ["README.md:60"]),
        TechnicalTopic("Extension Points", ["README.md:33"]),
    ])
    assert len(plan) == 1
    assert "README.md:6" in plan[0]["detail"]
    assert not any(step["title"] == "Repository purpose" for step in plan)


def test_small_api_plan_uses_routes_and_local_imports_without_five_day_padding(tmp_path):
    repo = tmp_path / "api"
    (repo / "app").mkdir(parents=True)
    (repo / "README.md").write_text(
        "# User API\n\nA small API. FastAPI is a web framework for building APIs.\n"
        "\n## Routes\n\nRequests use routing and dependencies.\n", encoding="utf-8",
    )
    (repo / "app" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "app" / "models.py").write_text("class User:\n    pass\n", encoding="utf-8")
    (repo / "main.py").write_text(
        "from fastapi import FastAPI\nfrom app.models import User\n"
        "app = FastAPI()\n@app.post('/users/')\ndef create_user():\n    return User()\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)
    hub = json.loads((out / "knowledge_hub.json").read_text(encoding="utf-8"))
    assert hub["repository_archetype"]["archetype"] == "unknown"
    plan = hub["learning_path"]
    assert len(plan) == 3
    text = " ".join(step["detail"] for step in plan)
    assert text.count("README.md") == 1
    assert "POST /users/" in text and "main.create_user" in text
    assert "main.py" in text and "app/models.py" in text
    assert "Run the documented tests" not in text
    html = (out / "knowledge_hub.html").read_text(encoding="utf-8")
    guide = html.split('<section id="overview">', 1)[1].split("</section>", 1)[0]
    assert "Detected API routes" in guide and "POST /users/" in guide
    assert "main.create_user" in guide and "main.py" in guide
    assert "Inferred archetype: Framework" not in guide
    assert "Primary workflow:" not in guide and "Primary capability:" not in guide
    learning = html.split('<section id="learning-path">', 1)[1].split("</section>", 1)[0]
    assert "<code>POST /users/</code>" in learning
    assert "<code>main.create_user</code>" in learning and "<code>app.models.User</code>" in learning
    assert "not a runtime trace" in learning
    week = html.split('<section id="week">', 1)[1].split("</section>", 1)[0]
    assert "Step 1" in week and "Step 3" in week and "Day 1" not in week
    assert "at your own pace" in week
    for name in ("first_week_onboarding.md", "first_week_story.md"):
        markdown = (out / name).read_text(encoding="utf-8")
        assert "## Step 3:" in markdown and "## Day " not in markdown


@pytest.mark.parametrize(("framework", "files", "route_type", "route", "methods", "handler"), [
    ("fastapi", {
        "main.py": "from fastapi import FastAPI\napp = FastAPI()\n"
                   "@app.post('/items')\ndef handle():\n    return 'ok'\n",
    }, "FastAPI Route", "/items", ["POST"], "main.handle"),
    ("flask", {
        "main.py": "from flask import Flask\napp = Flask(__name__)\n"
                   "@app.route('/items', methods=['GET', 'POST'])\n"
                   "def handle():\n    return 'ok'\n",
    }, "Flask Route", "/items", ["GET", "POST"], "main.handle"),
    ("django", {
        "urls.py": "from django.urls import path\nfrom views import handle\n"
                   "urlpatterns = [path('items/', handle)]\n",
        "views.py": "def handle(request):\n    return 'ok'\n",
    }, "Django View", "items/", [], "views.handle"),
])
def test_route_facts_reach_onboarding_and_knowledge_hub(
    tmp_path, framework, files, route_type, route, methods, handler,
):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README.md").write_text("# Example\n\nA small application.\n", encoding="utf-8")
    (repo / "requirements.txt").write_text(f"{framework}\n", encoding="utf-8")
    for path, content in files.items():
        (repo / path).write_text(content, encoding="utf-8")
    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)

    hub = json.loads((out / "knowledge_hub.json").read_text(encoding="utf-8"))
    entry = next(item for item in hub["architecture"]["entry_points"]
                 if item.get("route") == route and item["symbol"] == handler)
    assert entry["type"] == route_type
    assert entry.get("http_methods", []) == methods
    declaration = " ".join([", ".join(methods), route]).strip()
    plan = " ".join(item["detail"] for item in hub["learning_path"])
    assert declaration in plan and handler in plan
    experience = hub["onboarding_experience"]["learning_path"]
    objective = next(item["objective"] for item in experience if item["title"] == "Follow an entry point")
    assert declaration in objective and handler in objective
    html = (out / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "Detected API routes" in html and declaration in html and handler in html
