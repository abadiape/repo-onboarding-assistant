# Architecture and evidence semantics

The scanner builds a normalized `RepositoryModel` from repository metadata,
manifest contents, file names, and supported source evidence. Architecture
analysis turns that model into components, subsystems, layers, relationships,
entry points, integrations, data stores, and suggested learning paths.

Architecture boundaries are inferred from framework metadata, repository
layout, public API exports, source imports and type references, and listed
documentation/configuration. Feature boundaries with multiple layers and
uniquely matched public modules may also become components. Confidence
describes evidence strength; significance combines relevance with graph
connections, references from prominent components, and conceptual-flow
position. These are heuristics, not probabilities. Inferred edges are not
source-level call edges or runtime traces.

Repository relevance classifies application, infrastructure, vendor, and
generated paths before architecture inference. Vendor and generated trees are
not traversed. Detected custom modules, themes, workspace packages, and
layered business areas are prioritized in the overview and learning path.
Ownership and framework package grouping use conventions and may be
incomplete. Composer/npm lockfile names are grouped and deduplicated for
drill-down; they indicate declared or locked packages, not necessarily
installed packages.

Domain discovery groups project-owned modules and evidence from documentation,
source paths, and inferred external dependencies into domains, capabilities,
and onboarding priorities. Business insights separate evidence confidence,
estimated impact, and onboarding importance. Documentation-only mentions
remain low impact without corroborating module, source-path, or architecture
integration evidence. Scores are heuristic and are not measured revenue or
calibrated probabilities.

## Main implementation areas

| Module | Responsibility |
|---|---|
| `skills/onboarding_skill.py` | CLI and scan/analyze/render/write orchestration |
| `analyzers/repository_scan.py` | Repository inventory and file/byte scan budgets |
| `analyzers/safe_io.py` | Root-constrained path and bounded read helpers |
| `analyzers/scan_io.py` | Per-scan cache and shared evidence reads |
| `analyzers/architecture_analyzer.py` | Architecture model extraction and maps |
| `analyzers/domain_discovery.py` | Domains, capabilities, and technical priorities |
| `analyzers/business_insights.py` | Impact and onboarding rankings |
| `artifacts/` | Markdown, HTML, JSON, and Mermaid renderers |
| `skills/artifact_registry.py` | Artifact metadata and manifest registration |

See [detection.md](detection.md) for supported ecosystem signals and
[api_inventory.md](api_inventory.md) for API declaration semantics.
