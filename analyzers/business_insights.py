"""Business insights."""
# Explicit aliases preserve the original import paths.
# ruff: noqa: PLC0414
from __future__ import annotations

from dataclasses import asdict
from pathlib import PurePosixPath

from analyzers.constants import TOP_K_SMALL
from analyzers.domain_discovery import _matching_domains, _tokens
from analyzers.repository_relevance import classify_path
from analyzers.technical_onboarding import technical_plan, technical_topics
from artifacts.business_plan import (
    first_week_onboarding_plan as first_week_onboarding_plan,
)
from artifacts.business_plan import (
    render_first_week_onboarding_markdown as render_first_week_onboarding_markdown,
)
from artifacts.business_reports import (
    render_business_insights_markdown as render_business_insights_markdown,
)
from artifacts.business_reports import (
    render_critical_modules_markdown as render_critical_modules_markdown,
)
from artifacts.business_reports import (
    render_executive_summary_markdown as render_executive_summary_markdown,
)
from models.architecture_model import ArchitectureModel
from models.business_insights import BusinessInsights as BusinessInsights
from models.business_insights import DomainImpact as DomainImpact
from models.business_insights import ModulePriority as ModulePriority
from models.domain_discovery import (
    BusinessCapability,
    BusinessDomain,
    BusinessIntegration,
    CustomModule,
    DomainDiscovery,
)
from models.models import RepositoryModel
from models.repository_archetype import ArchetypeResult, RepositoryArchetype

_DOMAIN_IMPACTS = {
    "Payments": "Critical",
    "Orders": "Critical",
    "Inventory": "High",
    "ERP Integrations": "High",
    "Shipping": "High",
    "Customer Experience": "High",
}


_DOMAIN_RATIONALES = {
    "Payments": "Payment and transaction customizations can affect revenue collection.",
    "Orders": "Order capture and lifecycle workflows are central commerce operations.",
    "Inventory": "Stock availability can affect purchasability and fulfillment.",
    "ERP Integrations": "External synchronization can affect order and inventory operations.",
    "Shipping": "Fulfillment and delivery workflows affect order completion.",
    "Customer Experience": "Customer accounts and registration affect access and retention.",
    "Catalog": "Product information influences what customers can find and purchase.",
    "Marketing": "Promotions and campaigns can influence customer acquisition and sales.",
    "Search": "Search helps customers discover relevant products and content.",
    "Loyalty": "Rewards can encourage customer retention and repeat purchases.",
}


_IMPORTANCE_RANK = {"Very High": 4, "High": 3, "Medium": 2, "Low": 1}


_IMPACT_RANK = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}


_MODULE_TIER_RANK = {"Business Critical": 3, "Important": 2, "Supporting": 1}


_DOMAIN_ORDER = {
    name: index for index, name in enumerate(
        ("Payments", "Orders", "ERP Integrations", "Inventory", "Shipping", "Customer Experience")
    )
}


_SUPPORTING_MODULE_TOKENS = {
    "attribute", "attributes", "clean", "cleanup", "mail", "price", "schedule", "trigger",
}


_SOURCE_SUFFIXES = {".cs", ".go", ".java", ".js", ".php", ".py", ".rb", ".rs", ".ts"}


def _domain_confidence(
    has_documentation: bool,
    source_evidence_count: int,
    module_count: int,
    integration_count: int,
) -> float:
    score = 0.25 + (0.05 if has_documentation else 0)
    score += (0.20 + min(module_count - 1, 3) * 0.05) if module_count else 0
    score += min(source_evidence_count, 3) * 0.10
    score += 0.25 if integration_count else 0
    return round(min(score, 0.95), 2)


