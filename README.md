# Repository Onboarding Assistant

## Overview

Repository Onboarding Assistant is a repository intelligence and onboarding
platform. It builds reusable repository knowledge from a local source tree,
then turns that knowledge into architecture, domain, business, and onboarding
guidance.

The analysis moves from inventory discovery through architecture and domain
discovery, business insights, and narrative generation to a navigable
Knowledge Hub. It is a standalone skill built on the
[LLM Harness Lite Artifact API](https://github.com/abadiape/llm-harness-lite)
(version 0.2.0 or later); repository analysis and its models do not depend on
the harness.

## Current Capabilities

### Repository Inventory

The inventory discovers:

- Languages and selected frameworks from manifests, file extensions, and
  framework-specific conventions
- Normalized manifest dependencies, their source and scope, and dependency
  categories; Composer and npm lockfile entries are also collected
- Repository-relative file records, directory paths, detected conventions,
  top-level directories, important files, and onboarding documents
- Package managers, build backends, common test frameworks, and likely entry
  points
- Build and test suggestions, commands in relevant Markdown code blocks, CI/CD
  configuration files, and inline `run` commands in CI workflow YAML
- API operations declared in local OpenAPI 3.x and Swagger 2.0 JSON or YAML
  documents, and project-owned Magento `app/code/*/*/etc/webapi.xml` route
  declarations with best-effort local service contract details

Path conventions classify application, infrastructure, supporting, vendor, and
generated areas. Vendor and generated directory boundaries are recorded but
not traversed. Custom modules, themes, workspace packages, and layered business
areas are retained for exploration. Ownership and framework group labels are
heuristics.

Composer and npm lockfiles contribute distinct declared or locked package names
to namespace-level groups. Counts are deduplicated by package name, not
installation or version. Individual entries and group members remain available
for drill-down; large lists are summarized.

### Python AST and Framework/Convention Relationships

The scanner uses Python's standard-library AST parser to inventory modules,
packages, classes, functions, methods, declarations, containment, imports,
inheritance, interface implementations, decorators, static registrations,
likely tests, and package exports. After general relationship resolution,
the framework and convention resolver registry emits normalized relationships.
The complete results appear in `repository_knowledge.json`.
`repository_symbols.json` contains only the symbol catalog for call-graph
consumers. It is no longer a compatibility copy: consumers of its former
relationship or framework fields should read `repository_knowledge.json`.

Locations are repository-relative, with 1-based lines and 0-based UTF-8 byte
columns from the AST. Evidence retains the source line and resolver identifier.
Read or parse failures are logged without stopping the scan; invalid but
readable syntax still produces a module record.

AST extraction is lexical and never imports or executes analyzed code.

### Direct Python call discovery

The scanner reuses the parsed AST, symbol catalog, import bindings, and
relationship indexes to find call expressions. `call_graph.json` contains
`nodes` as existing symbol ID strings and `edges` with `caller_id`,
`callee_id`, the observed `callee_name`, repository-relative `file_path`,
1-based `line_number`, `confidence`, and `resolution_type`. An unresolved
callee has a null ID but retains its expression and location. Calls in
declaration decorators, defaults, and annotations belong to the enclosing
scope; module and class bodies use their existing symbol IDs.

Local functions, imported symbols, class methods, `self`/`cls` receivers,
and inherited methods are matched against the catalog. A single assignment
from a known constructor or a class-annotated parameter can support a
heuristic instance match; a resolved pytest fixture with a class-annotated
parameter provides framework-assisted evidence. Reassigned or ambiguous
receivers, unknown or multiple bases affecting inherited lookup, and dynamic
expressions remain unresolved. External functions,
dynamic dispatch, and general return types are not inferred. Explicit,
unambiguous import re-exports can be followed for call resolution; wildcard,
ambiguous, and dynamically assigned exports are not expanded.
The `CallConfidence` defaults in `analyzers/ast/call_resolver.py` centrally
configure scores: exact 1.0, imported 0.8, framework-assisted 0.6,
heuristic 0.3, and unresolved 0.0. These are static evidence levels, not
probabilities. The dashboard reports totals, resolved and unresolved counts,
and average confidence (0.0 for an empty graph). A call edge does not establish
runtime execution, dispatch, order, or reachability.

### Call graph traversal and analysis

`CallGraphIndex` builds incoming and outgoing adjacency indexes once from the
full symbol catalog and call sites. It can also load the generated artifacts:

```python
from analyzers.call_graph import CallGraphIndex

graph = CallGraphIndex.from_files("outputs/repository_symbols.json", "outputs/call_graph.json")
symbol_id = next(symbol.id for symbol in graph.symbol_index.values()
                 if symbol.qualified_name == "app.checkout")
callers = graph.incoming_calls(symbol_id)       # unique caller symbol IDs
callees = graph.outgoing_calls(symbol_id)       # unique resolved callee IDs
call_sites = graph.outgoing_call_sites(symbol_id)  # all CallEdge records
upstream = graph.upstream_dependencies(symbol_id, max_depth=3)  # symbol IDs
downstream = graph.downstream_dependencies(symbol_id, max_depth=3)
path = graph.find_path(symbol_id, downstream[0], max_depth=3) if downstream else None
analysis = graph.analyze()
```

Recursive queries use breadth-first traversal, exclude the starting symbol
even in cycles, and return each reachable symbol once. `find_path` returns a
shortest path including both endpoints, or `None` if no path is found. A depth
is a maximum number of edges; zero permits only a source-to-itself path.
Unknown IDs raise `KeyError` and invalid depth limits raise `ValueError`.
Only resolved call sites can be traversed; static reachability is not runtime
execution. `incoming_call_sites` and `outgoing_call_sites` preserve repeated
calls and source locations; the latter includes unresolved calls.

`call_graph_analysis.json` and the dashboard include all catalog symbols,
including those absent from the edge-only `call_graph.json` node list. Fan-in
and fan-out count distinct resolved caller and callee symbols, not call sites;
rankings contain the top ten nonzero counts, breaking ties by symbol ID. Root
symbols have no resolved incoming calls. Leaf symbols have no outgoing call
sites, including unresolved calls; isolated symbols are both roots and leaves.
Resolution statistics count call sites, and the resolution rate is the
fraction with a resolved callee ID (zero for no calls). The top unresolved
callee expressions are ranked by frequency. These measures describe static
discovery and are not proof of component importance or execution.

`call_graph_analysis.json` also reports weakly connected component sizes for
symbols participating in resolved calls, the fraction of all catalog symbols
participating in at least one resolved call, and the fraction with a resolved
incoming call (reachable in one or more directed steps, including self-calls).
Unresolved calls are excluded from these connectivity measures. Existing
root, leaf, and isolated counts retain their call-site definitions above.

`resolution_gap_report.json` classifies unresolved calls as framework,
third-party, standard-library, builtin, dynamic, repository-local, or unknown. Classification is
heuristic: repository-local entries are name matches, not resolved targets;
import evidence can be ambiguous or incomplete. Counts and unmatched import
evidence are included so uncertainty is visible. The scanner can infer a
fixture receiver from a uniquely resolved fixture returning a local class
directly, or an undecorated factory returning one directly; reassigned and
ambiguous receivers remain unresolved.

`model_relationships.json` separately reports observed Django `ForeignKey`,
`OneToOneField`, and `ManyToManyField` references in class bodies, with
unresolved targets retained. These relationships are not calls and are not
included in call-path traversal. Static declarations do not establish active
database configuration.

### Relationship details

- Imports are direct observations. Local target resolution is unique-name
  matching, not Python runtime resolution. Imports without a unique local
  target use `unresolved:python:` plus the observed import name. Package names
  come from repository paths; unique suffixes support source-root layouts, but
  search paths, re-export chains, wildcard exports, and dynamic symbols are not
  inferred.
- A class inheriting a locally identified `typing.Protocol`,
  `typing_extensions.Protocol`, `abc.ABC`, or `ABCMeta` base receives
  `IMPLEMENTS`; other bases receive `INHERITS`. This interface inference does
  not prove structural compatibility.
- Decorator application locations are retained. Decorator factories and
  computed bases remain unresolved. Unresolved decorator and relationship
  endpoints use `unresolved:python:` IDs.
- General static registration recognizes `register`, `add`, and
  `include_router` calls on receivers named `registry`, `container`, or
  `router`, or ending in those names after an underscore.
- Package exports come from initializer imports and literal `__all__` lists.
  Dynamic `__all__` and wildcard re-exports are not expanded. Test associations
  from names or local references are low confidence and do not prove coverage.
- `direct_observation` separates observed syntax from inferred interface,
  export, test, and resolver associations. Review evidence and confidence
  before drawing architectural or runtime conclusions.

Applicability comes from static imports, declarations, and dependency
inventory. Dependency presence alone does not establish framework usage.
Static declarations do not prove runtime activation.

**Supported resolvers**

- **FastAPI:** directly assigned `FastAPI` and `APIRouter` objects;
  `get`, `post`, `put`, `patch`, `delete`, `options`, `head`, and `api_route`
  decorators; direct `include_router` calls; and imported `Depends`
  providers. Literal routes and methods are retained; computed paths are
  partial declarations.
- **Flask:** directly assigned `Flask` and `Blueprint` objects, their
  literal `route` decorators and methods, and direct `register_blueprint`
  calls.
- **Django:** literal list or tuple `urlpatterns`, imported `path` or
  `re_path` calls, literal patterns, local function views, class views using
  `as_view`, literal or local-module `include` targets, and literal
  `ROOT_URLCONF` references. Dynamic URL lists and settings evaluation are
  not followed.
- **pytest:** imported `pytest.fixture` decorators and aliases, fixture
  parameters and dependencies, literal `pytest.mark.usefixtures` names, and
  literal `pytest.mark.parametrize` names and case counts. Directly
  parameterized names are not treated as fixtures; names selected by literal
  `indirect` options are. Dynamic indirect configuration is retained as partial
  evidence. These relationships aid test navigation, not coverage assessment.
- **Named static registrations:** `register`, `add`, and two-argument `bind`
  calls on receivers named `registry`, `container`, `router`, or `provider`,
  including names ending with those terms after an underscore.

**Resolver contract**

Additional resolvers are registered explicitly in `FRAMEWORK_RESOLVERS`; the
registry has no plugin discovery. A resolver supplies `framework`,
`resolver_id`, `detect(contexts)`, and `resolve(contexts)`. Its optional
`detection_signals(contexts)` method provides summary text. Resolvers without
it remain supported and report no signals.

Resolvers reuse normalized relationship types when semantics match:
`DECLARES_ROUTE`, `HANDLES_ROUTE`, `INCLUDES_ROUTER`,
`REGISTERS_COMPONENT`, `BINDS_IMPLEMENTATION`, `DEPENDS_ON_PROVIDER`,
`USES_FIXTURE`, `PARAMETRIZES_TEST`, and `CONFIGURES_URLCONF`.
Relationship records retain framework identity, resolver, declaration kind,
route, methods, receiver, token, and resolution metadata. Local endpoints
resolve only when unique; ambiguity is retained rather than selecting an
arbitrary candidate.

Confidence measures static evidence strength, not calibrated probability.
Resolver relationships do not establish activation, reachability, runtime
order, deployment, or effective configuration.

`repository_knowledge.json` contains the unified relationship inventory and
resolver summaries; `repository_symbols.json` contains only symbols.
`knowledge_hub.json` provides
the structured framework and convention relationship inventory used by the
Knowledge Hub, while the dashboard gives a concise summary and links to it.

Architecture Discovery uses resolved route declarations as possible entry-point
evidence and project-owned registration relationships as supporting evidence.
Fixture relationships are excluded from conceptual execution flows, and
symbol-level resolver relationships are not added wholesale to diagrams.
Framework relationships are not themselves call edges; dynamic calls and runtime
traces remain outside this static analysis.

### Architecture Discovery

Architecture Discovery combines repository structure and conventions with
bounded source, README, documentation, and configuration evidence to infer
components, responsibilities, relationships, subsystems, and supported
architectural layers. It recognizes feature boundaries containing multiple
layers and uniquely matched public modules. Resolved Python AST relationships
add evidence alongside existing lexical discovery; framework route declarations
can support entry-point evidence, while fixture relationships and low-level
framework details are excluded from conceptual execution paths. Diagrams focus on the repository's
components and relationships, and their legends include available evidence.

Components accumulate evidence across categories. Confidence measures support
for a component; significance combines relevance, distinct relationships,
references from prominent components, and position in the selected conceptual
flow. Significance is displayed as High (at least 0.55), Medium (at least 0.20),
or Low. The architecture JSON also retains relevance scores and locations.
File count alone does not determine priority.

External services and data stores are inferred from runtime dependencies,
top-level imports, and recognized runtime configuration. Recognized optional
integration dependencies are reported separately, with the manifest and extra
when available. An explicitly documented retrieval-as-tool integration is
shown as an optional branch, not a mandatory agent step.

For Magento, model and provider names are treated as cross-module conventions,
not as evidence of one shared domain layer or a specific integration role.
Architecture overviews summarize the detected module and theme layout rather
than treating an inherited README template as the current deployment's
authoritative description. Elsewhere, README descriptions remain attributed
to the README. A Python package initializer that re-exports local modules is
identified as a public API starting point, not necessarily a runtime entry
point.

Architectural insights also produce `entry_points.json`,
`architectural_hotspots.json`, and `execution_flows.json`, plus a
human-readable `call_flow_report.md`. Entry points combine supported framework
route relationships, Python script/CLI/job declarations, repository entry-file
conventions, and public exports for libraries; test, example, vendor, and
generated paths are excluded from these production-oriented findings. Internally,
route entry points are adapted from `HANDLES_ROUTE` relationships into shared
route facts; existing entry-point artifact fields remain unchanged. Hotspots
use resolved call-graph fan-in/fan-out, bounded dependency reachability, and
architecture significance as centrality approximations. Execution flows are
bounded paths through resolved local Python calls, starting at detected
symbols, with up to three paths per entry point and traversal depth eight; they
do not prove runtime reachability, ordering, or complete business
behavior. `repository_story.md` and the Knowledge Hub present these findings
with learning paths adapted to the detected repository archetype.

`architectural_flows.json` groups these bounded paths by their first
non-orchestration symbol after common entry-point wrappers. It retains the
original paths as evidence, a representative path, ordered activity labels,
and a structural prefix-length confidence (not runtime or semantic
confidence). Counts include paths from distinct entry-point declarations,
even when those paths are identical. These heuristic summaries do not establish
runtime behavior or a sequence across branches. Exact utility names are
filtered conservatively; callers can replace or disable the default list via
`FlowSynthesizer(utility_symbols=...)` when those names have domain meaning.

`architectural_capabilities.json` provides deterministic, onboarding-oriented
capability inferences grounded in multiple evidence types, including source
modules, symbols, architectural flows, and repository archetype. The default
catalog focuses on repository-analysis tools; other projects may have few or
no inferred capabilities. Generated output filenames are not evidence that
the analyzed repository implements those capabilities. Each capability includes
its matching evidence and heuristic confidence; it does not imply runtime
execution or business workflow discovery.

`architectural_workflows.json` synthesizes concise system-level workflows from
multiple capabilities, architectural flows, modules, and archetype evidence.
Its catalog-driven stages describe architectural
progression—not call order—and workflows require multiple capabilities and
independent evidence. The current catalog focuses on repository-analysis
workflows, so an application can have real operations without an inferred
workflow. The Knowledge Hub also lists detected code-level API route
declarations separately; these are static observations, not runtime workflows.
It shows up to five representative static call paths when available.
Redundant summaries whose identified paths are suffixes of longer paths are
omitted there and in Architecture & Evidence when their displayed details match;
the separate families remain in `architectural_flows.json`.
Descriptions and confidence are deterministic heuristics,
not AI summaries or runtime claims; the Knowledge Hub presents these workflows
after Architectural Capabilities. The Architecture & Evidence view omits
empty evidence sections and their navigation links.

### Evidence Fusion and Architectural Findings

The Knowledge Hub's `architecture.evidence_inventory` collects normalized
source identities and their origins from repository structure, symbols,
dependencies, entry points, hotspots, flows, capabilities, workflows, and
generated artifacts. Concept labels normalize common naming variants without
merging distinct entities. Explicit synthesis evidence, not name similarity
alone, connects sources to capabilities and workflows.

`architectural_findings.json` explains existing workflows that have linked
capabilities and at least two kinds of underlying evidence. Each finding
includes source records, explicit evidence links, and structured reasoning
steps. Contribution is the source-type weight multiplied by its confidence;
the finding score and confidence sum the strongest contribution per type.
Capabilities also retain structured reasoning chains alongside their original
evidence and confidence.
These scores are deterministic heuristics, not probabilities, independent
statistical evidence, runtime proof, or a ranking of workflows. The Knowledge
Hub displays a concise evidence summary before Architectural Capabilities;
the JSON retains the complete links and evidence.

### Onboarding prioritization

`onboarding_narrative.json` ranks the existing workflows, capabilities,
findings, and source files for a new contributor. The Knowledge Hub opens with
a Repository Guide and combines starting advice with the **Learning Path**. For example,
a repository analysis tool may suggest its repository-understanding workflow,
repository analysis capability, and a related finding, followed by stages for
foundations, architecture, and generated knowledge.

The deterministic score combines foundational name cues, confidence, diversity
of evidence types, linked coverage, static centrality, and entry-point signals.
Each recommendation includes its score, contributing factors, and evidence.
These scores are onboarding heuristics, not probabilities, runtime measurements,
or a claim that one design is better. The progression groups ranked workflows
and capabilities by broad name cues; missing or sparse evidence can produce
fewer stages. Source-file recommendations exclude test, vendor, and generated
paths. See the architecture artifacts for complete evidence and limitations.

### Domain Discovery

Repository archetype classification uses bounded README and manifest
descriptions, repository names, declared Magento dependencies, and project
layout. The selected archetype, heuristic confidence, evidence, and alternative
candidates are recorded in `knowledge_hub.json` and `domain_map.json`. An
unknown classification remains unknown rather than defaulting to a business
application. A sentence beginning with the name of a detected external
framework followed by "is" is not treated as evidence that the repository
itself is a framework.

For inferred business applications, Domain Discovery uses project-owned
module boundaries, documentation, source paths, and Architecture Discovery's
external dependency facts to suggest business domains, capabilities, and
integration boundaries. It places business-focused steps first in the
learning path. For other archetypes, including unknown, commerce-specific
inference is suppressed and technical reports and learning paths point to
matching source and documentation evidence. Their first-week guidance uses
up to five flexible steps, deduplicates documentation paths, and highlights
observed route handlers and their local imports when available; it does not
assume those imports execute at runtime.

### Business Analysis

Business Insights assesses evidence confidence separately from estimated
business impact and onboarding importance. It ranks modules, prioritizes
workflows, and recommends a first-week learning plan. Impact reflects workflow
categories: payment and order workflows are rated Critical; inventory, ERP,
shipping, and customer workflows are High when there is direct evidence.
Documentation-only mentions remain low impact unless supported by a custom
module, source path, or Architecture Discovery integration evidence.

Module recommendations favor domain representatives and use name-based
heuristics to defer some supporting customizations. Human-readable reports
show at most ten prioritized modules; the domain map retains the complete
inventory. Domain evidence appears in expandable report sections and the
domain map.

Narrative Generation combines architecture, domain, and business findings into
repository-specific stories, workflow guides, and onboarding briefs. It
prioritizes matched custom modules, capabilities, and configured integrations;
repository descriptions provide fallback context when direct business
evidence is unavailable.

### Knowledge Hub and Dashboard

The generated Knowledge Hub brings archetype evidence, technical topics or
business findings, architecture, an onboarding sequence, and an artifact
explorer together in an offline HTML experience. The Repository Guide
summarizes detected entry points and deduplicates repeated topic evidence by
path. A separate dashboard presents
onboarding content and architecture diagrams. When API declarations or
discovery warnings are found, the hub also provides a searchable API
Inventory. See [Knowledge Hub](#knowledge-hub) for details.

## Analysis Architecture

```text
Repository
    ↓
Inventory Discovery
    ↓
AST Extraction and Relationship Resolution
    ↓
Repository Knowledge Model
    ↓
Architecture Discovery
    ↓
Domain Discovery
    ↓
Business Insights
    ↓
Narrative Generation
    ↓
Knowledge Hub
```

This is a conceptual view of the processing flow, not a strictly linear data
dependency: later stages also consume earlier models directly.

1. **Inventory Discovery** scans the repository and enriches a
   `RepositoryModel` with files, dependencies, tooling, commands, and other
   observed or convention-based facts.
   **AST Extraction and Relationship Resolution** adds a reusable symbol and
   relationship inventory to that model before architecture discovery.
2. **Architecture Discovery** derives an `ArchitectureModel` of components,
   relationships, evidence, and architectural groupings.
3. **Domain Discovery** uses an independently determined repository archetype
   alongside inventory and architecture findings to identify relevant domains,
   capabilities, and integrations.
4. **Business Insights** prioritizes domain and architecture findings, or
   produces technical guidance for non-business archetypes.
5. **Narrative Generation** synthesizes those findings into stories, workflow
   guidance, and onboarding briefs.
6. **Knowledge Hub** aggregates the structured results into JSON and renders
   the offline HTML experience. Separate renderers produce Markdown, diagrams,
   the dashboard, and other artifacts.

Archetype classification runs after inventory discovery and before domain
discovery. Inventory-based onboarding analysis also contributes to the summary
and learning path.

## Repository Knowledge Model

Repository knowledge is represented by related, tool-independent models rather
than a single scanner report:

| Entity or finding | Current representation |
|---|---|
| Repository, files, directories | Metadata, relative paths, file roles, languages, and detected patterns in `RepositoryModel` |
| Dependencies | Manifest declarations and lockfile entries with source, scope, and category |
| Symbols and source relationships | Python AST declarations, package containment, observed imports, and normalized framework and convention relationships with source evidence in `RepositoryModel` |
| Components and architecture | Components, subsystems, layers, responsibilities, locations, and inferred flows in `ArchitectureModel` |
| Domains and capabilities | Inferred business domains, responsibilities, capabilities, and custom modules in `DomainDiscovery` |
| Integrations | Architecture dependency and data-store signals, optional integrations, and inferred business integration boundaries |
| Evidence and relationships | Supporting evidence on findings; architectural relationships with source, target, type, confidence, and evidence |
| Business insights | Domain impacts, module priorities, recommendations, and learning plans |

Inventory facts are kept separate from consumer-specific conclusions:
onboarding, architecture, and business analysis interpret the available
evidence for different purposes. Findings retain supporting provenance where
available, including source paths and, for some relationships, line locations.
Not every current finding has a detector identifier or a full source span.
Direct observations should be distinguished from inferences; unresolved or
unknown relationships must not be presented as certain.

## Analyzer Extensions

[`analyzers/analyzers.py`](analyzers/analyzers.py) runs `GenericAnalyzer`
followed by each applicable language analyzer. Implement the `Analyzer`
interface (`supports` and `analyze`) and add the analyzer to
`DEFAULT_ANALYZERS`; callers can also pass a custom analyzer sequence to
`scan_repository`. Analyzers enrich `RepositoryModel`, while artifact renderers
consume the resulting models separately.

Scanner helpers are grouped by file discovery, manifests, tooling, and
onboarding evidence. Architecture discovery separates evidence collection,
component and relationship inference, scoring, and model assembly from diagram
and report rendering. Business models live in `models/`, and business report
renderers live in `artifacts/`. Existing public analyzer import paths remain
available for callers.

## Module Map

| Module | Responsibility |
| --- | --- |
| `skills/onboarding_skill.py` | CLI and orchestration. `run_onboarding` chains `scan_phase` (repository to model), `analyze_phase` (returns an `AnalysisResult` NamedTuple), `render_phase` (artifacts built in memory) and `write_phase` (writes files and returns the registry). |
| `analyzers/safe_io.py` | Guarded file access: `safe_join` rejects absolute paths, `..` segments, symlinked components and paths outside the root; `safe_read_bytes`/`safe_read_text` cap size and return `None` on failure. |
| `analyzers/scan_io.py` | `ScanContext` (per-scan text cache and file index, optional `max_cache_bytes`), the `ContextVar`-backed `active_scan_context`, and `read_text_cached`/`read_json_cached`, so each manifest is read once per scan. |
| `analyzers/repository_scan.py` | `scan_repository`; enforces the `MAX_FILES`/`MAX_TOTAL_BYTES` budget and records a warning instead of failing. |
| `analyzers/constants.py` | Ignored directories and areas, read limits, and list caps shared across analyzers. |
| `artifacts/labels.py` | `framework_label` and `relationship_label` shared by the dashboard and Knowledge Hub. |
| `artifacts/escaping.py` | `escape_html` and `inline_code` used by the renderers. |

Isolation: every `scan_repository` call creates its own `ScanContext`, so
consecutive or concurrent scans of different roots never share cached text.

## Running the Skill

From the repository root:

```bash
pip install -r requirements.txt
python -m skills.onboarding_skill /path/to/repository
python -m skills.onboarding_skill /path/to/repository --output-dir ./my-output
python -m skills.onboarding_skill /path/to/repository --module-graph packages/my-package
```

Run it from the repository root with `python -m skills.onboarding_skill`. Use `--quiet` to suppress progress output or `--verbose` for debug diagnostics on stderr. The optional
`--module-graph` argument accepts a detected repository-relative area listed in
`architecture_map.json` or the dashboard and generates `module_graph.mmd`.
An unknown area is reported as an error. Skill metadata is in
[`skills/skill.yaml`](skills/skill.yaml); its entry point and capability paths
are relative to that file.

To check that two runs produced the same artifacts, ignore the timestamp in
`manifest.json`:

```bash
diff <(jq 'del(.generated_at)' run_a/manifest.json) <(jq 'del(.generated_at)' run_b/manifest.json)
```

The manifest also records output paths, so compare runs written to
equally named directories or expect path differences.

Run the tests with:

```bash
pytest tests/ -v
```

The mandatory call-graph integrity tests read `outputs/repository_symbols.json`
and `outputs/call_graph.json`; generate them first, as `outputs/` is not
tracked. To validate a different output directory without overwriting existing
artifacts, run
`CALL_GRAPH_ARTIFACT_DIR=/path/to/output pytest tests/integration/test_call_graph_integrity.py -v`.
Add `-s` to display symbol, node, and edge counts. Missing artifacts fail the
suite rather than silently skipping the integrity gate. Dangling edges are
reported with caller, callee, file, and line for the first 20 failures.

## Generated Artifacts

By default, the skill writes to `outputs/`:

| Artifact | Description |
|---|---|
| `summary.md` | Technologies, structure, reading suggestions, and documented setup and CI commands |
| `learning_path.md` | Suggested sequence for becoming productive |
| `repository_map.json` | Serialized `RepositoryModel`, including metadata, dependencies, directories, files, and detected patterns |
| `repository_knowledge.json` | Symbols, unified relationships, framework and convention relationships grouped by type, resolver summaries, and unresolved declarations with source evidence |
| `call_graph.json` | Static Python call edges and existing symbol IDs, including unresolved call expressions |
| `call_graph_analysis.json` | Call graph connectivity, ranked symbols, and resolution statistics |
| `resolution_gap_report.json` | Heuristic unresolved-call classifications and possible local candidates |
| `model_relationships.json` | Django model field references, separate from call paths |
| `repository_symbols.json` | Symbol catalog for call-graph traversal; relationship data is in `repository_knowledge.json` |
| `architecture_summary.md` | System narrative, responsibilities, conceptual flow, and recommended exploration order |
| `architecture_map.json` | Components, subsystems, layers, relationships and evidence, scores, entry points, integrations, repository relevance, and grouped dependencies |
| `architectural_flows.json` | Deterministic flow families, representative activities, and original static call-path evidence |
| `architectural_capabilities.json` | Deterministic capability inventory with confidence, source references, and matching evidence |
| `architectural_workflows.json` | Deterministic, multi-capability system workflows with ordered stages and supporting evidence |
| `architectural_findings.json` | Evidence-backed architectural findings and reasoning chains |
| `onboarding_narrative.json` | Ranked recommendations, explanations, and a staged learning path |
| `onboarding_experience.json` | Score-free onboarding overview, recommendations, concepts, learning steps, files, and areas to defer |
| `repository_overview.md`, `repository_overview.json` | Human-facing repository purpose, primary workflow and capability |
| `recommended_files.json` | Repository-relative reading suggestions with reasons and priorities |
| `ignore_for_now.json` | Detected supporting or generated areas to revisit when needed |
| `business_domains.md` | Inferred responsibilities, value, impact, starting modules, learning guidance, and expandable evidence |
| `business_capabilities.md` | Capabilities grouped by business workflow and inferred external ownership boundaries |
| `onboarding_priorities.md` | Suggested one-week business-first learning order and areas to defer |
| `domain_map.json` | Structured archetype, domains, capabilities, integrations, custom modules, priorities, and business-impact assessments |
| `executive_summary.md` | Concise repository purpose, value areas, and initial focus |
| `critical_modules.md` | Top ten modules with domain ownership, impact, and rationale; remaining modules are retained in the domain map |
| `first_week_onboarding.md` | Business-focused daily plan or flexible technical learning sequence |
| `business_insights.md` | Prioritized value areas, integration boundaries, and recommendations to confirm with maintainers |
| `business_story.md` | Inferred purpose, business flow, primary domains, integrations, and initial focus |
| `critical_workflows.md` | Capability-based workflow guides with domains, modules, and onboarding significance |
| `first_week_story.md` | Five-day learning sequence grounded in discovered business priorities |
| `repository_story.md` | Repository-specific business flow, domain evidence, patterns, and customizations |
| `business_risk_story.md` | Inferred business sensitivity for onboarding, not an operational risk assessment |
| `first_day_briefing.md` | First-day overview and recommended learning sequence |
| `system_overview.mmd` | High-level component relationship diagram |
| `execution_flow.mmd` | Inferred conceptual flow or a labeled association path |
| `subsystem_map.mmd` | Components grouped by architectural boundary |
| `module_graph.mmd` | Optional diagram scoped to the area selected by `--module-graph` |
| `knowledge_hub.json` | Structured aggregate used to generate the hub, including framework and convention relationship evidence |
| `knowledge_hub.html` | Primary offline onboarding experience with framework and convention relationships and source evidence |
| `dashboard.html` | Standalone dashboard with available analysis sections, concise static resolver summary, embedded Mermaid source, and learning-path content |
| `manifest.json` | Artifacts registered through the harness API |

For non-business archetypes, several business-named Markdown files contain
repository-specific technical topics and learning guidance instead of
commerce-focused findings.

## Knowledge Hub

Open `knowledge_hub.html` from the output directory. It embeds the content of
`knowledge_hub.json` and works from a local file without a server or network
connection. Its SVG visualizations support zoom, drag-to-pan, fullscreen, and
export. They summarize inferred architecture relationships, conceptual flow,
and workflow/domain associations rather than executing Mermaid.
The hub uses Inter and JetBrains Mono when installed, with system font fallbacks
to remain offline. Confidence badges are green at a displayed 80% or above and amber below;
these colors are visual cues for heuristic values, not probabilities or rankings.
The architecture relationships diagram shows an arrow per source and
relationship type, grouping its destinations in the right-hand box. Large
listings continue in additional boxes. Across the diagrams, bold dark source
names, blue destination names, and violet relationship labels distinguish the
two ends from the action above each arrow.
The Repository Guide combines the purpose and expandable analysis details.
Related source files and multiple example component locations are shown on
separate rows with alternating backgrounds.
The opening views also present capabilities, workflows, and a task-oriented learning path
with starting advice, reasons for reading each file, and areas to
defer. These views avoid ranking metrics; analysis details retain diagnostic
evidence and scores.
When available, the Learning Path includes a representative entry point,
resolved static call path, local imports, domain source leads, and detected
integration signals. These are investigation starting points, not runtime traces.
Simple Django regular-expression routes are simplified in the Learning Path;
matching constraints and parent prefixes may be omitted. The original expression
is available in the Architecture & Evidence view.
Magento module discovery recognizes `app/code/<owner>/<module>` directories
even beneath a source root such as `src/`. Module business-domain matches
are based on names and paths, not proof of deployment or operational importance.
When no module has a domain match, the hub labels them module candidates rather
than critical modules.
Capabilities & Workflows presents the full capability list, with foundational
concepts first, alongside workflow summaries, stages, contributing capabilities,
distinct important findings, and links to supporting architecture evidence.
Empty capability and workflow sections are omitted, while available route,
call-path, and finding evidence remains visible.
When business workflow leads are available, Capabilities & Workflows links to
them in the Business view. These capability, domain, and module associations
are heuristic leads, distinct from multi-evidence architectural workflows and
not verified execution sequences.
For business domains without a detected custom module, the Business view can
suggest application source files matched by path name; these are investigation
leads, not an inferred execution or learning order.
Suggestions are inferred from static repository data; missing information is
left unidentified, and maintainers can help validate the guidance.
Artifact Explorer pairs each generated file with a brief description from its
artifact registration and its size at report generation; unknown descriptions
or sizes are identified without guessing. Files of at least 25 MiB are flagged
because opening them in an editor may be slow or fail.
When a root Markdown README has a Features or Capabilities section, Repository
Guide presents its feature statements alongside up to two source symbols matched
by name. These are unverified claims and investigation leads, not proof of
functionality, completeness, deployment, or marketing claims; unmatched statements
remain labeled as unverified. The display is limited to 30 statements.
Feature extraction reads at most the first 200,000 characters of the README.
If the README is absent or none of the extracted statements has a source-name
match, this optional section is omitted and the existing analysis is unchanged.
Architecture & Evidence groups execution paths by entry point, shows their shared
starting steps once, and lets readers expand the paths where they diverge. When
paths are omitted, it links to the full execution-flow artifact. Layer components
are listed separately, with large lists bounded and linked to the architecture map.
The map also contains the complete component and relationship lists. Django
regular-expression entry points show a simplified pattern when possible, with
the exact expression retained for its constraints and anchors. Representative
architectural paths show each symbol as a separate step, and symbol relationship
entries separate their endpoints from the evidence and source excerpt.
Symbol relationship evidence is grouped into compact, expandable cards. Each
open card initially shows five examples and can reveal up to 100. Larger groups
link to the complete relationship artifact.
The Knowledge Hub groups framework and convention relationships by normalized
type, initially shows up to five examples per type, and allows additional
relationships to be expanded in place up to 100 per type, with their source
evidence and resolution metadata. Larger groups link to the complete artifact.
Expanding entries reveals evidence already included in the offline
document; it does not trigger additional analysis or network retrieval.
Framework and convention findings include evidence scope: primary source, tests,
test fixtures, examples, documentation, other, or a mixture. Fixture-only
evidence is not proof that the product runs a framework. Scope describes
provenance, not runtime activation, and does not change confidence or resolution;
primary technology detection is a separate interpretation. Scope counts may
overlap when one relationship has evidence in multiple scopes.

The separate dashboard loads a pinned Mermaid.js release from jsDelivr to
render its diagrams. Its HTML and Mermaid source are embedded; if the CDN is
unavailable, users can still view or copy the source. System overview and
subsystem diagrams use at most 15 nodes, aggregating large models and showing
an "Other" count when areas do not fit. The full area list is available in the
architecture map and dashboard.

### API Inventory

The inventory discovers operations in OpenAPI 3.x and Swagger 2.0 documents
(JSON or YAML) and project-owned Magento route declarations. The hub displays
findings or discovery warnings when either is present, and
`knowledge_hub.json` contains the same inventory. Declarations are grouped by
path in case-insensitive alphabetical order with expandable methods; duplicate
declarations remain separate with their sources. The inventory can be
generated from a local clone without a running environment.

OpenAPI and Swagger operations include the document version, source, and
available operation ID and summary. Their direction is **unknown**: a document
alone does not establish whether the project exposes or consumes an API, or
whether it is used or deployed. Local path-item references within a document
are followed; unresolved, cyclic, conflicting, and external path references
are reported. External references are not fetched. Discovery is limited to
JSON and YAML files, with a 10 MB limit per candidate specification; malformed
or oversized candidates are reported. The inventory does not extract
specification parameters, schemas, callbacks, webhooks, or outbound calls.

For Magento, the inventory reads project-owned `webapi.xml` routes, preserving
duplicate declarations and overrides with their service and access resources.
Malformed route files are reported. PHP contract extraction is best-effort, and
configured parameter values are intentionally omitted.

Paths are source declarations, not complete URLs: base URLs, REST or store
prefixes, deployed code, module enablement, and overrides can vary by
environment. Routes may be called by storefront code or external clients, and
implementations may use local data or external services. Magento extraction is
not a complete OpenAPI specification: vendor and platform routes, outbound
calls, inherited contracts, resolved dependency injection, runtime module
activation, request/response schemas, and endpoint criticality are not
determined. Confirm effective routes and checkout dependencies with maintainers
or the running deployment.

## Scope and Limitations

- **Static analysis is bounded.** Python call-graph discovery resolves selected
  local call patterns; it does not resolve arbitrary calls or model runtime
  dispatch. Architecture inference also uses best-effort lexical checks for
  imports/re-exports, type and class references, registrations, documentation,
  and configuration, combined with framework and layout conventions. Import
  edges require a unique match to a model-listed local source file; unresolved
  imports are omitted. Configuration registration discovery recognizes
  provider/binding/registration sections in YAML, not full dependency-injection
  resolution.
- **Python AST and resolver support is intentionally narrow.** Python parsing is
  standard-library only. Framework resolvers recognize only the declarations
  documented above and require import or declaration evidence. They do not
  evaluate factories, decorators, loops, dynamic collections, overrides,
  reflection, runtime registries, settings, environment-dependent inclusion,
  generated code, or application-factory execution. A syntax declaration is
  not proof of runtime activation or deployment. Framework packages need not
  be installed, and are never imported by the analyzer.
- **Sampling is incomplete.** Relationship evidence is sampled from at most
  120 model-listed files, up to 24 KB per file and 400 KB total. Root README
  and configuration, entry points, selected public APIs, and documentation
  are prioritized; remaining files are interleaved by directory. Generated
  Magento static and preprocessed assets are excluded from architectural
  inference. Lockfiles do not prove packages are installed, and missing
  lockfiles limit dependency visibility because vendor manifests are not
  traversed.
- **Scores and boundaries are heuristic.** Confidence values are not
  calibrated probabilities, and business impacts are not measured revenue.
  Architectural layers, ownership, module roles, domains, capabilities, and
  integrations are suggestions, not authoritative runtime or business
  boundaries. Conservative archetype filtering may omit business concepts in
  mixed-purpose repositories. Confirm priorities, integration criticality,
  runtime activation, and ownership with maintainers.
- **Flows are not runtime traces.** Diagram paths and narrative links are
  onboarding hypotheses, not observed call order or operational risk.
  Imports and references do not prove calls. For Magento, imports and type
  references alone do not establish an execution sequence; when execution
  evidence is absent, the execution-flow artifact may show a labeled
  association path whose edges may come from different modules.
- **Integration signals are not deployment verification.** Documentation
  mentions and development/optional dependencies do not establish runtime
  integrations. Profile-gated Compose services, disabled YAML sections, and
  example, local, or development configuration are excluded; conservative
  filtering may miss integrations. Optional dependencies and runtime signals
  do not prove a service is active.
- **Commands are evidence, not execution instructions.** Documented commands
  are surfaced but not executed. Build and test suggestions inferred from
  manifests are heuristics; prefer commands declared by the project or CI
  when they disagree.

Repository inspection is read-only and does not execute arbitrary project code.
Generating artifacts writes to the selected output directory.

## Project Layout

```text
repo-onboarding-assistant/
├── skills/                  # Skill instructions, metadata, CLI, and artifact registration
├── analyzers/               # Inventory, architecture, domain, and business analysis
├── models/                  # Repository, architecture, domain, and business models
├── artifacts/               # Report, dashboard, Knowledge Hub, and diagram renderers
├── templates/               # Reference output templates
├── outputs/                 # Default generated artifacts
└── tests/                   # Scanner, analyzer, and end-to-end tests
```

[`skills/SKILL.md`](skills/SKILL.md) describes how the skill is invoked by its
host.
