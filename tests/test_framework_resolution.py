import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyzers.architecture_analyzer import extract_architecture
from analyzers.repository_scan import scan_repository
from models.models import RepositoryModel
from models.symbols import Relationship
from skills.onboarding_skill import run_onboarding


FIXTURE = Path(__file__).parent / "fixtures" / "framework_repo"


def _framework_relations(model, framework, kind=None):
    return [
        item for item in model.relationships
        if item.framework_metadata.get("framework") == framework
        and (kind is None or item.relationship_type == kind)
    ]


def test_framework_resolvers_preserve_static_evidence_and_uncertainty():
    model = scan_repository(FIXTURE)
    assert {
        framework: summary["detection_signals"]
        for framework, summary in model.framework_resolution["frameworks"].items()
    } == {
        "django": ["imports"],
        "fastapi": ["imports"],
        "flask": ["imports"],
        "pytest": ["imports"],
        "static-registration": ["named declarations"],
    }
    symbols = {item.id: item for item in model.symbols}
    by_name = {item.qualified_name: item for item in model.symbols}

    routes = _framework_relations(model, "fastapi", "HANDLES_ROUTE")
    health = next(item for item in routes if symbols[item.source_id].qualified_name.endswith(".health"))
    assert health.target_id.startswith("python:route:fastapi_app.py:")
    assert health.framework_metadata["route"] == "/health"
    assert health.framework_metadata["http_methods"] == ["GET"]
    assert health.direct_observation and health.confidence == 1.0
    assert health.evidence[0].path == "fastapi_app.py"
    assert health.evidence[0].line > 0
    assert health.evidence[0].detector == "python-fastapi-static-v1"

    computed = next(item for item in routes if symbols[item.source_id].qualified_name.endswith(".computed_path"))
    assert computed.framework_metadata["route"] is None
    assert computed.framework_metadata["resolution_status"] == "partial"
    assert not any(symbols[item.source_id].qualified_name.endswith(".similarly_named_method")
                   for item in routes)
    imported_router = next(
        item for item in routes
        if symbols[item.source_id].qualified_name.endswith(".imported_handler")
    )
    assert imported_router.framework_metadata["receiver_resolution_status"] == "unresolved"
    assert any(item.source_id == "unresolved:python:imported_api"
               for item in _framework_relations(model, "fastapi", "DECLARES_ROUTE"))
    assert any(item.relationship_type == "INCLUDES_ROUTER" for item in _framework_relations(model, "fastapi"))
    provider = next(
        item for item in _framework_relations(model, "fastapi", "DEPENDS_ON_PROVIDER")
        if item.framework_metadata.get("provider") == "service_provider"
    )
    assert provider.target_id == by_name["services.provide"].id
    assert provider.framework_metadata["parameter"] == "service"
    body_call = by_name["fastapi_app.body_dependency_call"]
    assert not any(item.source_id == body_call.id
                   for item in _framework_relations(model, "fastapi", "DEPENDS_ON_PROVIDER"))
    assert any(
        item.target_id == "unresolved:python:external_provider"
        for item in _framework_relations(model, "fastapi", "DEPENDS_ON_PROVIDER")
    )
    assert any(
        item.framework_metadata.get("resolution_status") == "ambiguous"
        and item.target_id == "unresolved:python:Clash"
        for item in _framework_relations(model, "fastapi", "DEPENDS_ON_PROVIDER")
    )

    flask_routes = _framework_relations(model, "flask", "HANDLES_ROUTE")
    hello = next(item for item in flask_routes if symbols[item.source_id].qualified_name.endswith(".hello"))
    assert hello.framework_metadata["http_methods"] == ["GET", "POST"]
    assert hello.framework_metadata["route"] == "/hello"
    registrations = _framework_relations(model, "flask", "REGISTERS_COMPONENT")
    assert any(item.target_id.startswith("python:framework-object:flask_app.py:blueprint:")
               for item in registrations)
    assert any(item.framework_metadata["resolution_status"] == "unresolved"
               for item in registrations)

    django_routes = _framework_relations(model, "django", "HANDLES_ROUTE")
    assert any(item.source_id == by_name["views.index"].id
               and item.framework_metadata["route_name"] == "home"
               and item.framework_metadata["route_syntax"] == "path" for item in django_routes)
    assert any(item.source_id == by_name["views.ItemView"].id
               and item.framework_metadata["route"] == "^items/$"
               and item.framework_metadata["route_syntax"] == "regex" for item in django_routes)
    assert any(item.relationship_type == "INCLUDES_ROUTER"
               and item.target_id == by_name["api_urls"].id for item in _framework_relations(model, "django"))
    assert all(item.framework_metadata["declaration_kind"] == "url_pattern"
               for kind in ("DECLARES_ROUTE", "HANDLES_ROUTE", "INCLUDES_ROUTER")
               for item in _framework_relations(model, "django", kind))
    assert len(_framework_relations(model, "django", "DECLARES_ROUTE")) == 5
    assert any(item.source_id == "unresolved:python:ViewAlias"
               and item.framework_metadata["resolution_status"] == "ambiguous"
               for item in django_routes)
    settings_relation = next(
        item for item in _framework_relations(model, "django", "CONFIGURES_URLCONF")
    )
    assert settings_relation.source_id == by_name["settings"].id
    assert settings_relation.target_id == by_name["urls"].id
    assert settings_relation.framework_metadata["activation"] == "unknown"

    pytest_relations = _framework_relations(model, "pytest")
    fixtures = [item for item in pytest_relations if item.relationship_type == "USES_FIXTURE"]
    assert any(item.target_id == by_name["tests.fixture_examples.repository"].id for item in fixtures)
    assert any(item.target_id == "unresolved:python:unknown_fixture" for item in fixtures)
    assert any(item.target_id == by_name["tests.fixture_examples.alternate_database"].id for item in fixtures)
    assert any(item.source_id == by_name["tests.fixture_alias_consumer.test_imported_fixture_alias"].id
               and item.target_id == by_name["tests.fixture_examples.database"].id
               for item in fixtures)
    assert any(item.source_id == by_name["tests.fixture_examples.repository"].id
               and item.target_id == by_name["tests.fixture_examples.database"].id
               for item in pytest_relations if item.relationship_type == "DEPENDS_ON_PROVIDER")
    parameterization = next(item for item in pytest_relations
                            if item.relationship_type == "PARAMETRIZES_TEST")
    assert parameterization.framework_metadata["parameter_names"] == ["value"]
    assert parameterization.framework_metadata["case_count"] == 2
    assert not any(item.source_id == by_name["tests.fixture_examples.ordinary_function"].id
                   for item in pytest_relations)

    registrations = _framework_relations(model, "static-registration")
    assert any(item.relationship_type == "BINDS_IMPLEMENTATION"
               and item.source_id == by_name["services.Abstraction"].id
               and item.target_id == by_name["services.Service"].id for item in registrations)
    registered = [
        item for item in registrations
        if item.relationship_type == "REGISTERS_COMPONENT"
        and item.target_id == by_name["services.Service"].id
    ]
    assert len(registered) == 1
    assert len(registered[0].evidence) == 2
    assert any(item.target_id == "unresolved:python:missing_provider" for item in registrations)
    assert not any(item.evidence[0].extract.startswith("unrelated.add") for item in registrations)
    assert not any(item.framework_metadata.get("component") == "factory()"
                   for item in registrations)

    assert model.framework_resolution["detected_frameworks"] == ["django", "fastapi", "flask", "pytest"]
    assert "static-registration" in model.framework_resolution["detected_conventions"]
    assert model.framework_resolution["frameworks"]["fastapi"]["ambiguous_count"] > 0
    assert RepositoryModel.from_dict(model.to_dict()).to_dict() == model.to_dict()
    assert Relationship("a", "b", "C", 0.5, True).framework_metadata == {}
    assert RepositoryModel.from_dict({"repository_name": "legacy"}).framework_resolution == {}

    repeated = scan_repository(FIXTURE)
    assert [item.to_dict() if hasattr(item, "to_dict") else item.__dict__ for item in model.relationships] == [
        item.to_dict() if hasattr(item, "to_dict") else item.__dict__ for item in repeated.relationships
    ]


