from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyzers.repository_scan import scan_repository


def _scan(tmp_path: Path, source: str):
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_examples.py").write_text(source, encoding="utf-8")
    return scan_repository(tmp_path)


def _pytest_relations(model, relationship_type: str | None = None):
    return [
        item for item in model.relationships
        if item.framework_metadata.get("framework") == "pytest"
        and (relationship_type is None or item.relationship_type == relationship_type)
    ]


def test_direct_parameterization_names_are_not_fixture_uses(tmp_path):
    model = _scan(
        tmp_path,
        "import pytest as pt\n"
        "\n"
        "@pt.mark.parametrize((\"source\", \"interrupt_at\"), [(\"abort\", 1)])\n"
        "def test_abort(monkeypatch, source, interrupt_at):\n"
        "    pass\n"
        "\n"
        "@pt.mark.parametrize(\"count\", [1, 2])\n"
        "def test_count(count):\n"
        "    pass\n"
        "\n"
        "@pt.mark.parametrize(\"left,right\", [(1, 2)])\n"
        "def test_comma_names(left, right):\n"
        "    pass\n"
        "\n"
        "@pt.mark.parametrize([\"left\", \"right\"], [(1, 2)])\n"
        "def test_list_names(left, right):\n"
        "    pass\n",
    )
    relations = _pytest_relations(model)
    parameterizations = [
        item for item in relations if item.relationship_type == "PARAMETRIZES_TEST"
    ]
    abort_parameterization = next(
        item for item in parameterizations
        if item.framework_metadata["parameter_names"] == ["source", "interrupt_at"]
    )
    assert abort_parameterization.framework_metadata["case_count"] == 1
    assert any(
        item.framework_metadata["parameter_names"] == ["count"]
        and item.framework_metadata["case_count"] == 2
        for item in parameterizations
    )
    assert sum(
        item.framework_metadata["parameter_names"] == ["left", "right"]
        for item in parameterizations
    ) == 2
    fixture_uses = _pytest_relations(model, "USES_FIXTURE")
    assert [item.framework_metadata["fixture"] for item in fixture_uses] == ["monkeypatch"]
    assert model.framework_resolution["frameworks"]["pytest"]["unresolved_count"] == 1
    assert model.framework_resolution["frameworks"]["pytest"]["relationship_count"] == 5
    assert any(
        item.relationship_type == "DECORATES"
        and item.evidence[0].extract.startswith("@pt.mark.parametrize")
        for item in model.relationships
    )
    assert model.framework_resolution["detected_frameworks"] == ["pytest"]


def test_explicit_indirect_false_is_direct(tmp_path):
    model = _scan(
        tmp_path,
        "import pytest\n"
        "\n"
        "@pytest.mark.parametrize(\"value\", [1, 2], indirect=False)\n"
        "def test_value(value):\n"
        "    pass\n",
    )
    parameterization = _pytest_relations(model, "PARAMETRIZES_TEST")[0]
    assert parameterization.framework_metadata["parameter_names"] == ["value"]
    assert parameterization.framework_metadata["case_count"] == 2
    assert not _pytest_relations(model, "USES_FIXTURE")


def test_indirect_parameterization_resolves_fixture_and_partial_lists(tmp_path):
    model = _scan(
        tmp_path,
        "import pytest\n"
        "\n"
        "@pytest.fixture\n"
        "def resource():\n"
        "    return object()\n"
        "\n"
        "@pytest.mark.parametrize(\"resource\", [\"value\"], indirect=True)\n"
        "def test_indirect(resource):\n"
        "    pass\n"
        "\n"
        "@pytest.mark.parametrize(\n"
        "    (\"resource\", \"expected\"), [(\"value\", 1)], indirect=[\"resource\"]\n"
        ")\n"
        "def test_partial_indirect(resource, expected):\n"
        "    pass\n"
        "\n"
        "@pytest.mark.parametrize(\n"
        "    (\"resource\", \"expected\"), [(\"value\", 1)], indirect=(\"resource\",)\n"
        ")\n"
        "def test_tuple_indirect(resource, expected):\n"
        "    pass\n"
        "\n"
        "@pytest.mark.parametrize(\"resource\", [\"value\"], indirect=[\"unrelated\"])\n"
        "def test_unrelated_indirect_name(resource):\n"
        "    pass\n",
    )
    symbols = {item.id: item for item in model.symbols}
    uses = _pytest_relations(model, "USES_FIXTURE")
    assert len(uses) == 3
    assert all(item.target_id == next(
        symbol.id for symbol in symbols.values() if symbol.qualified_name == "tests.test_examples.resource"
    ) for item in uses)
    assert {item.framework_metadata["declaration_sources"][0] for item in uses} == {
        "indirect_parameter",
    }
    parameterizations = _pytest_relations(model, "PARAMETRIZES_TEST")
    assert {tuple(item.framework_metadata["parameter_names"]) for item in parameterizations} == {
        ("resource",), ("resource", "expected"),
    }
    assert all(item.framework_metadata["resolution_status"] == "resolved" for item in parameterizations)


