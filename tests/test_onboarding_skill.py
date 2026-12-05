"""End-to-end test: run_onboarding produces artifacts + valid SkillResult."""
import json
import re
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from skills.onboarding_skill import (
    analyze_phase,
    render_phase,
    run_onboarding,
    scan_phase,
    write_phase,
)


def test_registry_covers_outputs(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README.md").write_text("# Example\n", encoding="utf-8")

    model = scan_phase(repo)
    rendered = render_phase(model, analyze_phase(model))
    registry = write_phase(tmp_path / "out", rendered)

    rendered_names = sorted(rendered)
    registered_names = sorted(artifact.name for artifact in registry.list_artifacts())
    assert rendered_names == registered_names
    assert all((tmp_path / "out" / name).is_file() for name in rendered_names)
    declared_outputs = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "skills" / "skill.yaml").read_text(
            encoding="utf-8"
        )
    )["outputs"]
    assert sorted(declared_outputs) == sorted([*rendered_names, "module_graph.mmd"])


@pytest.mark.parametrize(
    ("new_module", "old_module", "name"),
    [
        ("artifacts.architecture_diagrams", "analyzers.architecture_analyzer", "render_execution_flow_mermaid"),
        ("artifacts.architecture_reports", "analyzers.architecture_analyzer", "render_architecture_summary_markdown"),
        ("artifacts.business_reports", "analyzers.business_insights", "render_critical_modules_markdown"),
        ("artifacts.business_plan", "analyzers.business_insights", "first_week_onboarding_plan"),
        ("artifacts.domain_reports", "analyzers.domain_discovery", "render_business_domains_markdown"),
        ("artifacts.narrative_business_reports", "analyzers.narrative_generation", "render_business_story_markdown"),
        ("artifacts.narrative_repository_reports", "analyzers.narrative_generation", "render_repository_story_markdown"),
        ("artifacts.knowledge_hub_data", "artifacts.knowledge_hub", "build_knowledge_hub"),
        ("models.repository_relevance", "analyzers.repository_relevance", "RepositoryRelevance"),
        ("models.domain_discovery", "analyzers.domain_discovery", "DomainDiscovery"),
        ("models.business_insights", "analyzers.business_insights", "BusinessInsights"),
        ("models.business_narrative", "analyzers.narrative_generation", "BusinessNarrative"),
        ("skills.artifact_registry", "skills.onboarding_skill", "ArtifactRegistry"),
    ],
)
def test_extracted_modules_import_first_and_preserve_original_exports(new_module, old_module, name):
    subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import importlib, sys; "
                "new = importlib.import_module(sys.argv[1]); "
                "old = importlib.import_module(sys.argv[2]); "
                "assert getattr(new, sys.argv[3]) is getattr(old, sys.argv[3])"
            ),
            new_module,
            old_module,
            name,
        ],
        cwd=Path(__file__).resolve().parent.parent,
        check=True,
    )


def test_architecture_model_does_not_import_analyzers():
    subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import models.architecture_model; "
                "assert not any(name == 'analyzers' or name.startswith('analyzers.') "
                "for name in sys.modules)"
            ),
        ],
        cwd=Path(__file__).resolve().parent.parent,
        check=True,
    )


def test_artifact_explorer_uses_registered_descriptions(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README.md").write_text("# Tool\n\nA developer tool for repository analysis.\n")
    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)

    hub = json.loads((out / "knowledge_hub.json").read_text())
    manifest = json.loads((out / "manifest.json").read_text())
    descriptions = {item["name"]: item["description"] for item in manifest["artifacts"]}
    assert hub["artifact_descriptions"] == descriptions
    assert all(descriptions.get(name) for name in hub["artifacts"])
    html = (out / "knowledge_hub.html").read_text()
    assert "<td>Repository overview in Markdown.</td>" in html
    assert "<td>High-level diagram of inferred component relationships.</td>" in html
    assert "<td>Description unavailable.</td>" not in html
    assert "Business domains, related custom modules" not in html
    explorer = html.split('<section id="artifacts">', 1)[1].split("</section>", 1)[0]
    for name in hub["artifacts"]:
        row = explorer.split(f'>{name}</a></th>', 1)[1].split("</tr>", 1)[0]
        assert f'title="{(out / name).stat().st_size} bytes"' in row


