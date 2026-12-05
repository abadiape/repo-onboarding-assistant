import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyzers.business_insights import (
    analyze_business_insights,
    render_critical_modules_markdown,
    render_executive_summary_markdown,
    render_first_week_onboarding_markdown,
)
from analyzers.domain_discovery import BusinessDomain, CustomModule, DomainDiscovery
from analyzers.repository_relevance import analyze_relevance
from artifacts.domain_reports import render_business_domains_markdown
from models.architecture_model import ArchitectureModel
from models.models import RepositoryFile, RepositoryModel
from skills.onboarding_skill import run_onboarding


def test_nested_magento_modules_are_discovered_and_ranked(tmp_path):
    repo = tmp_path / "commerce"
    repo.mkdir()
    (repo / "composer.json").write_text(json.dumps({
        "require": {"magento/product-community-edition": "^2"},
    }), encoding="utf-8")
    for module in ("ABCVisa", "OPSStock", "Core"):
        module_dir = repo / "src" / "app" / "code" / "Company" / module
        (module_dir / "etc").mkdir(parents=True)
        (module_dir / "etc" / "module.xml").write_text("<config/>", encoding="utf-8")
    for child in ("Controller", "Service"):
        (repo / "src/app/code/Company/Core/Api" / child).mkdir(parents=True)
    out = tmp_path / "out"
    run_onboarding(repo, out, allow_outside=True)

    discovery = json.loads((out / "domain_map.json").read_text(encoding="utf-8"))
    modules = {item["path"]: item for item in discovery["custom_modules"]}
    assert set(modules) == {
        f"src/app/code/Company/{name}" for name in ("ABCVisa", "OPSStock", "Core")
    }
    assert all(item["owner"] == "Company" and item["kind"] == "custom module"
               for item in modules.values())
    ranked = discovery["business_insights"]["ranked_modules"]
    assert ranked[0]["name"] == "ABCVisa"
    assert ranked[0]["tier"] == "Business Critical"
    assert "Payments" in ranked[0]["domains"]
    assert any(item["name"] == "OPSStock" and "Inventory" in item["domains"] for item in ranked)
    html = (out / "knowledge_hub.html").read_text(encoding="utf-8")
    assert "Name or path matched to Payments:" in html


def test_magento_module_subdirectories_are_not_business_areas():
    model = RepositoryModel("example", directories=[
        "app/code/Company/Payment", "app/code/Company/Payment/Api",
        "app/code/Company/Payment/Api/Controller", "app/code/Company/Payment/Api/Service",
        "src/shop/Controller", "src/shop/Service",
        "vendor/lib/app/code/Other/Order",
    ])
    areas = analyze_relevance(model).areas
    assert {(item.path, item.kind) for item in areas} == {
        ("app/code/Company/Payment", "custom module"), ("src/shop", "business area"),
    }


def test_unmatched_modules_are_candidates_not_established_priorities():
    discovery = DomainDiscovery(custom_modules=[
        CustomModule("Utility", "src/app/code/Company/Utility", "custom module", "Company"),
    ])
    insights = analyze_business_insights(ArchitectureModel("Shop", "application", ""), discovery)
    module = insights.ranked_modules[0]
    assert module.tier == "Supporting"
    assert module.domains == []
    assert "module name or path" in module.rationale
    assert "confirm its role" in module.recommendation
    report = render_critical_modules_markdown(insights)
    assert report.startswith("# Module Candidates\n")
    assert "priority is not established" in report


