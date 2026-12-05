import json

from analyzers.ast.call_resolver import CallConfidence, discover_calls
from analyzers.repository_scan import scan_repository
from models.models import RepositoryModel
from skills.onboarding_skill import run_onboarding


def write_repo(root, files):
    for path, content in files.items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")


def test_call_discovery_scopes_imports_receivers_and_uncertainty(tmp_path):
    write_repo(tmp_path, {
        "lib.py": (
            "def validate(): pass\n"
            "class Base:\n"
            "    def inherited(self): pass\n"
            "class Service(Base):\n"
            "    def execute(self): pass\n"
            "    @classmethod\n"
            "    def build(cls): cls.execute()\n"
            "    def run(self):\n"
            "        self.execute()\n"
            "        self.inherited()\n"
        ),
        "main.py": (
            "import lib as module\n"
            "from lib import validate as check, Service\n"
            "def run(arg):\n"
            "    check()\n"
            "    module.validate()\n"
            "    obj = Service()\n"
            "    obj.execute()\n"
            "    arg.execute()\n"
            "    dynamic_function()\n"
            "    getattr(obj, 'execute')()\n"
            "    def nested():\n"
            "        check()\n"
            "    return nested()\n"
            "def ambiguous():\n"
            "    obj = Service()\n"
            "    obj = unknown()\n"
            "    obj.execute()\n"
            "run(None)\n"
        ),
    })
    model = scan_repository(tmp_path)
    symbols = {symbol.qualified_name: symbol for symbol in model.symbols}
    edges = {(edge.file_path, edge.line_number, edge.callee_name): edge for edge in model.call_edges}
    def check(path, line, name, caller, target, kind, score):
        edge = edges[path, line, name]
        assert edge.caller_id == symbols[caller].id
        assert edge.callee_id == (symbols[target].id if target else None)
        assert (edge.resolution_type, edge.confidence) == (kind, score)

    check("main.py", 4, "check", "main.run", "lib.validate", "imported", 0.8)
    check("main.py", 5, "module.validate", "main.run", "lib.validate", "imported", 0.8)
    check("main.py", 6, "Service", "main.run", "lib.Service", "imported", 0.8)
    check("main.py", 7, "obj.execute", "main.run", "lib.Service.execute", "instance", 0.3)
    check("main.py", 8, "arg.execute", "main.run", None, "unresolved", 0.0)
    check("main.py", 9, "dynamic_function", "main.run", None, "unresolved", 0.0)
    check("main.py", 10, "getattr(obj, 'execute')", "main.run", None, "unresolved", 0.0)
    check("main.py", 10, "getattr", "main.run", None, "unresolved", 0.0)
    check("main.py", 12, "check", "main.run.nested", "lib.validate", "imported", 0.8)
    check("main.py", 13, "nested", "main.run", "main.run.nested", "direct", 1.0)
    check("main.py", 17, "obj.execute", "main.ambiguous", None, "unresolved", 0.0)
    check("main.py", 18, "run", "main", "main.run", "direct", 1.0)
    check("lib.py", 7, "cls.execute", "lib.Service.build", "lib.Service.execute", "classmethod", 1.0)
    check("lib.py", 9, "self.execute", "lib.Service.run", "lib.Service.execute", "instance", 1.0)
    check("lib.py", 10, "self.inherited", "lib.Service.run", "lib.Base.inherited", "instance", 1.0)
    assert RepositoryModel.from_dict(model.to_dict()).to_dict() == model.to_dict()
    assert discover_calls([], [], CallConfidence(exact=0.5)) == []


def test_framework_fixture_annotation_and_shadowing(tmp_path):
    write_repo(tmp_path, {
        "test_service.py": (
            "import pytest\n"
            "class Service:\n"
            "    def execute(self): pass\n"
            "@pytest.fixture\n"
            "def service(): return Service()\n"
            "def test_run(service: Service):\n"
            "    service.execute()\n"
            "def normal(service: Service):\n"
            "    service.execute()\n"
            "def shadowed(Service):\n"
            "    Service()\n"
        )
    })
    model = scan_repository(tmp_path)
    edges = {(e.line_number, e.callee_name): e for e in model.call_edges}
    assert (edges[7, "service.execute"].resolution_type, edges[7, "service.execute"].confidence) == ("framework", 0.6)
    assert (edges[9, "service.execute"].resolution_type, edges[9, "service.execute"].confidence) == ("instance", 0.3)
    assert edges[11, "Service"].callee_id is None


def test_fixture_and_factory_returned_instances_resolve_conservatively(tmp_path):
    write_repo(tmp_path, {
        "service.py": (
            "class Client:\n"
            "    def execute(self): pass\n"
            "def make_client(): return Client()\n"
            "def uncertain(flag):\n"
            "    if flag: return Client()\n"
            "    return None\n"
            "@wrap\n"
            "def decorated_factory(): return Client()\n"
        ),
        "test_app.py": (
            "import pytest\n"
            "from service import Client, make_client, uncertain, decorated_factory\n"
            "@pytest.fixture\n"
            "def client(): return Client()\n"
            "def test_fixture(client): client.execute()\n"
            "def test_reassigned(client):\n"
            "    client = unknown()\n"
            "    client.execute()\n"
            "def normal():\n"
            "    instance = make_client()\n"
            "    instance.execute()\n"
            "def ambiguous():\n"
            "    instance = uncertain(True)\n"
            "    instance.execute()\n"
            "def decorated():\n"
            "    instance = decorated_factory()\n"
            "    instance.execute()\n"
        ),
    })
    model = scan_repository(tmp_path)
    target = next(item.id for item in model.symbols if item.qualified_name == "service.Client.execute")
    edges = {(edge.line_number, edge.callee_name): edge for edge in model.call_edges if edge.file_path == "test_app.py"}
    assert (edges[5, "client.execute"].callee_id, edges[5, "client.execute"].resolution_type) == (target, "framework")
    assert edges[8, "client.execute"].callee_id is None
    assert (edges[11, "instance.execute"].callee_id, edges[11, "instance.execute"].resolution_type) == (target, "instance")
    assert edges[14, "instance.execute"].callee_id is None
    assert edges[17, "instance.execute"].callee_id is None


