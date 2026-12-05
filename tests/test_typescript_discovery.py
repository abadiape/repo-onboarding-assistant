import json
import shutil
from pathlib import Path

from analyzers.repository_scan import scan_repository
from analyzers.route_facts import extract_route_facts
from skills.onboarding_skill import run_onboarding


FIXTURES = Path(__file__).parent / "fixtures"


def _copy_fixture(tmp_path: Path, name: str) -> Path:
    target = tmp_path / name
    shutil.copytree(FIXTURES / name, target)
    return target


def test_express_routes_router_prefixes_and_bootstrap_are_discovered(tmp_path):
    repo = _copy_fixture(tmp_path, "typescript-express")
    model = scan_repository(repo)
    facts = extract_route_facts(model.relationships, {item.id: item for item in model.symbols})

    assert {
        (fact.route_path, fact.http_methods, fact.handler_name.rsplit(".", 1)[-1])
        for fact in facts
    } == {
        ("/api/users", ("GET",), "listUsers"),
        ("/api/users", ("POST",), "createUser"),
        ("/api/health", ("GET",), "healthCheck"),
        ("/status", ("GET",), "status"),
    }
    assert "src/main.ts" in model.entry_points
    bootstrap = next(
        item for item in model.relationships
        if item.relationship_type == "BOOTSTRAPS_APPLICATION"
    )
    assert bootstrap.framework_metadata["framework"] == "express"
    assert bootstrap.evidence[0].path == "src/main.ts"
    assert bootstrap.evidence[0].line == 20
    assert model.framework_resolution["frameworks"]["express"]["relationship_count"] > 0
    route_relationships = [
        item for item in model.relationships
        if item.relationship_type == "HANDLES_ROUTE"
        and item.framework_metadata.get("framework") == "express"
    ]
    assert all(
        item.evidence[0].path == "src/main.ts"
        and item.evidence[0].line > 0
        and item.evidence[0].detector == "typescript-express-static-v1"
        for item in route_relationships
    )

    output = tmp_path / "express-output"
    run_onboarding(repo, output, allow_outside=True)
    hub = json.loads((output / "knowledge_hub.json").read_text(encoding="utf-8"))
    assert any(
        item.get("route") == "/api/users" and item["symbol"].endswith("listUsers")
        for item in hub["architecture"]["entry_points"]
    )
    assert any("GET /api/users" in item["detail"] for item in hub["learning_path"])
    html = (output / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "Detected API routes" in html and "/api/users" in html


def test_express_dependency_is_visible_without_inventing_relationships(tmp_path):
    (tmp_path / "package.json").write_text(
        json.dumps({"dependencies": {"express": "^4.21.0"}}), encoding="utf-8"
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.ts").write_text(
        "export const ready = true;\n", encoding="utf-8"
    )

    model = scan_repository(tmp_path)
    assert "Express" in model.frameworks
    assert model.framework_resolution["detected_frameworks"] == ["express"]
    summary = model.framework_resolution["frameworks"]["express"]
    assert summary["detection_signals"] == ["dependencies"]
    assert summary["relationship_count"] == 0

    output = tmp_path / "output"
    run_onboarding(tmp_path, output, allow_outside=True)
    hub = json.loads((output / "knowledge_hub.json").read_text(encoding="utf-8"))
    group = hub["framework_relationships"]["frameworks"]["express"]
    assert group["relationship_count"] == 0
    assert group["items"] == []
    html = (output / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "Framework signals were detected, but no supported declarations were found." in html
    assert "No supported framework or registration conventions were detected." not in html


def test_javascript_express_routes_resolve_local_esm_router_mounts(tmp_path):
    repo = _copy_fixture(tmp_path, "javascript-express")
    model = scan_repository(repo)
    facts = extract_route_facts(
        model.relationships, {item.id: item for item in model.symbols}
    )

    assert {
        (fact.route_path, fact.http_methods, fact.source_file)
        for fact in facts
    } == {
        ("/", ("GET",), "src/app.js"),
        ("/api/v1", ("GET",), "src/api/index.js"),
        ("/api/v1/emojis", ("GET",), "src/api/emojis.js"),
    }
    assert all(
        fact.handler_name.rsplit(".", 1)[-1].startswith("anonymous_get_")
        for fact in facts
    )
    assert not any(symbol.path == "src/utils.js" for symbol in model.symbols)
    route_relationships = [
        item for item in model.relationships
        if item.relationship_type == "HANDLES_ROUTE"
        and item.framework_metadata.get("resolver_id") == "javascript-express-static-v1"
    ]
    assert len(route_relationships) == 3
    assert {item.evidence[0].path for item in route_relationships} == {
        "src/app.js", "src/api/index.js", "src/api/emojis.js",
    }
    assert all(
        item.evidence[0].line > 0
        and item.evidence[0].detector == "javascript-express-static-v1"
        for item in route_relationships
    )
    bootstraps = [
        item for item in model.relationships
        if item.relationship_type == "BOOTSTRAPS_APPLICATION"
        and item.framework_metadata.get("framework") == "express"
    ]
    assert len(bootstraps) == 1
    bootstrap = bootstraps[0]
    assert bootstrap.evidence[0].path == "src/index.js"
    assert bootstrap.target_id in {item.id for item in model.symbols}
    summary = model.framework_resolution["frameworks"]["express"]
    assert summary["relationship_count"] > 0
    assert "javascript-express-static-v1" in summary["resolver_ids"]

    output = tmp_path / "javascript-express-output"
    run_onboarding(repo, output, allow_outside=True)
    hub = json.loads((output / "knowledge_hub.json").read_text(encoding="utf-8"))
    assert any(
        item.get("route") == "/api/v1/emojis"
        for item in hub["architecture"]["entry_points"]
    )
    html = (output / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "/api/v1/emojis" in html
    assert "Application Entry Point" in html


def test_nest_modules_controllers_providers_and_routes_reach_onboarding_and_hub(tmp_path):
    repo = _copy_fixture(tmp_path, "typescript-nestjs")
    model = scan_repository(repo)
    relationships = [
        item for item in model.relationships
        if item.framework_metadata.get("framework") == "nestjs"
    ]

    memberships = {
        (item.relationship_type, item.framework_metadata.get("member_name"), item.target_id)
        for item in relationships
        if item.relationship_type in {"DECLARES_CONTROLLER", "DECLARES_PROVIDER"}
    }
    assert {item[0:2] for item in memberships} == {
        ("DECLARES_CONTROLLER", "UsersController"),
        ("DECLARES_PROVIDER", "UsersService"),
    }
    assert all(not target.startswith("unresolved:") for _, _, target in memberships)
    route_relationship = next(
        item for item in relationships if item.relationship_type == "HANDLES_ROUTE"
    )
    assert route_relationship.evidence[0].path == "src/users.controller.ts"
    assert route_relationship.evidence[0].line > 0
    assert route_relationship.evidence[0].detector == "typescript-nestjs-decorator-v1"

    output = tmp_path / "output"
    run_onboarding(repo, output, allow_outside=True)
    hub = json.loads((output / "knowledge_hub.json").read_text(encoding="utf-8"))
    entries = hub["architecture"]["entry_points"]
    routes = {
        (item["route"], tuple(item["http_methods"]), item["symbol"].rsplit(".", 1)[-1])
        for item in entries if item.get("framework") == "nestjs" and item.get("route")
    }
    assert routes == {
        ("/users", ("GET",), "findAll"),
        ("/users/:id", ("POST",), "create"),
    }
    assert {
        item["type"] for item in entries
        if item.get("framework") == "nestjs"
    } >= {"NestJS Controller", "NestJS Module", "NestJS Provider", "Application Entry Point"}
    assert all(
        item.get("source_line") and item.get("discovery_mechanism")
        for item in entries
        if item.get("framework") == "nestjs"
    )
    assert any("GET /users" in item["detail"] for item in hub["learning_path"])
    follow_entry = next(
        item for item in hub["onboarding_experience"]["learning_path"]
        if item["title"] == "Follow an entry point"
    )
    assert any(
        declaration in follow_entry["objective"]
        for declaration in ("GET /users", "POST /users/:id")
    )
    framework_items = hub["framework_relationships"]["frameworks"]["nestjs"]["items"]
    assert {item["relationship_type"] for item in framework_items} >= {
        "HANDLES_ROUTE", "IS_MODULE", "IS_CONTROLLER", "IS_PROVIDER",
        "DECLARES_CONTROLLER", "DECLARES_PROVIDER", "BOOTSTRAPS_APPLICATION",
    }
    html = (output / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "NestJS Controller" in html
    assert "UsersService" in html
    assert "/users/:id" in html
    assert 'href="#arch-entry-points">Explore all detected routes</a>' in html
    assert 'id="arch-entry-points"' in html
    core_abstractions = next(
        item for item in hub["technical_topics"] if item["title"] == "Core Abstractions"
    )
    assert "AppModule" in core_abstractions["description"]
    assert "UsersController" in core_abstractions["description"]
    assert "UsersService" in core_abstractions["description"]
    assert "GET /users" in core_abstractions["description"]
    assert "Core Abstractions" in html and "GET /users" in html
    lifecycle = next(
        item for item in hub["technical_topics"] if item["title"] == "Request Lifecycle"
    )
    assert lifecycle["description"] == (
        "Distributed tracing: Follow requests across services and understand how they flow "
        "through your system. (README.md:5)"
    )
    assert "Distributed tracing: Follow requests" in html
    assert "(README.md:5)" in html


def test_additional_typescript_entrypoint_filename_conventions_are_retained(tmp_path):
    for path in (
        "main.ts", "server.ts", "app.ts", "bootstrap.ts",
        "src/main.ts", "src/server.ts", "src/app.ts", "src/bootstrap.ts",
    ):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("export {};\n", encoding="utf-8")

    model = scan_repository(tmp_path)

    assert set(model.entry_points) >= {
        "main.ts", "server.ts", "app.ts", "bootstrap.ts",
        "src/main.ts", "src/server.ts", "src/app.ts", "src/bootstrap.ts",
    }