def test_readme_feature_claims_include_source_leads_and_unverified_statements(tmp_path):
    repo = tmp_path / "repo"
    (repo / "app").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "app" / "orders.py").write_text(
        "class Order:\n    pass\nclass GlobalID:\n    pass\n", encoding="utf-8",
    )
    (repo / "tests" / "test_cloud.py").write_text("class CloudNative:\n    pass\n", encoding="utf-8")
    (repo / "README.md").write_text(
        "# Shop\n\n## Features\n"
        "- **Orders**: Manage orders <carefully>.\n"
        "- **Cloud Native**: Scales without limits.\n"
        "- **Global by design**: Available worldwide.\n"
        "```\n- **Fake Feature**: Ignore example.\n```\n"
        "## Installation\n- **Not a feature**: Set up.\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)
    hub = json.loads((out / "knowledge_hub.json").read_text())
    items = hub["readme_features"]["items"]
    assert [item["title"] for item in items] == ["Orders", "Cloud Native", "Global by design"]
    assert all(item["verification"] == "unverified" for item in items)
    assert items[0]["path"] == "README.md" and items[0]["line"] == 4
    assert items[0]["source_leads"] == [{"symbol": "app.orders.Order", "path": "app/orders.py", "line": 1}]
    assert items[1]["source_leads"] == [] and items[2]["source_leads"] == []
    html = (out / "knowledge_hub.html").read_text()
    assert "README feature claims" in html
    assert "README claim: <code>README.md:4</code> · Unverified" in html
    assert "Manage orders &lt;carefully&gt;." in html
    assert "app.orders.Order" in html and "app/orders.py:1" in html
    assert "Unverified claims without source-name matches (2)" in html
    assert "Scales without limits." in html and "tests.test_cloud.CloudNative" not in html
    assert "Fake Feature" not in html and "Not a feature" not in html


def test_readme_feature_claims_are_optional_and_bounded(tmp_path):
    from analyzers.readme_features import readme_features
    from models.models import RepositoryFile, RepositoryModel

    model = RepositoryModel(repository_name="example", root_path=str(tmp_path))
    assert readme_features(model) == {"items": [], "omitted": 0}
    (tmp_path / "README.md").write_text(
        "# Example\n\n## Features\n"
        + "".join(f"- **Feature {index}**: Unverified.\n" for index in range(35)),
        encoding="utf-8",
    )
    model.files = [RepositoryFile(path="README.md", kind="readme")]
    features = readme_features(model)
    assert len(features["items"]) == 30
    assert features["omitted"] == 5
    assert all(not item["source_leads"] for item in features["items"])


@pytest.mark.parametrize("poor_readme", [False, True])
def test_missing_or_unmatched_readme_does_not_add_feature_guidance(tmp_path, poor_readme):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("def main():\n    return 'ready'\n", encoding="utf-8")
    if poor_readme:
        (repo / "README.md").write_text(
            "# Example\n\n## Features\n- **Miracles**: Unlimited magic.\n", encoding="utf-8",
        )
    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)
    hub = json.loads((out / "knowledge_hub.json").read_text())
    html = (out / "knowledge_hub.html").read_text()
    assert 'id="readme-features"' not in html
    assert bool(hub["readme_features"]["items"]) == poor_readme
    assert hub["onboarding_experience"]["repository_overview"]


def test_optional_qdrant_appears_in_onboarding_without_implying_deployment(tmp_path):
    repo = tmp_path / "library"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "library"\ndependencies = []\n'
        '[project.optional-dependencies]\nqdrant = ["qdrant-client>=1.9"]\n',
        encoding="utf-8",
    )
    out = tmp_path / "output"
    run_onboarding(repo, out, allow_outside=True)
    architecture = json.loads((out / "architecture_map.json").read_text())
    hub = json.loads((out / "knowledge_hub.json").read_text())
    optional = architecture["optional_integrations"]
    assert len(optional) == 1
    assert "Qdrant" in optional[0] and "pyproject.toml" in optional[0]
    assert "Qdrant" not in " ".join(architecture["data_stores"])
    assert hub["architecture"]["optional_integrations"] == optional
    html = (out / "knowledge_hub.html").read_text()
    assert "Optional integrations (not proof of activation or deployment)" in html
    assert "qdrant-client" in html
    assert "Qdrant" in (out / "architecture_summary.md").read_text()


