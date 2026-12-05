import json

from analyzers.architectural_insights import (
    _learning_path,
    analyze_architectural_insights,
    render_repository_architecture_story,
)
from analyzers.architecture_analyzer import extract_architecture
from analyzers.repository_archetype import analyze_repository_archetype
from analyzers.repository_scan import scan_repository
from models.architecture_model import ArchitectureModel
from skills.onboarding_skill import run_onboarding


def _write(root, files):
    for path, content in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def test_learning_path_preserves_detail_and_structures_lists():
    architecture = ArchitectureModel("test", "application", "")
    entries = [
        {"type": "FastAPI Route", "symbol": "first", "file": "path,one.py"},
        {"type": "Django View", "symbol": "second", "file": "path.py"},
    ]
    hotspots = [{"symbol": "workflow.a", "fan_out": 1}, {"symbol": "workflow.b", "fan_out": 2}]
    steps = _learning_path(None, entries, hotspots, architecture)

    assert steps[0]["detail"] == "Read `first` (path,one.py), `second` (path.py)."
    assert steps[0]["detail_items"] == ["`first` (path,one.py)", "`second` (path.py)"]
    assert steps[1]["detail"] == "Follow `workflow.a`, `workflow.b` into their local dependencies."
    assert steps[1]["detail_items"] == ["`workflow.a`", "`workflow.b`"]
    assert steps[1]["detail_suffix"] == " into their local dependencies."

    single = _learning_path(None, entries[:1], [], architecture)
    assert single[0] == {
        "title": "Start at request entry points", "detail": "Read `first` (path,one.py).",
    }
    assert single[1]["detail"] == "Follow the resolved calls from an entry point into their local dependencies."
    assert "detail_items" not in single[1]


def test_framework_routes_and_resolved_calls_become_execution_flows(tmp_path):
    _write(tmp_path, {
        "requirements.txt": "fastapi\nflask\ndjango\n",
        "app.py": (
            "from fastapi import FastAPI\n"
            "from flask import Flask\n"
            "app = FastAPI()\n"
            "flask_app = Flask(__name__)\n"
            "@app.post('/orders')\n"
            "def create_order():\n"
            "    return validate_order()\n"
            "@flask_app.route('/health')\n"
            "def health():\n"
            "    return check_health()\n"
            "def validate_order():\n"
            "    return persist_order()\n"
            "def persist_order():\n"
            "    return 'saved'\n"
            "def check_health():\n"
            "    return 'ok'\n"
        ),
        "urls.py": (
            "from django.urls import path, re_path as regex_route\n"
            "from django.views.decorators.csrf import csrf_exempt\n"
            "from views import order_view, APIView\n"
            "urlpatterns = [path('orders/', order_view), regex_route(r'^items/(?P<item_id>\\d+)/$', order_view), "
            "path('graphql/', csrf_exempt(APIView.as_view()))]\n"
        ),
        "views.py": (
            "def order_view(request):\n"
            "    return render_order()\n"
            "def render_order():\n"
            "    return 'order'\n"
            "class APIView:\n"
            "    @classmethod\n"
            "    def as_view(cls):\n"
            "        return cls\n"
        ),
    })
    model = scan_repository(tmp_path)
    architecture = extract_architecture(model)
    insights = analyze_architectural_insights(
        model, architecture, analyze_repository_archetype(model),
    )

    route_entries = [item for item in insights.entry_points if "Route" in item["type"] or item["type"] == "Django View"]
    assert {item["type"] for item in route_entries} >= {
        "FastAPI Route", "Flask Route", "Django View",
    }
    assert any(item.get("route") == "/orders" for item in route_entries)
    django_entries = [item for item in route_entries if item["type"] == "Django View"]
    assert any(item.get("route_syntax") == "path" and item["route"] == "orders/" for item in django_entries)
    assert any(item.get("route_syntax") == "regex" and "(?P<item_id>" in item["route"] for item in django_entries)
    assert any(item.get("route") == "graphql/" and item["symbol"] == "views.APIView" for item in django_entries)
    assert any(
        flow["entry_point"]["symbol"].endswith("create_order")
        and [step["symbol"].rsplit(".", 1)[-1] for step in flow["steps"]]
        == ["create_order", "validate_order", "persist_order"]
        for flow in insights.execution_flows
    )
    assert any("static call evidence" in flow["narrative"] for flow in insights.execution_flows)