def test_indirect_parameterization_preserves_unresolved_fixture_endpoint(tmp_path):
    model = _scan(
        tmp_path,
        "import pytest\n"
        "\n"
        "@pytest.mark.parametrize(\"external_resource\", [\"value\"], indirect=True)\n"
        "def test_resource(external_resource):\n"
        "    pass\n",
    )
    use = _pytest_relations(model, "USES_FIXTURE")[0]
    assert use.target_id == "unresolved:python:external_resource"
    assert use.framework_metadata["resolution_status"] == "unresolved"
    assert use.framework_metadata["declaration_sources"] == ["indirect_parameter"]


def test_dynamic_indirect_configuration_is_partial_and_does_not_guess(tmp_path):
    model = _scan(
        tmp_path,
        "import pytest\n"
        "\n"
        "@pytest.mark.parametrize(\"resource\", values, indirect=configuration)\n"
        "def test_resource(resource):\n"
        "    pass\n",
    )
    parameterization = _pytest_relations(model, "PARAMETRIZES_TEST")[0]
    assert parameterization.framework_metadata["parameter_names"] == ["resource"]
    assert parameterization.framework_metadata["resolution_status"] == "partial"
    assert "uncertain" in parameterization.framework_metadata["classification_warnings"][0]
    assert not _pytest_relations(model, "USES_FIXTURE")
    summary = model.framework_resolution["frameworks"]["pytest"]
    assert summary["partial_count"] == 1
    assert any("indirect option is dynamic" in item["message"] for item in summary["diagnostic_warnings"])


def test_conflicting_parameterization_is_deterministic_and_conservative(tmp_path):
    model = _scan(
        tmp_path,
        "import pytest\n"
        "\n"
        "@pytest.mark.parametrize(\"resource\", [\"value\"])\n"
        "@pytest.mark.parametrize(\"resource\", [\"value\"], indirect=configuration)\n"
        "def test_resource(resource):\n"
        "    pass\n",
    )
    parameterizations = _pytest_relations(model, "PARAMETRIZES_TEST")
    assert len(parameterizations) == 2
    assert all(item.framework_metadata["resolution_status"] == "partial" for item in parameterizations)
    assert all(
        "Conflicting parameterization declarations" in
        item.framework_metadata["classification_warnings"][0]
        for item in parameterizations
    )
    assert not _pytest_relations(model, "USES_FIXTURE")


def test_indirect_precedes_direct_in_conflicting_declarations(tmp_path):
    model = _scan(
        tmp_path,
        "import pytest\n"
        "\n"
        "@pytest.mark.parametrize(\"resource\", [\"value\"])\n"
        "@pytest.mark.parametrize(\"resource\", [\"value\"], indirect=True)\n"
        "def test_resource(resource):\n"
        "    pass\n",
    )
    uses = _pytest_relations(model, "USES_FIXTURE")
    assert len(uses) == 1
    assert uses[0].target_id == "unresolved:python:resource"
    assert uses[0].framework_metadata["declaration_sources"] == ["indirect_parameter"]