def _domain_source_locations(model: RepositoryModel) -> dict[str, list[str]]:
    candidates: dict[str, list[tuple[int, int, int, str]]] = {}
    for item in model.files:
        path = PurePosixPath(item.path)
        name = path.name.casefold()
        if (
            item.kind != "source"
            or path.is_absolute() or ".." in path.parts
            or classify_path(item.path)[1] != "application"
            or any(part.startswith(".") for part in path.parts)
            or {part.casefold() for part in path.parts} & {"fixtures", "migrations"}
            or name.startswith(("_", "test_")) or path.stem.casefold().endswith("_test")
            or name in {"apps.py", "conftest.py", "error_codes.py", "lock_objects.py"}
        ):
            continue
        parts = path.parts
        for domain in _matching_domains(item.path):
            nearest = min(
                (len(parts) - index - 2 for index, part in enumerate(parts[:-1])
                 if domain in _matching_domains(part)),
                default=len(parts),
            )
            candidates.setdefault(domain, []).append((
                nearest, len(parts),
                0 if name == "models.py" else 2 if _tokens(path.stem) & {"delete", "remove", "bulk"} else 1,
                item.path,
            ))
    return {
        domain: [path for _, _, _, path in sorted(set(paths))[:TOP_K_SMALL]]
        for domain, paths in candidates.items()
    }


def _related_integrations(
    domain: BusinessDomain, integrations: list[BusinessIntegration], names: set[str]
) -> list[str]:
    return [
        item.name for item in integrations
        if domain.name in item.domains and item.name.casefold() in names
    ]


def _domain_scoring(
    domain: BusinessDomain, related_integrations: list[str]
) -> tuple[int, str, str, str]:
    source_count = sum(
        PurePosixPath(evidence).suffix.casefold() in _SOURCE_SUFFIXES
        for evidence in domain.evidence
    )
    direct = bool(domain.modules or related_integrations or source_count)
    impact = _DOMAIN_IMPACTS.get(domain.name, "Medium") if direct else "Low"
    importance = (
        "Very High" if impact in {"Critical", "High"} and domain.modules
        else "High" if impact in {"Critical", "High"} or domain.modules or related_integrations
        else "Medium" if impact == "Medium" else "Low"
    )
    rationale = _DOMAIN_RATIONALES.get(
        domain.name, "This business area may shape customer-facing or operational behavior."
    )
    if not direct:
        rationale = (
            "This term appears in documentation, but no matching custom module, "
            "source path, or configured integration was found."
        )
    return source_count, impact, importance, rationale


def _make_domain_impact(
    domain: BusinessDomain, related_integrations: list[str]
) -> DomainImpact:
    source_count, impact, importance, rationale = _domain_scoring(domain, related_integrations)
    return DomainImpact(
        name=domain.name,
        confidence=_domain_confidence(
            bool(domain.evidence), source_count, len(domain.modules), len(related_integrations)
        ),
        business_impact=impact,
        onboarding_importance=importance,
        rationale=rationale,
        modules=sorted(domain.modules, key=str.casefold),
        integrations=sorted(related_integrations, key=str.casefold),
        description=" ".join(domain.responsibilities) or "No responsibility was inferred.",
    )


def _build_domain_impacts(
    domains: DomainDiscovery, architecture_integrations: set[str]
) -> list[DomainImpact]:
    impacts = [
        _make_domain_impact(
            domain, _related_integrations(domain, domains.integrations, architecture_integrations)
        )
        for domain in domains.domains
    ]
    return sorted(impacts, key=lambda item: (
        -_IMPORTANCE_RANK[item.onboarding_importance],
        -_IMPACT_RANK[item.business_impact],
        _DOMAIN_ORDER.get(item.name, len(_DOMAIN_ORDER)),
        item.name.casefold(),
    ))


