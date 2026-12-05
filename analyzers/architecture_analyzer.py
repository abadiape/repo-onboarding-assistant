"""Architecture discovery entry point."""
# Explicit aliases preserve the original import paths.
# ruff: noqa: PLC0414
from __future__ import annotations

from pathlib import Path

from analyzers.constants import IGNORED_AREAS, TOP_K_MEDIUM, TOP_K_SMALL
from analyzers.architecture_components import (
    discover_components,
    import_candidates,
    target_component,
)
from analyzers.architecture_concepts import detect_framework, framework_key, classify_system_type
from analyzers.architecture_evidence import (
    EvidenceStore,
    normalized_parts,
    public_imports,
    read_model_sources,
    read_relationship_sources,
)
from analyzers.architecture_flows import derive_execution_flows
from analyzers.architecture_integrations import external_facts, find_optional_integrations
from analyzers.architecture_relationships import discover_relationships
from analyzers.architecture_scoring import rank_components, score_significance
from analyzers.architecture_structure import (
    find_entry_points,
    derive_layers,
    derive_subsystems,
    system_description,
)
from analyzers.repository_relevance import analyze_relevance, relevant_model
from artifacts.architecture_diagrams import (
    render_execution_flow_mermaid as render_execution_flow_mermaid,
)
from artifacts.architecture_diagrams import (
    render_module_graph_mermaid as render_module_graph_mermaid,
)
from artifacts.architecture_diagrams import (
    render_subsystem_map_mermaid as render_subsystem_map_mermaid,
)
from artifacts.architecture_diagrams import (
    render_system_overview_mermaid as render_system_overview_mermaid,
)
from artifacts.architecture_reports import (
    render_architecture_map_json as render_architecture_map_json,
)
from artifacts.architecture_reports import (
    render_architecture_summary_markdown as render_architecture_summary_markdown,
)
from models.architecture_model import ArchitectureModel
from models.models import RepositoryModel

# Preserve the legacy private import path.
_execution_flows = derive_execution_flows

_FRAMEWORK_GUIDANCE = {
    "react": "React composes the user interface from pages, reusable components, hooks, and state.",
    "next": "Next.js organizes a React web application around routes and page-level UI composition.",
    "laravel": "Laravel routes requests through middleware and controllers to application services and models.",
    "nestjs": "NestJS modules compose controllers and providers, with guards and interceptors around request handling.",
    "django": "Django commonly organizes web behavior around URL routing, views, models, and middleware.",
    "fastapi": "FastAPI commonly exposes Python functions as HTTP endpoints and composes request dependencies.",
    "express": "Express commonly composes a Node.js HTTP application from middleware and routes.",
    "spring": "Spring commonly composes backend behavior from configured application components and web endpoints.",
    "magento": "Magento organizes commerce behavior through modules, configuration, and extension mechanisms.",
}


def extract_architecture(model: RepositoryModel) -> ArchitectureModel:
    """Discover architectural concepts and relationships from a RepositoryModel."""
    relevance = analyze_relevance(model)
    model = relevant_model(model)
    evidence_store = (
        EvidenceStore(Path(model.root_path).resolve()) if model.root_path else None
    )
    source_text = read_model_sources(model, evidence_store=evidence_store)
    relationship_sources = read_relationship_sources(
        model, evidence_store=evidence_store
    )
    runtime_entry_points = find_entry_points(model, source_text)
    entry_points = find_entry_points(model, source_text, relationship_sources)
    framework = framework_key(model)
    components = discover_components(model, relationship_sources, include_features=len(relevance.areas) <= 12)
    relationships = discover_relationships(
        model, components, framework, relationship_sources
    )
    rank_components(model, components, relationships, relationship_sources, entry_points)
    score_significance(components, relationships, [])
    external_dependencies, data_stores = external_facts(model, relationship_sources)
    source_paths = {file.path for file in model.files if file.kind == "source"}
    public_api_paths = [
        path for path, content in relationship_sources.items()
        if Path(path).name == "__init__.py"
        and not set(normalized_parts(path)) & IGNORED_AREAS
        and any(
            import_candidates(import_path, path, source_paths)
            for _, import_path in public_imports(path, content)
        )
    ]
    symbols = {symbol.id: symbol for symbol in model.symbols}
    public_api_paths.extend(
        source.path for relation in model.relationships
        if relation.relationship_type == "EXPORTS"
        for source in [symbols.get(relation.source_id)]
        for target in [symbols.get(relation.target_id)]
        if source is not None and target is not None
        and source.path in source_paths and target.path in source_paths
        and not set(normalized_parts(source.path)) & IGNORED_AREAS
        and not set(normalized_parts(target.path)) & IGNORED_AREAS
    )
    if public_api_paths:
        min_depth = min(len(Path(path).parts) for path in public_api_paths)
        public_api_paths = sorted({
            path for path in public_api_paths if len(Path(path).parts) == min_depth
        })[:TOP_K_SMALL]
    public_entries = [
        target.id for entry in entry_points
        for _, import_path in public_imports(entry, relationship_sources.get(entry, ""))
        for target in [target_component(import_path, entry, components, source_paths)]
        if target is not None
    ]
    flow = derive_execution_flows(
        components, relationships, entry_points, external_dependencies, public_entries,
        require_execution_evidence=framework == "magento",
    )
    score_significance(components, relationships, flow)
    deployment = []
    file_names = {Path(file.path).name.lower() for file in model.files}
    if file_names & {"dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}:
        deployment.append("Container configuration is present.")
    if model.ci_cd_files:
        deployment.append("CI/CD configuration is present.")
    guidance = [
        sentence for key, sentence in _FRAMEWORK_GUIDANCE.items()
        if detect_framework(model, key)
    ]
    return ArchitectureModel(
        system_name=model.repository_name,
        system_type=classify_system_type(model, source_text.lower(), runtime_entry_points),
        description=system_description(model, relationship_sources, components, relevance),
        components=components,
        subsystems=derive_subsystems(components),
        layers=derive_layers(components),
        responsibilities=list(dict.fromkeys(
            responsibility
            for component in components
            for responsibility in component.responsibilities
        )),
        relationships=relationships,
        entry_points=entry_points,
        public_api_entry_points=public_api_paths,
        external_dependencies=external_dependencies,
        data_stores=data_stores,
        optional_integrations=find_optional_integrations(model),
        execution_flows=flow,
        detected_patterns=list(model.detected_patterns),
        recommended_learning_path=list(dict.fromkeys([
            *[path for path in model.onboarding_docs if Path(path).name.lower().startswith("readme")],
            *entry_points,
            *[area.path for area in relevance.areas],
            *[file for component in components for file in component.locations[:1]],
        ]))[:TOP_K_MEDIUM],
        framework_architecture=guidance,
        deployment_architecture=deployment,
        frameworks=list(model.frameworks),
        repository_relevance=relevance,
    )