def test_parameter_classification_is_scoped_to_its_test(tmp_path):
    model = _scan(
        tmp_path,
        "import pytest\n"
        "\n"
        "@pytest.fixture\n"
        "def value():\n"
        "    return object()\n"
        "\n"
        "@pytest.mark.parametrize(\"value\", [1])\n"
        "def test_parameterized(value):\n"
        "    pass\n"
        "\n"
        "def test_fixture(value):\n"
        "    pass\n",
    )
    symbols = {item.id: item for item in model.symbols}
    uses = _pytest_relations(model, "USES_FIXTURE")
    assert len(uses) == 1
    assert symbols[uses[0].source_id].qualified_name == "tests.test_examples.test_fixture"
    assert uses[0].target_id == next(
        symbol.id for symbol in symbols.values()
        if symbol.qualified_name == "tests.test_examples.value"
    )


def test_literal_usefixtures_resolves_local_names_and_preserves_aliases(tmp_path):
    model = _scan(
        tmp_path,
        "from pytest import fixture as fx, mark as marks\n"
        "\n"
        "@fx\n"
        "def fixture_one():\n"
        "    return 1\n"
        "\n"
        "@fx\n"
        "def fixture_two():\n"
        "    return 2\n"
        "\n"
        "@marks.usefixtures(\"fixture_one\", \"fixture_two\")\n"
        "def test_command():\n"
        "    pass\n",
    )
    symbols = {item.id: item for item in model.symbols}
    uses = _pytest_relations(model, "USES_FIXTURE")
    assert [
        symbols[item.target_id].qualified_name for item in uses
    ] == ["tests.test_examples.fixture_one", "tests.test_examples.fixture_two"]
    assert all(item.framework_metadata["declaration_sources"] == ["usefixtures"] for item in uses)
    assert all(item.framework_metadata["resolution_status"] == "resolved" for item in uses)
    assert all(item.evidence[0].extract.startswith("@marks.usefixtures") for item in uses)
    assert all(item.evidence[0].detector == "python-pytest-fixture-v1" for item in uses)
    assert any(
        item.relationship_type == "DECORATES"
        and item.evidence[0].extract.startswith("@marks.usefixtures")
        for item in model.relationships
    )


def test_dynamic_usefixtures_names_are_diagnostic_only(tmp_path):
    model = _scan(
        tmp_path,
        "import pytest\n"
        "\n"
        "@pytest.mark.usefixtures(fixture_name)\n"
        "def test_command():\n"
        "    pass\n",
    )
    assert not _pytest_relations(model, "USES_FIXTURE")
    assert any(
        "only literal fixture names" in item["message"]
        for item in model.framework_resolution["frameworks"]["pytest"]["diagnostic_warnings"]
    )


def test_literal_usefixtures_preserves_unresolved_fixture_endpoint(tmp_path):
    model = _scan(
        tmp_path,
        "import pytest\n"
        "\n"
        "@pytest.mark.usefixtures(\"external_fixture\")\n"
        "def test_command():\n"
        "    pass\n",
    )
    use = _pytest_relations(model, "USES_FIXTURE")[0]
    assert use.target_id == "unresolved:python:external_fixture"
    assert use.framework_metadata["resolution_status"] == "unresolved"
    assert use.framework_metadata["declaration_sources"] == ["usefixtures"]


def test_duplicate_fixture_requests_merge_evidence_and_sources(tmp_path):
    model = _scan(
        tmp_path,
        "import pytest\n"
        "\n"
        "@pytest.fixture\n"
        "def resource():\n"
        "    return object()\n"
        "\n"
        "@pytest.mark.parametrize(\"resource\", [\"value\"], indirect=True)\n"
        "@pytest.mark.usefixtures(\"resource\")\n"
        "def test_resource(resource):\n"
        "    pass\n",
    )
    uses = _pytest_relations(model, "USES_FIXTURE")
    assert len(uses) == 1
    assert uses[0].framework_metadata["declaration_sources"] == [
        "indirect_parameter", "usefixtures",
    ]
    assert len(uses[0].evidence) == 2


def test_ordinary_function_parameters_are_not_fixture_uses(tmp_path):
    model = _scan(
        tmp_path,
        "import pytest\n"
        "\n"
        "def ordinary_function(database):\n"
        "    return database\n"
        "\n"
        "def test_plain():\n"
        "    pass\n",
    )
    assert not _pytest_relations(model, "USES_FIXTURE")
    assert not _pytest_relations(model, "DEPENDS_ON_PROVIDER")