def test_django_resolves_known_wrapped_views_without_guessing_other_wrappers(tmp_path):
    (tmp_path / "views.py").write_text(
        "class GraphQLView:\n    @classmethod\n    def as_view(cls, **kwargs):\n        return cls\n"
        "def endpoint(request):\n    return None\n", encoding="utf-8",
    )
    (tmp_path / "urls.py").write_text(
        "from django.urls import path\n"
        "from django.views.decorators.csrf import csrf_exempt as exempt\n"
        "from views import GraphQLView, endpoint\n"
        "urlpatterns = [\n"
        "    path('graphql/', exempt(GraphQLView.as_view(schema=object()))),\n"
        "    path('endpoint/', exempt(endpoint)),\n"
        "    path('unknown/', custom_wrapper(endpoint)),\n"
        "    path('dynamic/', exempt(endpoint, other)),\n"
        "]\n", encoding="utf-8",
    )
    (tmp_path / "shadowed.py").write_text(
        "from django.urls import path\n"
        "from django.views.decorators.csrf import csrf_exempt as exempt\n"
        "from views import endpoint\n"
        "exempt = other\n"
        "urlpatterns = [path('shadowed/', exempt(endpoint))]\n", encoding="utf-8",
    )
    (tmp_path / "ambiguous.py").write_text(
        "from django.urls import path\n"
        "from django.views.decorators.csrf import csrf_exempt\n"
        "from views import GraphQLView\n"
        "from elsewhere import GraphQLView\n"
        "urlpatterns = [path('ambiguous/', csrf_exempt(GraphQLView.as_view()))]\n",
        encoding="utf-8",
    )
    model = scan_repository(tmp_path)
    routes = {
        item.framework_metadata["route"]: item
        for item in _framework_relations(model, "django", "HANDLES_ROUTE")
    }
    by_name = {item.qualified_name: item.id for item in model.symbols}
    assert routes["graphql/"].source_id == by_name["views.GraphQLView"]
    assert routes["endpoint/"].source_id == by_name["views.endpoint"]
    assert routes["graphql/"].framework_metadata["resolution_status"] == "resolved"
    assert routes["graphql/"].framework_metadata["view_wrapper"] == "django.views.decorators.csrf.csrf_exempt"
    assert "exempt(GraphQLView.as_view" in routes["graphql/"].evidence[0].extract
    for path in ("unknown/", "dynamic/", "shadowed/"):
        assert routes[path].source_id.startswith("unresolved:python:")
        assert routes[path].framework_metadata["resolution_status"] != "resolved"
    assert routes["ambiguous/"].framework_metadata["resolution_status"] == "ambiguous"


