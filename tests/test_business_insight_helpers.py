from __future__ import annotations

import pytest

from analyzers.business_insights import (
    _assign_domain_learning_paths,
    _build_capabilities,
    _build_critical_integrations,
    _build_domain_impacts,
    _build_module_priorities,
    _capability_priority,
    _critical_integration,
    _domain_scoring,
    _make_domain_impact,
    _make_module_priority,
    _prioritize_representative_modules,
    _recommendations,
    _related_integrations,
    _technical_insights,
)
from models.architecture_model import ArchitectureModel
from models.business_insights import BusinessInsights, DomainImpact, ModulePriority
from models.domain_discovery import (
    BusinessCapability,
    BusinessDomain,
    BusinessIntegration,
    CustomModule,
    DomainDiscovery,
)
from models.models import RepositoryModel
from models.repository_archetype import ArchetypeResult, RepositoryArchetype


def _payments(
    *, modules: list[str] | None = None, evidence: list[str] | None = None
) -> BusinessDomain:
    return BusinessDomain(
        "Payments", "high", modules=modules or [], evidence=evidence or []
    )


def test_related_integrations_require_domain_and_configured_name_match():
    domain = _payments()
    integrations = [
        BusinessIntegration("Stripe", "high", domains=["Payments"]),
        BusinessIntegration("PayPal", "high", domains=["Orders"]),
    ]

    assert _related_integrations(domain, integrations, {"stripe"}) == ["Stripe"]


def test_domain_scoring_distinguishes_direct_source_evidence():
    direct = _domain_scoring(
        _payments(modules=["Payment"], evidence=["src/payments.py"]), []
    )
    indirect = _domain_scoring(_payments(evidence=["docs/payments.md"]), [])

    assert direct[1:3] == ("Critical", "Very High")
    assert indirect[1:3] == ("Low", "Low")
    assert "no matching custom module" in indirect[3]


def test_make_domain_impact_preserves_sorted_modules_and_integration_names():
    domain = _payments(modules=["z-payments", "A-payments"], evidence=["src/payments.py"])

    impact = _make_domain_impact(domain, ["Stripe"])

    assert impact.modules == ["A-payments", "z-payments"]
    assert impact.integrations == ["Stripe"]
    assert impact.business_impact == "Critical"


def test_build_domain_impacts_orders_higher_onboarding_importance_first():
    discovery = DomainDiscovery(domains=[
        BusinessDomain("Catalog", "medium", evidence=["docs/catalog.md"]),
        _payments(modules=["Payment"], evidence=["src/payment.py"]),
    ])

    impacts = _build_domain_impacts(discovery, set())

    assert [item.name for item in impacts] == ["Payments", "Catalog"]


def test_make_module_priority_handles_matched_and_unmatched_modules():
    owner = DomainImpact("Payments", 0.9, "Critical", "Very High", "Revenue")

    matched = _make_module_priority(CustomModule("Payment", "src/payment", "module"), [owner])
    unmatched = _make_module_priority(CustomModule("Util", "src/util", "module"), [])

    assert matched.tier == "Business Critical"
    assert matched.domains == ["Payments"]
    assert unmatched.tier == "Supporting"
    assert unmatched.confidence == 0.35


def test_build_module_priorities_sorts_by_business_tier():
    impacts = [
        DomainImpact("Payments", 0.9, "Critical", "Very High", "Revenue", modules=["Pay"]),
    ]
    modules = [
        CustomModule("Utility", "src/util", "module"),
        CustomModule("Pay", "src/pay", "module"),
    ]

    priorities = _build_module_priorities(modules, impacts)

    assert [item.name for item in priorities] == ["Pay", "Utility"]


def test_assign_domain_learning_paths_uses_module_then_source_fallback():
    with_module = DomainImpact("Payments", 0.9, "Critical", "Very High", "Revenue")
    without_module = DomainImpact("Catalog", 0.4, "Low", "Low", "No direct evidence")
    module = ModulePriority("Payment", "src/payment", "Business Critical", 0.9, "Critical", ["Payments"])

    _assign_domain_learning_paths(
        [with_module, without_module], [module], {"Catalog": ["src/catalog.py"]}
    )

    assert with_module.starting_module == "Payment"
    assert with_module.learning_order == ["Payment"]
    assert without_module.source_locations == ["src/catalog.py"]
    assert "src/catalog.py" in without_module.learning_recommendation


