import pytest

from analyzers.route_facts import build_route_fact, extract_route_facts, is_route_entry
from analyzers.repository_scan import scan_repository
from analyzers.technical_onboarding import technical_plan
from models.repository_archetype import RepositoryArchetype
from models.symbols import Relationship, Symbol


def test_route_facts_preserve_relationship_values_and_partial_routes():
    handler = Symbol("handler", "app.handle", "function", "Python", "app.py", 2, 4, None, "public")
    relations = [
        Relationship("handler", "route1", "HANDLES_ROUTE", 0.6, False,
                     framework_metadata={"framework": "FaStApI", "route": "/items",
                                         "http_methods": ["GET", "POST"]}),
        Relationship("handler", "route2", "HANDLES_ROUTE", 0.9, True,
                     framework_metadata={"framework": "other", "route": None}),
        Relationship("missing", "route3", "HANDLES_ROUTE", 1.0, True),
        Relationship("handler", "other", "IMPORTS", 1.0, True),
    ]

    facts = extract_route_facts(relations, {handler.id: handler})
    assert len(facts) == 2
    assert (facts[0].framework, facts[0].route_type, facts[0].route_path) == (
        "FaStApI", "FastAPI Route", "/items",
    )
    assert facts[0].http_methods == ("GET", "POST")
    assert (facts[0].handler_name, facts[0].source_file) == ("app.handle", "app.py")
    assert (facts[0].confidence, facts[0].direct_observation) == (0.6, False)
    assert (facts[1].route_type, facts[1].route_path, facts[1].http_methods) == (
        "Framework Route", None, (),
    )
    assert is_route_entry({"type": facts[1].route_type})
    assert not is_route_entry({"type": "Script"})
    with pytest.raises(ValueError):
        build_route_fact(relations[-1], handler)


def test_technical_plan_only_uses_directly_observed_routes(tmp_path):
    (tmp_path / "main.py").write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n"
        "@app.get('/indirect')\ndef a(): pass\n"
        "@app.post('/direct')\ndef z(): pass\n",
        encoding="utf-8",
    )
    model = scan_repository(tmp_path)
    routes = [item for item in model.relationships if item.relationship_type == "HANDLES_ROUTE"]
    assert len(routes) == 2
    indirect = next(item for item in routes if item.framework_metadata["route"] == "/indirect")
    indirect.direct_observation = False

    plan = technical_plan(RepositoryArchetype.UNKNOWN, [], model=model)
    assert "POST /direct" in plan[0]["detail"]
    assert "/indirect" not in str(plan)

    for relation in routes:
        relation.direct_observation = False
    plan = technical_plan(RepositoryArchetype.UNKNOWN, [], model=model)
    assert not any(item["title"] == "Trace a route handler" for item in plan)