def test_call_resolution_follows_unambiguous_explicit_reexports(tmp_path):
    write_repo(tmp_path, {
        "pkg/impl.py": "def execute(): pass\n",
        "pkg/bridge.py": "from .impl import execute as action\n",
        "pkg/__init__.py": "from .bridge import action\n",
        "ambiguous/a.py": "def action(): pass\n",
        "ambiguous/b.py": "def action(): pass\n",
        "ambiguous/__init__.py": "from .a import action\nfrom .b import action\n",
        "app.py": (
            "from pkg import action as run\n"
            "from ambiguous import action\n"
            "def call(): run()\n"
            "def shadow(run): run()\n"
            "def uncertain(): action()\n"
        ),
    })
    model = scan_repository(tmp_path)
    target = next(item.id for item in model.symbols if item.qualified_name == "pkg.impl.execute")
    edges = {(edge.line_number, edge.callee_name): edge for edge in model.call_edges if edge.file_path == "app.py"}
    assert (edges[3, "run"].callee_id, edges[3, "run"].resolution_type) == (target, "imported")
    assert edges[4, "run"].callee_id is None
    assert edges[5, "action"].callee_id is None


def test_inherited_resolution_does_not_guess_unknown_or_multiple_bases(tmp_path):
    write_repo(tmp_path, {
        "app.py": (
            "class Base:\n"
            "    def work(self): pass\n"
            "class Other: pass\n"
            "class UnknownFirst(External, Base):\n"
            "    def run(self): self.work()\n"
            "class Multiple(Other, Base):\n"
            "    def run(self): self.work()\n"
            "class LocalOverride(External):\n"
            "    def work(self): pass\n"
            "    def run(self): self.work()\n"
        ),
    })
    edges = {(edge.line_number, edge.callee_name): edge for edge in scan_repository(tmp_path).call_edges}
    assert edges[5, "self.work"].callee_id is None
    assert edges[7, "self.work"].callee_id is None
    assert edges[10, "self.work"].callee_id is not None


def test_call_sites_in_declaration_expressions_and_dynamic_imports(tmp_path):
    write_repo(tmp_path, {
        "app.py": (
            "import importlib\n"
            "def factory(): pass\n"
            "@factory()\n"
            "def decorated(value=factory()):\n"
            "    factory(); factory()\n"
            "    importlib.import_module('other')\n"
            "    return factory()()\n"
        ),
    })
    model = scan_repository(tmp_path)
    symbols = {symbol.qualified_name: symbol.id for symbol in model.symbols}
    edges = model.call_edges
    factory = [edge for edge in edges if edge.callee_name == "factory"]
    assert len(factory) == 5
    assert [(edge.line_number, edge.caller_id) for edge in factory] == [
        (3, symbols["app"]), (4, symbols["app"]),
        (5, symbols["app.decorated"]), (5, symbols["app.decorated"]),
        (7, symbols["app.decorated"]),
    ]
    assert all(edge.callee_id == symbols["app.factory"] for edge in factory)
    assert next(edge for edge in edges if edge.callee_name == "importlib.import_module").callee_id is None
    assert next(edge for edge in edges if edge.callee_name == "factory()").callee_id is None


def test_graph_artifact_metrics_and_empty_graph(tmp_path):
    repo = tmp_path / "repo"
    write_repo(repo, {"app.py": "def target(): pass\ndef run():\n    target()\n    missing()\n"})
    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)
    graph = json.loads((out / "call_graph.json").read_text())
    catalog = json.loads((out / "repository_symbols.json").read_text())
    ids = {symbol["id"] for symbol in catalog["symbols"]}
    assert set(graph["nodes"]) <= ids
    assert len(graph["edges"]) == 2
    assert all(edge["caller_id"] in graph["nodes"] for edge in graph["edges"])
    assert any(edge["callee_id"] is None for edge in graph["edges"])
    assert any(item["name"] == "call_graph.json" for item in json.loads((out / "manifest.json").read_text())["artifacts"])
    dashboard = (out / "dashboard.html").read_text()
    assert "Total call edges: 2" in dashboard
    assert "Resolved call edges: 1" in dashboard
    assert "Unresolved call edges: 1" in dashboard
    assert "Average resolution confidence: 0.50" in dashboard
    empty_repo = tmp_path / "empty"
    write_repo(empty_repo, {"empty.py": "pass\n"})
    run_onboarding(empty_repo, out, allow_outside=True)
    assert json.loads((out / "call_graph.json").read_text()) == {"nodes": [], "edges": []}
    assert "Average resolution confidence: 0.00" in (out / "dashboard.html").read_text()