def test_domain_discovery_outputs_and_business_first_learning_path(tmp_path):
    repo = tmp_path / "commerce"
    (repo / "README.md").parent.mkdir(parents=True)
    (repo / "README.md").write_text(
        "# Commerce\n\nCustomer registration, product search, and order processing.\n",
        encoding="utf-8",
    )
    stale_outputs = repo / "outputs"
    stale_outputs.mkdir()
    (stale_outputs / "previous_domains.md").write_text(
        "Loyalty rewards points Customer Rewards\n",
        encoding="utf-8",
    )
    (repo / "docs").mkdir()
    (repo / "docs" / "business-glossary.md").write_text(
        "Loyalty rewards points are documented as a future concept.\n",
        encoding="utf-8",
    )
    (repo / "composer.json").write_text(json.dumps({
        "require": {
            "magento/product-community-edition": "^2",
            "stripe/stripe-php": "^10",
        },
    }), encoding="utf-8")
    (repo / "vendor" / "partner").mkdir(parents=True)
    (repo / "generated").mkdir()
    for module in (
        "ABCVisa",
        "AttributeOrder",
        "AttributeLongDescription",
        "AdRendering",
        "AttrAccountCreate",
        "ErpSync",
        "OPSStock",
        "HomeDelivery",
        *(f"AttributeAddon{index:02}" for index in range(12)),
    ):
        module_dir = repo / "app" / "code" / "Company" / module / "etc"
        module_dir.mkdir(parents=True)
        (module_dir / "module.xml").write_text("<config/>", encoding="utf-8")

    out = tmp_path / "generated"
    result = run_onboarding(repo, out, allow_outside=True)

    domain_map = json.loads((out / "domain_map.json").read_text(encoding="utf-8"))
    domains = {item["name"]: item for item in domain_map["domains"]}
    assert {"Payments", "Catalog", "Marketing", "Customer Experience", "ERP Integrations"} <= set(domains)
    assert "Loyalty" in domains
    assert "docs/business-glossary.md" in domains["Loyalty"]["evidence"]
    assert not any(path.startswith("outputs/") for path in domains["Loyalty"]["evidence"])
    assert "ABCVisa" in domains["Payments"]["modules"]
    assert "AttributeOrder" in domains["Catalog"]["modules"]
    assert "Company" == next(
        item["owner"] for item in domain_map["custom_modules"] if item["name"] == "ABCVisa"
    )
    assert any("Stripe" in item["name"] for item in domain_map["integrations"])
    assert {"vendor", "generated"} <= set(domain_map["deferred_areas"])
    assert {"Customer Registration", "Product Search"} <= {
        item["name"] for item in domain_map["capabilities"]
    }
    business_insights = domain_map["business_insights"]
    hub = json.loads((out / "knowledge_hub.json").read_text(encoding="utf-8"))
    html = (out / "knowledge_hub.html").read_text(encoding="utf-8")
    payment = next(item for item in hub["business_domains"] if item["name"] == "Payments")
    assert payment["starting_module"] == "ABCVisa"
    assert payment["business_impact"] == "Critical"
    assert hub["critical_modules"][0]["name"] == "ABCVisa"
    assert {"vendor", "generated"} <= set(hub["overview"]["defer"])
    assert "ABCVisa" in html and "Defer initially" in html
    assert len(hub["learning_path"]) == 5
    assert all(day["title"] in html for day in hub["learning_path"])
    assert all(f'## Day {index}: {day["title"]}' in (out / "first_week_onboarding.md").read_text(encoding="utf-8")
               for index, day in enumerate(hub["learning_path"], 1))
    assert set(hub["artifacts"]) == {artifact.name for artifact in result.artifacts} - {"knowledge_hub.html"}
    payment_score = next(
        item for item in business_insights["domain_impacts"]
        if item["name"] == "Payments"
    )
    assert 0 < payment_score["confidence"] <= 1
    assert payment_score["business_impact"] == "Critical"
    assert payment_score["onboarding_importance"] == "Very High"
    assert payment_score["starting_module"] == "ABCVisa"
    assert payment_score["learning_recommendation"]
    loyalty_score = next(
        item for item in business_insights["domain_impacts"]
        if item["name"] == "Loyalty"
    )
    assert loyalty_score["business_impact"] == "Low"
    assert loyalty_score["onboarding_importance"] == "Low"
    loyalty_capability = next(
        item for item in business_insights["capabilities"]
        if item["name"] == "Customer Loyalty"
    )
    assert loyalty_capability["priority"] == "low"

    expected_artifacts = {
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
    }
    assert expected_artifacts <= {artifact.name for artifact in result.artifacts}
    domain_markdown = (out / "business_domains.md").read_text(encoding="utf-8")
    assert "## Payments — High priority" in domain_markdown
    assert "`ABCVisa`" in domain_markdown
    payment_section = domain_markdown.split("## Payments", 1)[1].split("\n## ", 1)[0]
    assert all(label in payment_section for label in (
        "**Description:**", "**Why it matters:**", "**Business impact:** Critical",
        "**Suggested starting module:** `ABCVisa`", "**Learning recommendation:**",
        "**Suggested learning order:**", "<details>", "Supporting evidence",
    ))
    assert payment_section.index("**Why it matters:**") < payment_section.index("<details>")
    assert "app/code/Company/ABCVisa" in payment_section
    capabilities = (out / "business_capabilities.md").read_text(encoding="utf-8")
    assert "Stripe (payment service)" in capabilities
    assert "External system" in capabilities
    priorities = (out / "onboarding_priorities.md").read_text(encoding="utf-8")
    assert "one-week focus" in priorities
    assert "business-critical integrations" in priorities
    assert len(priorities.split("## Defer initially", 1)[1].splitlines()) < 20
    module_focus = priorities.split("## Focus 2:", 1)[1].split("## Focus 3:", 1)[0]
    assert "ABCVisa" in module_focus
    assert "AttributeAddon" not in module_focus

    executive_summary = (out / "executive_summary.md").read_text(encoding="utf-8")
    assert "Where business value appears concentrated" in executive_summary
    assert len(executive_summary.split()) < 300
    assert "concentrate custom business behavior" in executive_summary
    assert "`ABCVisa`" in executive_summary
    assert "sample Magento Commerce" not in executive_summary
    assert "vendor or generated code" in executive_summary
    assert "ErpSync" in executive_summary and "OPSStock" in executive_summary
    critical_modules = (out / "critical_modules.md").read_text(encoding="utf-8")
    assert "## Business Critical" in critical_modules
    assert "### ABCVisa" in critical_modules
    assert "**Recommendation:**" in critical_modules
    assert "`app/code/Company/ABCVisa`" in critical_modules
    assert critical_modules.count("### ") <= 10
    assert "additional modules are omitted" in critical_modules
    first_week = (out / "first_week_onboarding.md").read_text(encoding="utf-8")
    assert "## Day 1:" in first_week and "## Day 5:" in first_week
    assert "Trace a critical integration" in first_week
    assert "Magento architecture" in first_week
    assert all(name in first_week for name in ("Payments", "Orders", "ERP Integrations", "Inventory"))
    insights_markdown = (out / "business_insights.md").read_text(encoding="utf-8")
    assert "Confidence estimates how much repository evidence" in insights_markdown
    business_story = (out / "business_story.md").read_text(encoding="utf-8")
    assert "ABCVisa" in business_story
    assert "Payments" in business_story
    assert "ERP Integrations" in business_story
    assert "## How Domains Connect" in business_story
    assert "Catalog ↔ Search" in business_story
    workflows = (out / "critical_workflows.md").read_text(encoding="utf-8")
    assert "Payment Authorization" in workflows
    assert "Involved domains:** Payments" in workflows
    assert "Involved modules:** `ABCVisa`" in workflows
    first_week_story = (out / "first_week_story.md").read_text(encoding="utf-8")
    assert len(first_week_story.split("## Day ")) == 6
    assert "Understand Payments" in first_week_story
    repository_story = (out / "repository_story.md").read_text(encoding="utf-8")
    assert "## What Makes This Repository Different" in repository_story
    assert "## What Appears Most Customized" in repository_story
    assert "## How Value Moves Through The System" in repository_story
    assert "## What Appears Business Critical" in repository_story
    assert "## Repository-Specific Insights" in repository_story
    assert "## Most Important Customizations" in repository_story
    assert "`ABCVisa`" in repository_story
    assert "`ErpSync`" in repository_story
    assert "`OPSStock`" in repository_story
    assert "complete payment through customizations such as `ABCVisa`" in repository_story
    risk_story = (out / "business_risk_story.md").read_text(encoding="utf-8")
    assert "onboarding prioritization" in risk_story
    assert "Payments" in risk_story and "`ABCVisa`" in risk_story
    briefing = (out / "first_day_briefing.md").read_text(encoding="utf-8")
    assert "sample Magento Commerce" not in briefing
    assert "If you want to understand how payment behavior is implemented, start with `ABCVisa`" in briefing
    assert "`OPSStock`" in briefing
    assert "`HomeDelivery`" in briefing

    learning_path = (out / "learning_path.md").read_text(encoding="utf-8")
    assert "## Step 1: Understand the business domains" in learning_path
    assert "## Step 2: Review custom application modules" in learning_path
    assert "AttributeAddon" not in learning_path
    assert learning_path.index("Understand the business domains") < learning_path.index(
        "Learn the framework layout"
    )