def test_magento_api_inventory_in_generated_hub(tmp_path):
    repo = tmp_path / "shop"
    module = repo / "app" / "code" / "Example" / "Checkout"
    (module / "etc").mkdir(parents=True)
    (module / "Api").mkdir()
    (module / "etc" / "webapi.xml").write_text(
        '<routes><route url="/V1/pay/:id" method="POST">'
        '<service class="Example\\Checkout\\Api\\PaymentInterface" method="pay"/>'
        '<resources><resource ref="anonymous"/></resources>'
        '<data><parameter name="customerId" force="true">secret-value</parameter></data>'
        '</route><route url="/V1/pay/:id" method="GET">'
        '<service class="Other\\Module\\Api\\PaymentInterface" method="get"/>'
        '</route></routes>', encoding="utf-8",
    )
    (module / "Api" / "PaymentInterface.php").write_text(
        '<?php\n/**\n * @param int $id\n * @param string $token\n'
        ' * @return bool\n */\npublic function pay($id, $token = null);\n',
        encoding="utf-8",
    )
    bad = repo / "app" / "code" / "Example" / "Bad" / "etc"
    bad.mkdir(parents=True)
    (bad / "webapi.xml").write_text("<routes>", encoding="utf-8")
    empty = repo / "app" / "code" / "Example" / "Empty" / "etc"
    empty.mkdir(parents=True)
    (empty / "webapi.xml").write_text(" \n\t", encoding="utf-8")
    vendor = repo / "vendor" / "Example" / "Checkout" / "etc"
    vendor.mkdir(parents=True)
    (vendor / "webapi.xml").write_text(
        '<routes><route url="/vendor" method="GET"/></routes>', encoding="utf-8",
    )
    out = tmp_path / "output"
    run_onboarding(repo, out, allow_outside=True)
    hub = json.loads((out / "knowledge_hub.json").read_text())
    inventory = hub["api_inventory"]
    assert len(inventory["endpoints"]) == 2
    post = next(item for item in inventory["endpoints"] if item["method"] == "POST")
    assert post["path"] == "/V1/pay/:id"
    assert post["resources"] == ["anonymous"]
    assert post["parameters"] == [
        {"name": "id", "type": "int", "optional": False},
        {"name": "token", "type": "string", "optional": True},
    ]
    assert post["return_type"] == "bool"
    assert post["forced_parameters"] == ["customerId"]
    assert "secret-value" not in json.dumps(hub)
    assert len(inventory["warnings"]) == 1
    assert "Example/Bad/etc/webapi.xml" in inventory["warnings"][0]
    assert not any("Example/Empty/etc/webapi.xml" in warning for warning in inventory["warnings"])
    html = (out / "knowledge_hub.html").read_text()
    assert 'href="#apis"' in html
    assert 'id="api-search"' in html
    assert "/V1/pay/:id" in html
    assert html.count('class="card api-group"') == 1
    assert html.count('class="card api-card"') == 2
    assert '(2 declarations: POST, GET)' in html
    assert '<details class="card api-card"><summary>POST ' in html
    assert '<details class="card api-card"><summary>GET ' in html
    assert html.count("<strong>Configured parameter names:</strong>") == 1
    assert "<strong>Configured parameter names:</strong> customerId" in html
    assert "outbound service calls are not inventoried" in html
    assert "local clone without access to a running environment" in html
    assert "Paths are source declarations, not complete URLs" in html
    assert "Storefront code or external clients may call them" in html
    assert "<strong>Direction:</strong>" not in html
    assert post["direction"] == "incoming"
    assert "secret-value" not in html