def test_prioritize_representative_modules_moves_one_per_important_domain_forward():
    impacts = [
        DomainImpact("Payments", 0.9, "Critical", "Very High", "Revenue"),
        DomainImpact("Orders", 0.8, "Critical", "High", "Lifecycle"),
    ]
    modules = [
        ModulePriority("Support", "src/support", "Supporting", 0.3, "Low"),
        ModulePriority("Order", "src/order", "Important", 0.8, "High", ["Orders"]),
        ModulePriority("Payment", "src/payment", "Business Critical", 0.9, "Critical", ["Payments"]),
    ]

    prioritized = _prioritize_representative_modules(impacts, modules)

    assert [item.name for item in prioritized] == ["Payment", "Order", "Support"]


@pytest.mark.parametrize(
    ("capability", "impacts", "expected"),
    [
        (BusinessCapability("Checkout", "medium", modules=["Checkout"]), {}, "high"),
        (
            BusinessCapability("Search", "medium", domains=["Catalog"]),
            {"Catalog": DomainImpact("Catalog", 0.5, "Medium", "Medium", "")},
            "medium",
        ),
        (BusinessCapability("Other", "low"), {}, "low"),
    ],
)
def test_capability_priority(capability, impacts, expected):
    assert _capability_priority(capability, impacts) == expected


def test_build_capabilities_sorts_by_priority_then_name():
    capabilities = [
        BusinessCapability("Zulu", "low"),
        BusinessCapability("Beta", "medium", modules=["Beta"]),
        BusinessCapability("Alpha", "medium", modules=["Alpha"]),
    ]

    result = _build_capabilities(capabilities, [])

    assert [(item.name, item.priority) for item in result] == [
        ("Alpha", "high"), ("Beta", "high"), ("Zulu", "low")
    ]


def test_critical_integration_only_returns_configured_high_impact_items():
    integration = BusinessIntegration("Stripe", "high", ["Payments"], "External")
    impacts = {"Payments": DomainImpact("Payments", 0.9, "Critical", "Very High", "")}

    assert _critical_integration(integration, {"stripe"}, impacts) == {
        "name": "Stripe",
        "priority": "Business Critical",
        "domains": ["Payments"],
        "ownership_boundary": "External",
    }
    assert _critical_integration(integration, set(), impacts) is None


def test_build_critical_integrations_filters_unconfigured_and_noncritical():
    integrations = [
        BusinessIntegration("Stripe", "high", ["Payments"]),
        BusinessIntegration("Email", "low", ["Catalog"]),
    ]
    impacts = [
        DomainImpact("Payments", 0.9, "Critical", "Very High", ""),
        DomainImpact("Catalog", 0.5, "Low", "Low", ""),
    ]

    result = _build_critical_integrations(integrations, {"stripe", "email"}, impacts)

    assert [item["name"] for item in result] == ["Stripe"]


def test_recommendations_cover_priorities_and_default_message():
    domain = DomainImpact(
        "Payments", 0.9, "Critical", "Very High", "", integrations=["Stripe"]
    )
    domain.learning_order = ["Payment"]
    capabilities = [
        BusinessCapability("Checkout", "high", domains=["Payments"], modules=["Payment"])
    ]

    recommendations = _recommendations([domain], capabilities)
    default_recommendations = _recommendations([], [])

    assert recommendations[0] == "Prioritize Payments: review Payment; trace Stripe."
    assert recommendations[1].startswith("Trace Checkout across Payments.")
    assert default_recommendations[0].startswith("Start with the README")


def test_technical_insights_requires_model_and_returns_learning_plan():
    architecture = ArchitectureModel("repo", "library", "", frameworks=["FastAPI"])
    archetype = ArchetypeResult(RepositoryArchetype.DEVELOPER_TOOL, 0.8)

    with pytest.raises(ValueError, match="repository model is required"):
        _technical_insights(architecture, archetype, None)

    insights = _technical_insights(architecture, archetype, RepositoryModel("repo"))

    assert isinstance(insights, BusinessInsights)
    assert insights.frameworks == ["FastAPI"]
    assert insights.learning_plan