def _make_module_priority(
    module: CustomModule, owners: list[DomainImpact]
) -> ModulePriority:
    domain_names = [item.name for item in owners]
    impact = owners[0].business_impact if owners else "Low"
    confidence = max((item.confidence for item in owners), default=0.35)
    tier = (
        "Business Critical"
        if impact in {"Critical", "High"} and owners[0].onboarding_importance == "Very High"
        else "Important" if owners else "Supporting"
    )
    rationale = (
        "; ".join(f"Name or path matched to {item.name}: {item.rationale}" for item in owners[:2])
        if owners else "No business-domain match was inferred from the module name or path."
    )
    recommendation = (
        f"Study this module before changing {owners[0].name} workflows; "
        "confirm its role with a maintainer."
        if owners else
        "Inspect its source and configuration when relevant; confirm its role with a maintainer."
    )
    return ModulePriority(
        module.name, module.path, tier, confidence, impact, domain_names, rationale, recommendation
    )


def _build_module_priorities(
    modules: list[CustomModule], impacts: list[DomainImpact]
) -> list[ModulePriority]:
    priorities = []
    for module in modules:
        owners = [item for item in impacts if module.name in item.modules]
        owners.sort(key=lambda item: (
            -_IMPORTANCE_RANK[item.onboarding_importance],
            -_IMPACT_RANK[item.business_impact],
            _DOMAIN_ORDER.get(item.name, len(_DOMAIN_ORDER)),
            item.name.casefold(),
        ))
        priorities.append(_make_module_priority(module, owners))
    return sorted(priorities, key=lambda item: (
        -_MODULE_TIER_RANK[item.tier],
        -_IMPACT_RANK[item.business_impact],
        bool(_tokens(item.name) & _SUPPORTING_MODULE_TOKENS),
        item.name.casefold(),
        item.path.casefold(),
    ))


def _assign_domain_learning_paths(
    impacts: list[DomainImpact],
    modules: list[ModulePriority],
    source_locations: dict[str, list[str]],
) -> None:
    for domain in impacts:
        domain.learning_order = list(dict.fromkeys(
            item.name for item in modules if domain.name in item.domains
        ))
        domain.starting_module = next(iter(domain.learning_order), None)
        if not domain.starting_module:
            domain.source_locations = source_locations.get(domain.name, [])
        if domain.starting_module:
            domain.learning_recommendation = (
                f"Start with {domain.starting_module}, then trace a workflow in {domain.name} "
                "and confirm the module's role with a maintainer."
            )
        elif domain.source_locations:
            domain.learning_recommendation = (
                f"Explore {domain.source_locations[0]}, identified by its path name, "
                f"and confirm its role in {domain.name}."
            )
        else:
            domain.learning_recommendation = (
                "No starting module was identified; ask a maintainer where to trace this workflow."
            )


def _prioritize_representative_modules(
    impacts: list[DomainImpact], modules: list[ModulePriority]
) -> list[ModulePriority]:
    representatives: list[ModulePriority] = []
    seen_paths: set[str] = set()
    for domain in impacts:
        if domain.onboarding_importance not in {"Very High", "High"}:
            continue
        item = next(
            (module for module in modules
             if domain.name in module.domains and module.path not in seen_paths),
            None,
        )
        if item:
            representatives.append(item)
            seen_paths.add(item.path)
    return representatives + [item for item in modules if item.path not in seen_paths]


def _capability_priority(
    capability: BusinessCapability, impacts: dict[str, DomainImpact]
) -> str:
    if capability.modules or any(
        impacts.get(name)
        and impacts[name].onboarding_importance in {"Very High", "High"}
        for name in capability.domains
    ):
        return "high"
    if any(
        impacts.get(name) and impacts[name].business_impact == "Medium"
        for name in capability.domains
    ):
        return "medium"
    return "low"


def _build_capabilities(
    capabilities: list[BusinessCapability], impacts: list[DomainImpact]
) -> list[BusinessCapability]:
    impact_by_name = {item.name: item for item in impacts}
    rank = {"high": 0, "medium": 1, "low": 2}
    result = [
        BusinessCapability(
            name=item.name, domains=item.domains, modules=item.modules, evidence=item.evidence,
            priority=_capability_priority(item, impact_by_name),
        )
        for item in capabilities
    ]
    return sorted(result, key=lambda item: (rank.get(item.priority, 3), item.name.casefold()))