def test_magento_dependency_overview_reports_platform_database_requirement(tmp_path):
    (tmp_path / "composer.json").write_text(
        json.dumps({"require": {"magento/magento-cloud-metapackage": "^2.4"}}),
        encoding="utf-8",
    )
    (tmp_path / "index.php").write_text("<?php\n", encoding="utf-8")
    output = tmp_path / "output"

    run_onboarding(tmp_path, output, allow_outside=True)

    hub = json.loads((output / "knowledge_hub.json").read_text(encoding="utf-8"))
    stores = hub["architecture"]["dependency_overview"]["data_stores"]
    assert stores == [
        "MySQL/MariaDB-compatible relational database "
        "(Magento platform requirement; configured engine unverified)"
    ]
    html = (output / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "Data stores:</strong> MySQL/MariaDB-compatible relational database" in html
    assert "configured engine unverified" in html


def test_openapi_and_swagger_inventory_in_generated_hub(tmp_path):
    repo = tmp_path / "service"
    docs = repo / "docs"
    docs.mkdir(parents=True)
    (docs / "service-contract.yaml").write_text(
        "openapi: 3.0.3\n"
        "paths:\n"
        "  /pets:\n"
        "    get:\n"
        "      operationId: listPets\n"
        "      summary: '<script>unsafe</script>'\n"
        "  /shared:\n"
        "    $ref: '#/components/pathItems/Pets'\n"
        "  /external:\n"
        "    $ref: 'external.yaml#/paths/pets'\n"
        "components:\n"
        "  pathItems:\n"
        "    Pets:\n"
        "      post: {}\n",
        encoding="utf-8",
    )
    (repo / "api.json").write_text(json.dumps({
        "swagger": "2.0",
        "paths": {"/legacy": {"get": {"operationId": "getLegacy"}}},
    }), encoding="utf-8")
    (repo / "unrelated.json").write_text(
        '{"settings": {"openapi": "not a specification"}}', encoding="utf-8"
    )
    (repo / "openapi-broken.yaml").write_text("openapi: [\n", encoding="utf-8")
    vendor = repo / "vendor"
    vendor.mkdir()
    (vendor / "openapi.json").write_text(json.dumps({
        "openapi": "3.0.0", "paths": {"/vendor": {"get": {}}},
    }), encoding="utf-8")

    out = tmp_path / "output"
    run_onboarding(repo, out, allow_outside=True)
    hub = json.loads((out / "knowledge_hub.json").read_text())
    inventory = hub["api_inventory"]
    endpoints = inventory["endpoints"]
    assert {(item["method"], item["path"], item["direction"]) for item in endpoints} == {
        ("GET", "/pets", "unknown"),
        ("POST", "/shared", "unknown"),
        ("GET", "/legacy", "unknown"),
    }
    assert {item["source"] for item in endpoints} == {"api.json", "docs/service-contract.yaml"}
    assert next(item for item in endpoints if item["path"] == "/legacy")["specification"] == "Swagger 2.0"
    assert any("external path reference" in warning for warning in inventory["warnings"])
    assert any("openapi-broken.yaml" in warning for warning in inventory["warnings"])
    html = (out / "knowledge_hub.html").read_text()
    assert 'href="#apis"' in html
    assert "<strong>Direction:</strong> Unknown" in html
    assert "<strong>Operation ID:</strong> listPets" in html
    assert "&lt;script&gt;unsafe&lt;/script&gt;" in html
    assert "<script>unsafe</script>" not in html
    assert "outbound service calls are not inventoried" in html
    assert "Magento service routes" not in html


@pytest.mark.parametrize("module", [False, True])
def test_cli_entrypoint_after_reorganization(tmp_path, module):
    root = Path(__file__).resolve().parent.parent
    repo = tmp_path / "sample"
    repo.mkdir()
    (repo / "README.md").write_text("# Sample\n", encoding="utf-8")
    out = tmp_path / "generated"
    entrypoint = ["-m", "skills.onboarding_skill"] if module else [
        str(root / "skills" / "onboarding_skill.py")
    ]

    completed = subprocess.run(
        [sys.executable, *entrypoint, str(repo), "-o", str(out), "--allow-outside"],
        cwd=root if module else tmp_path,
        env={**os.environ, "PYTHONPATH": str(root)},
        capture_output=True,
        text=True,
        check=True,
    )

    assert "Repository: sample" in completed.stdout
    assert (out / "manifest.json").is_file()
    assert json.loads((out / "repository_map.json").read_text())["repository_name"] == "sample"


def test_skill_entrypoint_loads_by_file_path(tmp_path):
    entrypoint = Path(__file__).resolve().parent.parent / "skills" / "onboarding_skill.py"
    code = (
        "import importlib.util, sys; "
        "spec = importlib.util.spec_from_file_location('onboarding_skill', sys.argv[1]); "
        "module = importlib.util.module_from_spec(spec); "
        "spec.loader.exec_module(module); "
        "assert callable(module.run_onboarding)"
    )
    env = {**os.environ, "PYTHONPATH": str(entrypoint.parent.parent)}
    subprocess.run([sys.executable, "-c", code, str(entrypoint)], cwd=tmp_path, check=True, env=env)


def test_run_onboarding_end_to_end(tmp_path):
    repo = tmp_path / "sample"
    (repo / "src").mkdir(parents=True)
    (repo / "README.md").write_text("# Sample\n", encoding="utf-8")
    (repo / "package.json").write_text(
        '{"dependencies":{"react":"^18"},"scripts":{"build":"tsc","test":"jest"}}',
        encoding="utf-8",
    )
    (repo / "tsconfig.json").write_text("{}", encoding="utf-8")
    (repo / "src" / "index.ts").write_text("console.log(1)\n", encoding="utf-8")

    out = tmp_path / "outputs"
    result = run_onboarding(repo, out, allow_outside=True)

    assert result.summary == "Repository onboarding analysis completed"
    expected_artifacts = (
        "summary.md",
        "learning_path.md",
        "repository_map.json",
        "repository_knowledge.json",
        "repository_symbols.json",
        "call_graph.json",
        "call_graph_analysis.json",
        "resolution_gap_report.json",
        "model_relationships.json",
        "architecture_summary.md",
        "architecture_map.json",
        "entry_points.json",
        "architectural_hotspots.json",
        "execution_flows.json",
        "architectural_flows.json",
        "architectural_capabilities.json",
        "architectural_workflows.json",
        "architectural_findings.json",
        "onboarding_narrative.json",
        "onboarding_experience.json",
        "repository_overview.md",
        "repository_overview.json",
        "recommended_files.json",
        "ignore_for_now.json",
        "call_flow_report.md",
        "business_domains.md",
        "business_capabilities.md",
        "onboarding_priorities.md",
        "domain_map.json",
        "executive_summary.md",
        "critical_modules.md",
        "first_week_onboarding.md",
        "business_insights.md",
        "business_story.md",
        "critical_workflows.md",
        "first_week_story.md",
        "repository_story.md",
        "business_risk_story.md",
        "first_day_briefing.md",
        "system_overview.mmd",
        "execution_flow.mmd",
        "subsystem_map.mmd",
        "dashboard.html",
        "knowledge_hub.json",
        "knowledge_hub.html",
        "manifest.json",
    )
    assert len(result.artifacts) == len(expected_artifacts)
    for expected in expected_artifacts:
        assert (out / expected).is_file(), f"missing {expected}"
    first_week = (out / "first_week_onboarding.md").read_text(encoding="utf-8")
    step_count = len(re.findall(r"^## Step \d:", first_week, re.MULTILINE))
    assert 1 <= step_count <= 5
    story = (out / "business_story.md").read_text(encoding="utf-8")
    assert "# Repository Story" in story
    assert "## Learning sequence" in story
    assert "business flow" not in story.lower()
    workflows = (out / "critical_workflows.md").read_text(encoding="utf-8")
    assert "# Execution and Integration" in workflows
    first_week_story = (out / "first_week_story.md").read_text(encoding="utf-8")
    assert len(re.findall(r"^## Step \d:", first_week_story, re.MULTILINE)) == step_count
    briefing = (out / "first_day_briefing.md").read_text(encoding="utf-8")
    assert "# First-Day Briefing" in briefing
    assert "## Learning sequence" in briefing
    assert len(briefing.split()) < 500

    repo_map = json.loads((out / "repository_map.json").read_text(encoding="utf-8"))
    assert repo_map["repository_name"] == "sample"
    assert "TypeScript" in repo_map["languages"]
    assert repo_map["metadata"]["name"] == "sample"
    assert repo_map["directories"] == ["src"]
    assert any(item["path"] == "package.json" for item in repo_map["files"])
    assert any(item["name"] == "react" for item in repo_map["dependencies"])
    assert "manifest:package.json" in repo_map["detected_patterns"]
    assert "`react` `^18`" in (out / "summary.md").read_text(encoding="utf-8")

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert "generated_at" in manifest
    assert {artifact["name"] for artifact in manifest["artifacts"]} == set(expected_artifacts)
    assert {
        artifact["name"]: artifact["type"] for artifact in manifest["artifacts"]
    }["architecture_summary.md"] == "markdown"
    assert {
        artifact["name"]: artifact["type"] for artifact in manifest["artifacts"]
    }["architecture_map.json"] == "json"
    assert all(
        artifact["type"] == "mermaid"
        for artifact in manifest["artifacts"]
        if artifact["name"].endswith(".mmd")
    )
    assert {
        "business_story.md",
        "critical_workflows.md",
        "first_week_story.md",
        "repository_story.md",
        "business_risk_story.md",
        "first_day_briefing.md",
    } <= {artifact["name"] for artifact in manifest["artifacts"]}
    dashboard = (out / "dashboard.html").read_text(encoding="utf-8")
    assert "<!doctype html>" in dashboard.lower()
    assert "Repository Overview" in dashboard
    assert "Detected Languages" in dashboard
    assert "Frameworks" in dashboard
    assert "Dependencies" in dashboard
    assert "Generated Mermaid Diagrams" in dashboard
    assert "Learning Path" in dashboard
    assert "Summary" in dashboard
    assert "Main Components" in dashboard
    assert "flowchart TD" in dashboard
    assert "sequenceDiagram" in dashboard
    assert 'class="mermaid"' in dashboard
    assert "View Source" in dashboard
    assert "Copy Mermaid" in dashboard
    architecture_map = json.loads((out / "architecture_map.json").read_text(encoding="utf-8"))
    assert {"components", "responsibilities", "relationships", "entry_points", "detected_patterns"} <= set(architecture_map)
    assert "# Architecture Overview" in (out / "architecture_summary.md").read_text(encoding="utf-8")
    dashboard_artifact = next(
        artifact for artifact in manifest["artifacts"]
        if artifact["name"] == "dashboard.html"
    )
    assert dashboard_artifact["type"] == "html"
    hub = json.loads((out / "knowledge_hub.json").read_text(encoding="utf-8"))
    assert json.loads((out / "architectural_findings.json").read_text(encoding="utf-8")) == hub["architecture"]["architectural_findings"]
    assert json.loads((out / "onboarding_narrative.json").read_text(encoding="utf-8")) == hub["onboarding_narrative"]
    experience = json.loads((out / "onboarding_experience.json").read_text(encoding="utf-8"))
    assert experience == hub["onboarding_experience"]
    for filename, key in (
        ("repository_overview.json", "repository_overview"),
        ("recommended_files.json", "recommended_files"),
        ("ignore_for_now.json", "ignore_for_now"),
    ):
        assert json.loads((out / filename).read_text(encoding="utf-8")) == experience[key]
    assert experience["repository_overview"]["summary"] in (out / "repository_overview.md").read_text(encoding="utf-8")
    assert hub["overview"]["repository_name"] == "sample"
    assert len(hub["learning_path"]) == step_count
    domain_map = json.loads((out / "domain_map.json").read_text(encoding="utf-8"))
    assert hub["business_domains"] == domain_map["business_insights"]["domain_impacts"]
    assert (out / "knowledge_hub.html").read_text(encoding="utf-8").count('class="card day"') == step_count


def test_fusion_artifacts_are_reproducible_for_a_repository(tmp_path):
    repo = tmp_path / "source"
    (repo / "analyzers").mkdir(parents=True)
    (repo / "analyzers" / "repository_scan.py").write_text(
        "def scan_repository():\n    return []\n", encoding="utf-8",
    )
    (repo / "analyzers" / "symbols.py").write_text(
        "def discover_symbols():\n    return []\n", encoding="utf-8",
    )
    outputs = [tmp_path / "first", tmp_path / "second"]
    for output in outputs:
        run_onboarding(repo, output, allow_outside=True)
    first = (outputs[0] / "architectural_findings.json").read_text(encoding="utf-8")
    assert first == (outputs[1] / "architectural_findings.json").read_text(encoding="utf-8")
    findings = json.loads(first)
    assert findings
    repository = next(item for item in findings if "Repository Understanding" in item["title"])
    assert any(item["name"] == "analyzers/repository_scan.py" for item in repository["evidence_sources"])
    assert repository["evidence_links"] and repository["reasoning_chain"]["reasoning_steps"]
    hub = json.loads((outputs[0] / "knowledge_hub.json").read_text(encoding="utf-8"))
    assert hub["architecture"]["architectural_findings"] == findings
    capabilities = json.loads((outputs[0] / "architectural_capabilities.json").read_text(encoding="utf-8"))
    repository_capability = next(item for item in capabilities if item["name"] == "Repository Analysis")
    assert repository_capability["reasoning_chain"]["supporting_evidence"]
    assert "Architectural Findings" in (outputs[0] / "knowledge_hub.html").read_text(encoding="utf-8")
    first_narrative = (outputs[0] / "onboarding_narrative.json").read_text(encoding="utf-8")
    assert first_narrative == (outputs[1] / "onboarding_narrative.json").read_text(encoding="utf-8")
    for filename in (
        "onboarding_experience.json", "repository_overview.json", "repository_overview.md",
        "recommended_files.json", "ignore_for_now.json",
    ):
        assert (outputs[0] / filename).read_bytes() == (outputs[1] / filename).read_bytes()
    onboarding = json.loads(first_narrative)
    assert onboarding["start_here"] and onboarding["priority_workflows"]
    assert onboarding["priority_capabilities"] and onboarding["learning_path"]
    assert any(item["name"] == "analyzers/repository_scan.py" for item in onboarding["critical_components"])
    html = (outputs[0] / "knowledge_hub.html").read_text(encoding="utf-8")
    assert 'href="#start-here"' not in html and 'href="#learning-path"' in html
    assert "Repository Understanding Workflow" in html


def test_onboarding_writes_discovered_relationships_to_artifacts(tmp_path):
    repo = tmp_path / "shop"
    (repo / "src/controllers").mkdir(parents=True)
    (repo / "src/services").mkdir()
    (repo / "src/controllers/orders.py").write_text(
        "from src.services.orders import OrderService\n"
        "class OrderController:\n"
        "    def __init__(self, service: OrderService):\n"
        "        self.service = service\n",
        encoding="utf-8",
    )
    (repo / "src/services/orders.py").write_text(
        "class OrderService:\n    pass\n", encoding="utf-8"
    )
    out = tmp_path / "generated"
    run_onboarding(repo, out, allow_outside=True)

    architecture = json.loads((out / "architecture_map.json").read_text(encoding="utf-8"))
    controller = next(item for item in architecture["components"] if item["name"] == "Controllers")
    assert 0 < controller["confidence"] <= 1
    assert 0 < controller["relevance"] <= 1
    assert 0 < controller["significance"] <= 1
    assert architecture["layers"]
    assert any("src/controllers" in item for item in controller["evidence"])
    assert "src/controllers" in controller["locations"]
    relation = next(
        item for item in architecture["relationships"]
        if item["source"] == "component_controllers"
        and item["target"] == "component_services"
        and item["type"] == "imports"
    )
    assert 0 < relation["confidence"] <= 1
    assert any("src/controllers/orders.py:1" in item for item in relation["evidence"])
    assert any(
        item["source"] == "component_controllers"
        and item["target"] == "component_services"
        and item["type"] == "depends on"
        and any("src/controllers/orders.py:3" in evidence for evidence in item["evidence"])
        for item in architecture["relationships"]
    )
    overview = (out / "system_overview.mmd").read_text(encoding="utf-8")
    assert "component_controllers -->|imports| component_services" in overview
    assert "conceptual" in (out / "execution_flow.mmd").read_text(encoding="utf-8").lower()


def test_large_framework_repository_aggregates_and_supports_module_drilldown(tmp_path):
    repo = tmp_path / "commerce"
    repo.mkdir()
    (repo / "README.md").write_text("# Commerce\n\nA custom commerce application.\n", encoding="utf-8")
    (repo / "composer.json").write_text(json.dumps({
        "require": {"magento/product-community-edition": "^2", "symfony/console": "^7"},
    }), encoding="utf-8")
    packages = (
        [{"name": f"magento/module-{i}", "version": "1"} for i in range(35)]
        + [{"name": f"symfony/component-{i}", "version": "1"} for i in range(17)]
        + [{"name": f"partner/extension-{i}", "version": "1"} for i in range(22)]
    )
    (repo / "composer.lock").write_text(json.dumps({"packages": packages}), encoding="utf-8")
    for index in range(30):
        area = repo / "app" / "code" / "Company" / f"Module{index:02}"
        for layer, name in (("Controller", "OrderController"), ("Service", "OrderService"), ("Observer", "EventObserver")):
            target = area / layer / f"{name}.php"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"<?php\nclass {name} {{}}\n", encoding="utf-8")
    theme = repo / "app/design/frontend/Company/shop"
    theme.mkdir(parents=True)
    (theme / "theme.xml").write_text("<theme/>", encoding="utf-8")
    vendor = repo / "vendor" / "noisy" / "package"
    vendor.mkdir(parents=True)
    (vendor / "composer.json").write_text('{"require":{"bogus/noise":"1"}}', encoding="utf-8")
    (vendor / "NoiseController.php").write_text("<?php class NoiseController {}", encoding="utf-8")
    generated = repo / "generated" / "services"
    generated.mkdir(parents=True)
    (generated / "HugeService.php").write_text("<?php class HugeService {}", encoding="utf-8")

    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)
    repository = json.loads((out / "repository_map.json").read_text(encoding="utf-8"))
    architecture = json.loads((out / "architecture_map.json").read_text(encoding="utf-8"))
    assert "Magento" in repository["frameworks"]
    assert "vendor" in repository["directories"]
    assert not any(item["path"].startswith(("vendor/", "generated/")) for item in repository["files"])
    assert not any(item["name"] == "bogus/noise" for item in repository["dependencies"])
    relevance = architecture["repository_relevance"]
    assert "vendor" in relevance["paths"]["low"]
    assert "generated" in relevance["origins"]["generated"]
    assert len([area for area in relevance["areas"] if area["kind"] == "custom module"]) == 30
    assert not any(component["name"].startswith("Module") for component in architecture["components"])
    assert any(area["kind"] == "theme" for area in relevance["areas"])
    groups = {item["name"]: set(item["packages"]) for item in relevance["dependency_groups"]}
    assert len(groups["magento packages"]) == 36
    assert len(groups["symfony packages"]) == 18
    assert len(groups["partner packages"]) == 22
    assert next(item for item in relevance["dependency_groups"] if item["name"] == "magento packages")["origin"] == "framework"
    assert "bogus/noise" not in set().union(*groups.values())
    assert not any(
        location.startswith(("vendor/", "generated/"))
        for component in architecture["components"] for location in component["locations"]
    )
    for name in ("system_overview.mmd", "subsystem_map.mmd"):
        graph = (out / name).read_text(encoding="utf-8")
        assert len(re.findall(r'^\s+\w+\["', graph, re.MULTILINE)) <= 15
    assert "Custom Modules (30)" in (out / "system_overview.mmd").read_text(encoding="utf-8")
    assert "Module00" in (out / "subsystem_map.mmd").read_text(encoding="utf-8")
    dashboard = (out / "dashboard.html").read_text(encoding="utf-8")
    assert "Project-owned modules and business areas" in dashboard
    assert "Vendor and third-party code" in dashboard
    assert "magento packages" in dashboard and "36 distinct packages" in dashboard
    assert dashboard.index('id="summary"') < dashboard.index('id="dependencies"')
    assert not (out / "module_graph.mmd").exists()

    run_onboarding(repo, out, module_graph="app/code/Company/Module00", allow_outside=True)
    module = (out / "module_graph.mmd").read_text(encoding="utf-8")
    assert "Module00" in module and "Controllers" in module and "Services" in module
    assert "Module01" not in module
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert any(item["name"] == "module_graph.mmd" for item in manifest["artifacts"])
    html = (out / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "<td>Optional diagram focused on the selected module or area.</td>" in html
    with pytest.raises(ValueError, match="Unknown module"):
        run_onboarding(repo, tmp_path / "invalid", module_graph="vendor/noisy/package", allow_outside=True)


def test_monorepo_areas_and_scoped_lockfile_packages_are_distinct(tmp_path):
    repo = tmp_path / "workspace"
    for name in ("checkout", "catalog"):
        area = repo / "packages" / name
        area.mkdir(parents=True)
        (area / "package.json").write_text('{"dependencies":{"shared-lib":"1"}}', encoding="utf-8")
        (area / "index.ts").write_text("export const value = 1;\n", encoding="utf-8")
    dotnet = repo / "services" / "billing" / "src"
    dotnet.mkdir(parents=True)
    (dotnet / "Billing.csproj").write_text("<Project/>", encoding="utf-8")
    (repo / "package-lock.json").write_text(json.dumps({
        "packages": {
            "": {},
            "node_modules/@scope/a": {"version": "1"},
            "node_modules/@scope/b": {"version": "1"},
            "packages/checkout/node_modules/@scope/a": {"version": "2"},
        },
    }), encoding="utf-8")
    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)
    architecture = json.loads((out / "architecture_map.json").read_text(encoding="utf-8"))
    relevance = architecture["repository_relevance"]
    assert {area["name"] for area in relevance["areas"] if area["kind"] == "workspace module"} == {"checkout", "catalog", "billing"}
    assert any(area["path"] == "services/billing" for area in relevance["areas"])
    group = next(group for group in relevance["dependency_groups"] if group["name"] == "@scope packages")
    assert set(group["packages"]) == {"@scope/a", "@scope/b"}
    assert "Workspace Modules (3)" in (out / "system_overview.mmd").read_text(encoding="utf-8")
