from __future__ import annotations

import pytest

from artifacts import dashboard, knowledge_hub
from artifacts.escaping import escape_html, inline_code
from artifacts.labels import framework_label, relationship_label


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("synthetic-framework", "Synthetic-Framework"),
        ("fastapi", "FastAPI"),
        ("FastAPI", "FastAPI"),
        ("pytest", "pytest"),
        ("django_rest", "Django Rest"),
    ],
)
def test_framework_label(name, expected):
    assert framework_label(name) == expected


@pytest.mark.parametrize(
    ("kind", "singular", "plural"),
    [
        ("DECLARES_ROUTE", "Route declaration", "Route declarations"),
        ("USES_FIXTURE", "Fixture use", "Fixture uses"),
        ("CONFIGURES_URLCONF", "URL configuration", "URL configuration"),
        ("REGISTERS", "Component registration", "Registers"),
        ("SOME_NEW_KIND", "Some new kind", "Some new kind"),
    ],
)
def test_relationship_label_forms(kind, singular, plural):
    assert relationship_label(kind) == singular
    assert relationship_label(kind, plural=True) == plural


def test_renderers_share_label_and_escape_helpers():
    for module in (dashboard, knowledge_hub):
        assert module.framework_label is framework_label
        assert module.relationship_label is relationship_label
    assert dashboard._escape is escape_html
    assert knowledge_hub._e is escape_html
    assert knowledge_hub.inline_code is inline_code


def test_escaping_helpers():
    assert escape_html('<a href="x">&\'') == "&lt;a href=&quot;x&quot;&gt;&amp;&#x27;"
    assert inline_code("use `<b>` now") == "use <code>&lt;b&gt;</code> now"