def test_django_route_declaration_status_is_independent_of_target_resolution(tmp_path):
    (tmp_path / "djcontact").mkdir()
    (tmp_path / "sendemail").mkdir()
    (tmp_path / "djcontact" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "djcontact" / "settings.py").write_text(
        'ROOT_URLCONF = "djcontact.urls"\n',
        encoding="utf-8",
    )
    (tmp_path / "djcontact" / "urls.py").write_text(
        "from django.contrib import admin\n"
        "from django.urls import include, path\n"
        "\n"
        "urlpatterns = [\n"
        '    path("admin/", admin.site.urls),\n'
        '    path("", include("sendemail.urls")),\n'
        "]\n",
        encoding="utf-8",
    )
    (tmp_path / "sendemail" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "sendemail" / "urls.py").write_text(
        "from django.urls import path\n"
        "from .views import emailView, successView\n"
        "\n"
        "urlpatterns = [\n"
        '    path("send/", emailView),\n'
        '    path("success/", successView),\n'
        "]\n",
        encoding="utf-8",
    )
    (tmp_path / "sendemail" / "views.py").write_text(
        "def emailView(request):\n"
        "    return None\n"
        "\n"
        "def successView(request):\n"
        "    return None\n",
        encoding="utf-8",
    )

    model = scan_repository(tmp_path)
    django_relations = _framework_relations(model, "django")
    admin_declaration = next(
        item for item in django_relations
        if item.relationship_type == "DECLARES_ROUTE"
        and item.framework_metadata["route"] == "admin/"
    )
    admin_handler = next(
        item for item in django_relations
        if item.relationship_type == "HANDLES_ROUTE"
        and item.framework_metadata["route"] == "admin/"
    )
    empty_declaration = next(
        item for item in django_relations
        if item.relationship_type == "DECLARES_ROUTE"
        and item.framework_metadata["route"] == ""
    )
    empty_include = next(
        item for item in django_relations
        if item.relationship_type == "INCLUDES_ROUTER"
        and item.framework_metadata["route"] == ""
    )

    assert admin_declaration.source_id == next(
        item.id for item in model.symbols if item.qualified_name == "djcontact.urls"
    )
    assert admin_declaration.target_id.startswith("python:route:djcontact/urls.py:")
    assert admin_declaration.confidence == 1.0
    assert admin_declaration.direct_observation
    assert admin_declaration.framework_metadata["resolution_status"] == "resolved"
    assert admin_handler.source_id == "unresolved:python:django.contrib.admin.site.urls"
    assert admin_handler.target_id == admin_declaration.target_id
    assert admin_handler.confidence == 0.6
    assert admin_handler.direct_observation
    assert admin_handler.framework_metadata["resolution_status"] == "unresolved"

    assert empty_declaration.framework_metadata["resolution_status"] == "resolved"
    assert empty_include.framework_metadata["resolution_status"] == "resolved"
    assert empty_declaration.framework_metadata["route"] == ""
    assert empty_include.framework_metadata["route"] == ""
    assert len(django_relations) == 9
    assert model.framework_resolution["frameworks"]["django"]["unresolved_count"] == 1
    assert model.framework_resolution["frameworks"]["django"]["ambiguous_count"] == 0
    assert model.framework_resolution["frameworks"]["django"]["partial_count"] == 0

    serialized = model.to_dict()
    assert any(
        relation["relationship_type"] == "DECLARES_ROUTE"
        and relation["framework_metadata"].get("route") == ""
        for relation in serialized["relationships"]
    )
    assert any(
        relation["relationship_type"] == "INCLUDES_ROUTER"
        and relation["framework_metadata"].get("route") == ""
        for relation in serialized["relationships"]
    )