def _critical_integration(
    item: BusinessIntegration, architecture_integrations: set[str],
    impacts: dict[str, DomainImpact],
) -> dict[str, str | list[str]] | None:
    if item.name.casefold() not in architecture_integrations:
        return None
    related = [name for name in item.domains if name in impacts]
    priority = (
        "Business Critical"
        if any(impacts[name].business_impact in {"Critical", "High"} for name in related)
        else "Important" if related else "Supporting"
    )
    if priority != "Business Critical":
        return None
    return {
        "name": item.name, "priority": priority, "domains": related,
        "ownership_boundary": item.ownership_boundary,
    }


def _build_critical_integrations(
    integrations: list[BusinessIntegration], architecture_integrations: set[str],
    impacts: list[DomainImpact],
) -> list[dict[str, str | list[str]]]:
    impact_by_name = {item.name: item for item in impacts}
    return [
        result for item in integrations
        if (result := _critical_integration(item, architecture_integrations, impact_by_name))
    ]


def _recommendations(
    impacts: list[DomainImpact], capabilities: list[BusinessCapability]
) -> list[str]:
    result = []
    for domain in impacts:
        if domain.onboarding_importance not in {"Very High", "High"}:
            continue
        modules = ", ".join(domain.learning_order[:TOP_K_SMALL])
        integrations = ", ".join(domain.integrations[:2])
        focus = "; ".join(
            part for part in (
                f"review {modules}" if modules else "",
                f"trace {integrations}" if integrations else "",
            ) if part
        )
        result.append(f"Prioritize {domain.name}{': ' + focus if focus else ''}.")
    result.extend(
        f"Trace {item.name} across "
        f"{', '.join(item.domains) or 'its inferred application boundaries'}."
        for item in [cap for cap in capabilities if cap.priority != "low"][:TOP_K_SMALL]
    )
    if not result:
        result.append("Start with the README and ask a maintainer which business workflows are most active.")
    result.append(
        "Treat impact and confidence as heuristic signals; confirm critical paths and ownership with maintainers."
    )
    return result


def _technical_insights(
    architecture: ArchitectureModel, archetype: ArchetypeResult, model: RepositoryModel | None
) -> BusinessInsights:
    if model is None:
        raise ValueError("A repository model is required for technical onboarding insights")
    topics = technical_topics(model, archetype.archetype)
    plan = technical_plan(archetype.archetype, topics, architecture.public_api_entry_points, model=model)
    return BusinessInsights(
        frameworks=architecture.frameworks,
        learning_plan=plan,
        technical_topics=[asdict(topic) for topic in topics],
        recommendations=[step["detail"] for step in plan],
    )


def analyze_business_insights(
    architecture: ArchitectureModel, domains: DomainDiscovery,
    archetype: ArchetypeResult | None = None, model: RepositoryModel | None = None,
) -> BusinessInsights:
    """Score evidence-backed domain value and rank custom modules for onboarding."""
    if archetype and archetype.archetype != RepositoryArchetype.BUSINESS_APPLICATION:
        return _technical_insights(architecture, archetype, model)
    configured = {item.casefold() for item in architecture.external_dependencies}
    impacts = _build_domain_impacts(domains, configured)
    modules = _build_module_priorities(domains.custom_modules, impacts)
    _assign_domain_learning_paths(
        impacts, modules, _domain_source_locations(model) if model else {}
    )
    modules = _prioritize_representative_modules(impacts, modules)
    capabilities = _build_capabilities(domains.capabilities, impacts)
    critical = _build_critical_integrations(domains.integrations, configured, impacts)
    return BusinessInsights(
        domain_impacts=impacts, capabilities=capabilities, ranked_modules=modules,
        critical_integrations=critical, recommendations=_recommendations(impacts, capabilities),
        frameworks=architecture.frameworks,
    )
