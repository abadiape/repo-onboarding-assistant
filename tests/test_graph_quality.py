import json

from analyzers.call_graph import CallGraphIndex
from analyzers.repository_scan import scan_repository
from analyzers.resolution_gaps import resolution_gap_report
from skills.onboarding_skill import run_onboarding


def test_resolution_gap_report_classifies_candidates_without_guessing(tmp_path):
    (tmp_path / "requirements.txt").write_text("requests>=2\n", encoding="utf-8")
    (tmp_path / "other.py").write_text("class Decimal: pass\n", encoding="utf-8")
    (tmp_path / "app.py").write_text(
        "import fastapi\n"
        "import requests\n"
        "from decimal import Decimal\n"
        "class Service:\n"
        "    def execute(self): pass\n"
        "def run(service):\n"
        "    fastapi.Depends()\n"
        "    requests.get('url')\n"
        "    len([])\n"
        "    Decimal('1')\n"
        "    service.execute()\n"
        "    factory().invoke()\n"
        "    missing()\n",
        encoding="utf-8",
    )
    model = scan_repository(tmp_path)
    report = resolution_gap_report(model)
    categories = report["categories"]
    assert categories["framework"] == 1
    assert categories["third-party"] == 1
    assert categories["builtin"] == 1
    assert categories["repository-local"] == 1
    assert categories["standard-library"] == 1
    assert categories["dynamic"] == 1
    assert categories["unknown"] == 2  # factory() and missing()
    assert sum(categories.values()) == report["unresolved_edges"]
    candidate = report["top_unresolved_repository_symbols"][0]
    assert candidate["callee_name"] == "service.execute"
    assert candidate["candidate_ids"] == [
        next(symbol.id for symbol in model.symbols if symbol.qualified_name == "app.Service.execute")
    ]
    assert next(edge for edge in model.call_edges if edge.callee_name == "service.execute").callee_id is None


def test_django_field_references_are_separate_from_call_paths(tmp_path):
    repo = tmp_path / "repo"
    package = repo / "product"
    package.mkdir(parents=True)
    (package / "models.py").write_text(
        "from django.db import models\n"
        "class Product(models.Model):\n"
        "    variant = models.OneToOneField('product.ProductVariant')\n"
        "class ProductVariant(models.Model):\n"
        "    product = models.ForeignKey(Product)\n"
        "    unknown = models.ForeignKey('missing.Missing')\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)
    model = scan_repository(repo)
    names = {symbol.qualified_name: symbol.id for symbol in model.symbols}
    references = json.loads((out / "model_relationships.json").read_text())["relationships"]
    product, variant = names["product.models.Product"], names["product.models.ProductVariant"]
    assert [(item["source_id"], item["target_id"]) for item in references] == [
        (product, variant), (variant, product), (variant, "unresolved:django-model:'missing.Missing'"),
    ]
    graph = CallGraphIndex(model.symbols, model.call_edges)
    assert graph.find_path(product, variant) is None
    assert json.loads((out / "resolution_gap_report.json").read_text()) == resolution_gap_report(model)