def test_flask_module_qualified_blueprint_registration(tmp_path):
   (tmp_path / "application").mkdir(parents=True)
   (tmp_path / "application" / "__init__.py").write_text(
       "from flask import Flask\n"
       "def create_app():\n"
       "    app = Flask(__name__)\n"
       "    from .home import home\n"
       "    app.register_blueprint(home.home_blueprint)\n"
       "    app.register_blueprint(home.missing_blueprint)\n"
       "    app.register_blueprint(make_blueprint())\n"
       "    return app\n",
       encoding="utf-8",
   )
   (tmp_path / "application" / "home.py").write_text(
       "from flask import Blueprint\n"
       "home_blueprint = Blueprint(\"home\", __name__)\n"
       "@home_blueprint.route(\"/\")\n"
       "def home():\n"
       "    return \"home\"\n",
       encoding="utf-8",
   )

   model = scan_repository(tmp_path)
   registrations = _framework_relations(model, "flask", "REGISTERS_COMPONENT")
   resolved = [
       item for item in registrations
       if item.framework_metadata.get("observed_target") == "home.home_blueprint"
   ]
   assert len(resolved) == 1
   assert resolved[0].target_id.startswith(
       "python:framework-object:application/home.py:home_blueprint:"
   )
   assert resolved[0].framework_metadata["resolution_status"] == "resolved"
   assert resolved[0].framework_metadata["receiver_resolution_status"] == "resolved"
   assert resolved[0].framework_metadata["resolution_strategy"] == "local-module-alias-and-framework-object"
   assert resolved[0].evidence[0].path == "application/__init__.py"

   unresolved = {
       item.framework_metadata.get("observed_target"): item
       for item in registrations
   }
   assert unresolved["home.missing_blueprint"].target_id == "unresolved:python:home.missing_blueprint"
   assert unresolved["home.missing_blueprint"].framework_metadata["resolution_status"] == "unresolved"
   assert unresolved["make_blueprint"].target_id == "unresolved:python:make_blueprint"


