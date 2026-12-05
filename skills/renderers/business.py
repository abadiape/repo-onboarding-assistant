"""Render business, domain, and narrative artifacts."""
from __future__ import annotations

from analyzers.business_insights import (
    render_business_insights_markdown,
    render_critical_modules_markdown,
    render_executive_summary_markdown,
    render_first_week_onboarding_markdown,
)
from analyzers.architectural_insights import render_repository_architecture_story
from analyzers.domain_discovery import (
    render_business_capabilities_markdown,
    render_business_domains_markdown,
    render_onboarding_priorities_markdown,
)
from analyzers.narrative_generation import (
    render_business_risk_story_markdown,
    render_business_story_markdown,
    render_critical_workflows_markdown,
    render_first_day_briefing_markdown,
    render_first_week_story_markdown,
    render_repository_story_markdown,
)
from analyzers.technical_onboarding import technical_markdown, technical_topics
from models.models import RepositoryModel
from models.repository_archetype import RepositoryArchetype
from skills.renderers.types import Analysis, ArtifactPayload


def render_business(model: RepositoryModel, analysis: Analysis) -> ArtifactPayload:
    result = analysis.result
    architecture, archetype = result.architecture, result.archetype
    domains, insights = result.domains, result.business_insights
    business_domains = render_business_domains_markdown(domains, insights=insights)
    business_capabilities = render_business_capabilities_markdown(domains)
    priorities = render_onboarding_priorities_markdown(
        domains,
        top_domain_names=result.top_domain_names,
        top_module_names=result.top_module_names,
        top_capability_names=result.top_capability_names,
    )
    executive_summary = render_executive_summary_markdown(architecture, insights)
    critical_modules = render_critical_modules_markdown(insights)
    first_week = render_first_week_onboarding_markdown(insights)
    business_insights = render_business_insights_markdown(insights)
    narrative = analysis.narrative

    if archetype.archetype != RepositoryArchetype.BUSINESS_APPLICATION:
        topics = technical_topics(model, archetype.archetype)
        plan = insights.learning_plan

        def technical(title: str, *, selected_topics=topics, selected_plan=plan) -> str:
            return technical_markdown(title, narrative.system_purpose, selected_topics, selected_plan)

        business_domains = technical("Repository Concepts", selected_plan=[])
        business_capabilities = technical("Repository Capabilities", selected_plan=[])
        priorities = technical("Onboarding Priorities", selected_topics=[])
        executive_summary = technical("Repository Overview", selected_topics=topics[:3], selected_plan=plan[:2])
        critical_modules = technical("Starting Points", selected_plan=[])
        first_week = technical("First-Week Onboarding", selected_topics=[])
        business_insights = technical("Repository Insights", selected_plan=[])
        business_story = technical("Repository Story")
        critical_workflows = technical("Execution and Integration", selected_plan=[])
        first_week_story = technical("First-Week Story", selected_topics=[])
        repository_story = technical("Repository Story")
        business_risk_story = technical("Change Considerations", selected_plan=[])
        first_day_briefing = technical("First-Day Briefing", selected_topics=topics[:2], selected_plan=plan[:1])
    else:
        business_story = render_business_story_markdown(narrative)
        critical_workflows = render_critical_workflows_markdown(narrative)
        first_week_story = render_first_week_story_markdown(narrative)
        repository_story = render_repository_story_markdown(narrative)
        business_risk_story = render_business_risk_story_markdown(narrative)
        first_day_briefing = render_first_day_briefing_markdown(narrative)

    repository_story += "\n" + render_repository_architecture_story(
        model, architecture, archetype, result.architectural_insights,
    )
    return {
        "business_domains.md": business_domains,
        "business_capabilities.md": business_capabilities,
        "onboarding_priorities.md": priorities,
        "executive_summary.md": executive_summary,
        "critical_modules.md": critical_modules,
        "first_week_onboarding.md": first_week,
        "business_insights.md": business_insights,
        "business_story.md": business_story,
        "critical_workflows.md": critical_workflows,
        "first_week_story.md": first_week_story,
        "repository_story.md": repository_story,
        "business_risk_story.md": business_risk_story,
        "first_day_briefing.md": first_day_briefing,
        "domain_map.json": {
            "repository_name": model.repository_name,
            "repository_archetype": archetype.to_dict(),
            **domains.to_dict(),
            "business_insights": insights.to_dict(),
        },
    }