def test_impact_is_separate_from_confidence_and_module_rank_covers_domains():
    architecture = ArchitectureModel("Shop", "application", "", frameworks=["Magento"])
    discovery = DomainDiscovery(
        domains=[
            BusinessDomain("Payments", "high", ["Handles payments."], ["MailAfterPayment", "ABCVisa"],
                           ["app/code/Company/ABCVisa"]),
            BusinessDomain("Inventory", "high", ["Tracks stock."], ["OPSStock"],
                           ["app/code/Company/OPSStock"]),
            BusinessDomain("Catalog", "high", ["Manages products."], ["Catalog"],
                           ["catalog/a.py", "catalog/b.py", "catalog/c.py"]),
            BusinessDomain("Loyalty", "medium", ["Rewards customers."], [], ["README.md"]),
        ],
        custom_modules=[
            CustomModule(name, f"app/code/Company/{name}", "custom module")
            for name in ("MailAfterPayment", "ABCVisa", "OPSStock", "Catalog")
        ],
    )

    insights = analyze_business_insights(architecture, discovery)
    impacts = {item.name: item for item in insights.domain_impacts}
    assert impacts["Catalog"].confidence > impacts["Payments"].confidence
    assert impacts["Catalog"].business_impact == "Medium"
    assert impacts["Payments"].business_impact == "Critical"
    assert impacts["Loyalty"].business_impact == "Low"
    assert impacts["Loyalty"].starting_module is None
    assert impacts["Payments"].learning_order == ["ABCVisa", "MailAfterPayment"]
    assert [module.name for module in insights.ranked_modules[:2]] == ["ABCVisa", "OPSStock"]
    week = render_first_week_onboarding_markdown(insights)
    assert week.count("## Day ") == 5
    assert "Magento architecture" in week
    assert "None" not in week