def test_flask_module_qualified_blueprint_is_ambiguous(tmp_path):
   (tmp_path / "application").mkdir(parents=True)
   (tmp_path / "application" / "__init__.py").write_text(
       "from flask import Flask\n"
       "def create_app():\n"
       "    app = Flask(__name__)\n"
       "    from .home import home\n"
       "    app.register_blueprint(home.home_blueprint)\n",
       encoding="utf-8",
   )
   (tmp_path / "application" / "home.py").write_text(
       "from flask import Blueprint\n"
       "home_blueprint = Blueprint(\"home\", __name__)\n"
       "home_blueprint = Blueprint(\"home2\", __name__)\n",
       encoding="utf-8",
   )

   model = scan_repository(tmp_path)
   registrations = _framework_relations(model, "flask", "REGISTERS_COMPONENT")
   registration = next(
       item for item in registrations
       if item.framework_metadata.get("observed_target") == "home.home_blueprint"
   )
   assert registration.target_id == "unresolved:python:home.home_blueprint"
   assert registration.framework_metadata["resolution_status"] == "ambiguous"
   candidate_ids = registration.framework_metadata["candidate_target_ids"]
   assert candidate_ids == sorted(candidate_ids)
   assert len(candidate_ids) == 2


def test_framework_payload_ui_and_architecture_remain_bounded(tmp_path):
    model = scan_repository(FIXTURE)
    architecture = extract_architecture(model)
    assert all(
        "USES_FIXTURE" not in path["relationship_types"]
        for flow in architecture.execution_flows
        for path in flow.get("paths", [])
    )

    output = tmp_path / "output"
    run_onboarding(FIXTURE, output, allow_outside=True)
    knowledge = (output / "repository_knowledge.json").read_bytes()
    artifact = json.loads(knowledge)
    assert json.loads((output / "repository_symbols.json").read_text()) == {"symbols": artifact["symbols"]}
    assert artifact["framework_resolution"]["detected_frameworks"]
    assert artifact["framework_relationships"]
    assert artifact["framework_relationships_by_type"]["HANDLES_ROUTE"]
    assert artifact["unresolved_framework_relationships"]
    assert artifact["partial_framework_relationships"]

    hub = json.loads((output / "knowledge_hub.json").read_text(encoding="utf-8"))
    fastapi_hub = hub["framework_relationships"]["frameworks"]["fastapi"]
    assert len(fastapi_hub["items"]) == fastapi_hub["relationship_count"]
    html = (output / "knowledge_hub.html").read_text(encoding="utf-8")
    assert 'id="framework-relationships"' in html
    assert "Static syntax and bounded convention evidence only" in html
    assert "external_provider" in html
    assert "Skipped dynamic urlpatterns" in html
    assert "relationships across" in html
    assert "additional relationships omitted" not in html

    dashboard = (output / "dashboard.html").read_text(encoding="utf-8")
    assert 'href="#framework-relationships"' in dashboard
    assert 'href="knowledge_hub.html#framework-relationships"' in dashboard