def test_python_cli_script_and_job_entry_points_are_discovered(tmp_path):
    _write(tmp_path, {
        "pyproject.toml": "[project]\nname = 'worker'\n",
        "cli.py": (
            "import argparse\n"
            "def main():\n"
            "    parser = argparse.ArgumentParser()\n"
            "    parser.parse_args()\n"
            "if __name__ == '__main__':\n"
            "    main()\n"
        ),
        "commands.py": (
            "from click import command\n"
            "@command()\n"
            "def inspect_repo():\n"
            "    return summarize()\n"
            "def summarize():\n"
            "    return 'done'\n"
        ),
        "typer_cli.py": (
            "from typer import Typer\n"
            "app = Typer()\n"
            "@app.command()\n"
            "def publish():\n"
            "    return 0\n"
        ),
        "jobs.py": (
            "from celery import shared_task\n"
            "from rq import job\n"
            "@shared_task\n"
            "def refresh_index():\n"
            "    return 1\n"
            "@job\n"
            "def export_report():\n"
            "    return 1\n"
            "@scheduler.scheduled_job('interval', minutes=5)\n"
            "def refresh_cache():\n"
            "    return 1\n"
        ),
    })
    model = scan_repository(tmp_path)
    insights = analyze_architectural_insights(
        model, extract_architecture(model), analyze_repository_archetype(model),
    )
    entries = {(item["type"], item["framework"]) for item in insights.entry_points}

    assert ("CLI Command", "argparse") in entries
    assert ("CLI Command", "Click") in entries
    assert ("CLI Command", "Typer") in entries
    assert ("Python Script", "Python") in entries
    assert ("Background Job", "Celery") in entries
    assert ("Background Job", "RQ") in entries
    assert ("Scheduled Job", "Scheduler") in entries
    story = render_repository_architecture_story(
        model, extract_architecture(model), analyze_repository_archetype(model), insights,
    )
    assert "commands, execution paths, and supporting utilities" in story
    assert any(
        flow["entry_point"]["symbol"].endswith("inspect_repo")
        and [step["symbol"].rsplit(".", 1)[-1] for step in flow["steps"]]
        == ["inspect_repo", "summarize"]
        for flow in insights.execution_flows
    )


def test_test_fixture_routes_and_calls_are_not_production_architecture(tmp_path):
    _write(tmp_path, {
        "requirements.txt": "fastapi\n",
        "app.py": (
            "from fastapi import FastAPI\n"
            "app = FastAPI()\n"
            "@app.get('/real')\n"
            "def real_route():\n"
            "    return core()\n"
            "def core():\n"
            "    return 'ok'\n"
        ),
        "tests/test_fixture_routes.py": (
            "from fastapi import FastAPI\n"
            "app = FastAPI()\n"
            "@app.get('/fake')\n"
            "def fake_route():\n"
            "    return test_helper()\n"
            "def test_helper():\n"
            "    return 'fixture'\n"
        ),
    })
    model = scan_repository(tmp_path)
    insights = analyze_architectural_insights(
        model, extract_architecture(model), analyze_repository_archetype(model),
    )

    assert {item["route"] for item in insights.entry_points if item.get("route")} == {"/real"}
    assert all(not item["file"].startswith("tests/") for item in insights.entry_points)
    assert all(not item["file"].startswith("tests/") for item in insights.hotspots)
    assert all(
        not step["file"].startswith("tests/")
        for flow in insights.execution_flows for step in flow["steps"]
    )


def test_end_to_end_architectural_artifacts_story_and_hub(tmp_path):
    repo = tmp_path / "checkout"
    _write(repo, {
        "README.md": "# Checkout API\n\nA FastAPI service for checkout.\n",
        "requirements.txt": "fastapi\n",
        "app.py": (
            "from fastapi import FastAPI\n"
            "app = FastAPI()\n"
            "@app.post('/checkout')\n"
            "def checkout():\n"
            "    return checkout_service()\n"
            "def checkout_service():\n"
            "    validate_order()\n"
            "    return persist_order()\n"
            "def validate_order():\n"
            "    return True\n"
            "def persist_order():\n"
            "    return 'saved'\n"
        ),
    })
    out = tmp_path / "out"
    result = run_onboarding(repo, out, allow_outside=True)

    expected = {
        "entry_points.json", "architectural_hotspots.json", "execution_flows.json",
        "architectural_flows.json", "call_flow_report.md", "repository_story.md",
    }
    assert expected <= {item.name for item in result.artifacts}
    entry_points = json.loads((out / "entry_points.json").read_text())
    hotspots = json.loads((out / "architectural_hotspots.json").read_text())
    flows = json.loads((out / "execution_flows.json").read_text())
    architectural_flows = json.loads((out / "architectural_flows.json").read_text())
    hub = json.loads((out / "knowledge_hub.json").read_text())
    assert architectural_flows
    assert any(item["type"] == "FastAPI Route" for item in entry_points["entry_points"])
    assert any("fan-out" in item["reason"] for item in hotspots["hotspots"])
    assert any("checkout_service" in flow["narrative"] for flow in flows["flows"])
    assert sum(flow["family_size"] for flow in architectural_flows) == len(flows["flows"])
    assert architectural_flows == hub["architecture"]["architectural_flows"]
    assert all({
        "title", "purpose", "representative_path", "activities", "evidence_paths",
        "flow_family_id", "family_size", "common_prefix", "unique_suffixes", "confidence",
    } <= set(flow) for flow in architectural_flows)
    assert {
        "entry_points", "critical_components", "architectural_hotspots",
        "resolved_execution_flows",
        "dependency_overview", "suggested_learning_path",
    } <= set(hub["architecture"])
    html = (out / "knowledge_hub.html").read_text()
    assert all(section in html for section in {
        "Entry Points", "Critical Components", "Architectural Hotspots",
        "Main Execution Flows", "Suggested Learning Path",
    })
    assert html.index("<h2>Entry Points</h2>") < html.index("<h2>Architectural Flows</h2>")
    assert html.index("<h2>Architectural Flows</h2>") < html.index("<h2>Main Execution Flows</h2>")
    assert "Representative path:" in html
    artifact = (out / "architectural_flows.json").read_bytes()
    run_onboarding(repo, out, allow_outside=True)
    assert (out / "architectural_flows.json").read_bytes() == artifact
    assert "Architectural Overview" in (out / "repository_story.md").read_text()
    assert "checkout_service" in (out / "call_flow_report.md").read_text()