def test_business_domains_use_application_source_paths_when_no_custom_module_exists():
    paths = [
        "shop/payment/models.py", "shop/payment/service.py", "shop/payment/test_api.py",
        "shop/payment/tests/test_payment.py", "shop/payment/migrations/0001.py",
        "shop/fixtures/payment.py", ".semgrep/payment.py", "vendor/payment.py",
        "shop/catalog/models.py", "shop/order/OrderView.tsx",
        "shop/promotion/promotion_bulk_delete.py", "shop/promotion/promotion_create.py",
    ]
    model = RepositoryModel(
        repository_name="shop",
        files=[RepositoryFile(path, "source") for path in paths],
    )
    discovery = DomainDiscovery(
        domains=[
            BusinessDomain("Payments", "medium", ["Handles payments."], [], ["shop/payment/models.py"]),
            BusinessDomain("Loyalty", "medium", ["Rewards customers."], [], ["README.md"]),
            BusinessDomain("Catalog", "high", ["Product information."], ["Catalog"], ["shop/catalog/models.py"]),
            BusinessDomain("Orders", "medium", ["Handles orders."], [], ["shop/order/OrderView.tsx"]),
            BusinessDomain("Marketing", "medium", ["Promotions."], [], ["shop/promotion/promotion_create.py"]),
        ],
        custom_modules=[CustomModule("Catalog", "app/code/Company/Catalog", "custom module")],
    )
    insights = analyze_business_insights(ArchitectureModel("Shop", "application", ""), discovery, model=model)
    impacts = {item.name: item for item in insights.domain_impacts}
    assert impacts["Payments"].source_locations == ["shop/payment/models.py", "shop/payment/service.py"]
    assert impacts["Payments"].starting_module is None
    assert impacts["Payments"].learning_order == []
    assert "identified by its path name" in impacts["Payments"].learning_recommendation
    assert impacts["Loyalty"].source_locations == []
    assert impacts["Orders"].source_locations == ["shop/order/OrderView.tsx"]
    assert impacts["Marketing"].source_locations[0] == "shop/promotion/promotion_create.py"
    assert impacts["Catalog"].starting_module == "Catalog"
    assert impacts["Catalog"].source_locations == []

    report = render_business_domains_markdown(discovery, insights=insights)
    payments = report.split("## Payments", 1)[1].split("\n## ", 1)[0]
    assert "**Suggested starting file:** `shop/payment/models.py`" in payments
    assert "**Related source files:** `shop/payment/service.py`" in payments
    assert "**Suggested learning order:**" not in payments


def test_erp_domain_guidance_does_not_invent_external_service():
    architecture = ArchitectureModel("Shop", "application", "")
    discovery = DomainDiscovery(
        domains=[BusinessDomain("ERP Integrations", "high", ["Synchronizes orders."],
                                ["ErpSync"], ["app/code/Company/ErpSync"])],
        custom_modules=[CustomModule("ErpSync", "app/code/Company/ErpSync", "custom module")],
    )
    insights = analyze_business_insights(architecture, discovery)
    assert not insights.critical_integrations
    week = render_first_week_onboarding_markdown(insights)
    assert "Trace the external ERP boundary" in week
    summary = render_executive_summary_markdown(architecture, insights)
    assert "no specific business-critical external service was identified" in summary