def test_supported_framework_with_no_declarations_and_malformed_syntax(tmp_path):
    (tmp_path / "signals.py").write_text(
        "import fastapi\nfrom django.urls import path\nurlpatterns = build_patterns()\n",
        encoding="utf-8",
    )
    (tmp_path / "broken.py").write_text("from flask import Flask\n@ app.route(\n", encoding="utf-8")
    (tmp_path / "registry.py").write_text(
        "registry = object()\nregistry.register(factory())\n", encoding="utf-8"
    )
    model = scan_repository(tmp_path)
    assert model.framework_resolution["detected_frameworks"] == ["django", "fastapi"]
    assert model.framework_resolution["frameworks"]["fastapi"]["relationship_count"] == 0
    assert model.framework_resolution["diagnostic_warnings"]
    assert model.framework_resolution["diagnostic_warnings"][0]["message"].startswith(
        "Skipped dynamic urlpatterns"
    )
    assert "static-registration" in {
        warning["framework"] for warning in model.framework_resolution["diagnostic_warnings"]
    }
    assert not _framework_relations(model, "flask")


def test_dependency_signal_does_not_invent_framework_relationships(tmp_path):
    (tmp_path / "requirements.txt").write_text("fastapi==1.0\n", encoding="utf-8")
    (tmp_path / "plain.py").write_text("value = 1\n", encoding="utf-8")
    model = scan_repository(tmp_path)
    assert model.framework_resolution["detected_frameworks"] == ["fastapi"]
    assert model.framework_resolution["frameworks"]["fastapi"]["detection_signals"] == ["dependencies"]
    assert model.framework_resolution["frameworks"]["fastapi"]["relationship_count"] == 0
    output = tmp_path / "output"
    run_onboarding(tmp_path, output, allow_outside=True)
    html = (output / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "Framework signals were detected, but no supported declarations were found." in html

    empty_root = tmp_path / "empty"
    empty_root.mkdir()
    (empty_root / "plain.py").write_text("value = 1\n", encoding="utf-8")
    empty_output = tmp_path / "empty-output"
    run_onboarding(empty_root, empty_output, allow_outside=True)
    empty_html = (empty_output / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "No supported framework or registration conventions were detected." in empty_html


def test_php_framework_groups_exclude_test_manifests_and_show_detected_frameworks(tmp_path):
    (tmp_path / "composer.json").write_text(
        json.dumps({"require": {"magento/magento-cloud-metapackage": "^2.4"}}),
        encoding="utf-8",
    )
    fixture_manifest = (
        tmp_path / "dev" / "tests" / "integration" / "_files" / "composer.json"
    )
    fixture_manifest.parent.mkdir(parents=True)
    fixture_manifest.write_text(
        json.dumps({"require": {"symfony/console": "^6.0"}}),
        encoding="utf-8",
    )
    (tmp_path / "index.php").write_text("<?php\n", encoding="utf-8")

    model = scan_repository(tmp_path)

    assert model.frameworks == ["Magento"]
    assert model.framework_resolution["detected_frameworks"] == ["magento"]
    assert model.framework_resolution["frameworks"]["magento"]["relationship_count"] == 0
    assert "symfony" not in model.framework_resolution["frameworks"]

    output = tmp_path / "output"
    run_onboarding(tmp_path, output, allow_outside=True)
    hub = json.loads((output / "knowledge_hub.json").read_text(encoding="utf-8"))
    assert hub["framework_relationships"]["frameworks"]["magento"]["relationship_count"] == 0
    html = (output / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "0 relationships across 1 framework group." in html
    assert "Magento" in html
    assert "No supported framework or registration conventions were detected." not in html
    dashboard = (output / "dashboard.html").read_text(encoding="utf-8")
    assert "0 relationships across 1 group." in dashboard


def test_builtin_detection_signals_include_imports_and_dependencies(tmp_path):
    (tmp_path / "requirements.txt").write_text(
        "django\nfastapi\nflask\npytest\nstatic-registration\n", encoding="utf-8"
    )
    (tmp_path / "signals.py").write_text(
        "import fastapi\nimport flask\nimport pytest\nfrom django.urls import path\n"
        "registry.register(service)\n",
        encoding="utf-8",
    )
    summaries = scan_repository(tmp_path).framework_resolution["frameworks"]
    for framework in ("django", "fastapi", "flask", "pytest"):
        assert summaries[framework]["detection_signals"] == ["imports", "dependencies"]
    assert summaries["static-registration"]["detection_signals"] == [
        "dependencies", "named declarations",
    ]

