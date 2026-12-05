# Repository Architecture Audit

**Audit date:** 2026-12-03

**Scope:** Current tracked source, project configuration, tests, and documented behavior.
**Method:** Static source and dependency inspection, repository-wide technology-reference counts, source-size and AST-structure measurements, and review of the test/CI layout. No runtime performance benchmark or production workload data was available; scalability judgments are therefore qualitative.

## 1. Executive Summary

The project has a sound, recognizable pipeline: repository inventory is normalized into a shared model, specialized analyzers add architecture and domain interpretations, and renderers produce reports and onboarding artifacts. There are useful extension seams (`Analyzer`, parser and resolver registries), a meaningful evidence/provenance model, explicit scan budgets, and focused tests for major subsystems. This is a capable, actively structured codebase rather than a single-script prototype.

The principal weakness is that the shared boundaries are not consistently used. Framework and entry-point knowledge is repeated across inventory, AST, architecture, onboarding, and presentation code. The AST framework resolver module and HTML renderer have grown into large, branch-heavy units. Several outputs transform evidence into new, partly overlapping schemas, and some analysis modules import artifact renderers directly. These pressures make new framework support and future language-independent analysis more expensive than the top-level module layout suggests.

| Quality dimension | Rating | Assessment |
|---|---|---|
| Overall architecture quality | **Good** | Clear scan → analysis → render phases, typed domain models, bounded static analysis, and tests. Cross-layer imports and repeated detection knowledge prevent an Excellent rating. |
| Maintainability | **Acceptable** | Most responsibilities have dedicated modules, but the largest renderers and resolver/inference functions carry high change risk. |
| Extensibility | **Good** | Analyzer, parser, and framework-resolver protocols/registries are real extension points. Parser injection is not exposed by the repository scan entry point, and framework rules are not unified with inventory/architecture rules. |
| Testability | **Good** | 32 focused test modules cover scanner, AST, framework resolution, graph behavior, pipeline, and artifact paths; CI runs lint, type checking, artifact generation, and pytest. Test coverage percentage is not available. |
| Cohesion | **Acceptable** | The top-level packages have understandable themes, but `RepositoryModel`, `render_phase`, and `discover_relationships` combine substantial concerns. |
| Coupling | **Acceptable** | No broad package-wide cycle was found, but the AST resolver subsystem has deferred-import cycles; analyzers also reach into `artifacts`, and several stages mutate/pass the same broad model. |
| Readability | **Acceptable** | Names and package organization are generally descriptive. Very long functions, mixed inference strategies, and encoded framework-specific strings raise local cognitive load. |
| Future scalability | **Acceptable** | File, byte, candidate, and result limits make behavior bounded. Full scanning/parsing plus repeated filesystem walks and a large text cache can still be costly on large monorepos. |

**Bottom line:** The architecture is modular in its file layout and evidence-rich in its intent, but increasingly distributed in its rules and schemas. The best next move is to strengthen the shared evidence/resolution boundary—not to introduce a broad, dynamically loaded plugin platform.

## 2. Repository Structure Analysis

### Major subsystems and dependency direction

```text
repo-onboarding-assistant/
├── skills/
│   ├── onboarding_skill.py       CLI/composition root; scan → analyze → render → write
│   └── artifact_registry.py      output artifact registration and result types
├── analyzers/
│   ├── repository_scan.py        repository inventory and scan orchestration
│   ├── scan_*.py                 file walking, manifests, tooling, onboarding evidence, scan I/O
│   ├── analyzers.py              manifest/convention analyzers and analyzer extension protocol
│   ├── ast/                      parser, symbol/import resolution, call graph and framework rules
│   ├── architecture_*.py         architecture components, relationships, flows, scoring, evidence
│   ├── repository_relevance.py   ownership/relevance filtering
│   ├── domain_*.py               domain and workflow inference
│   ├── business_insights.py      priorities, impacts, and technical/business recommendations
│   ├── narrative_*.py            narrative assembly
│   └── evidence_fusion.py        evidence inventory, reasoning chains, and findings
├── models/
│   ├── models.py                 repository inventory and scan/AST state
│   ├── symbols.py                symbols, evidence, relationships, and call edges
│   └── architecture/domain/business/onboarding models
├── artifacts/
│   ├── knowledge_hub_data.py     structured aggregate for the Knowledge Hub
│   ├── knowledge_hub.py          offline HTML rendering
│   ├── dashboard.py              dashboard rendering
│   ├── architecture_*.py         diagram and architecture-report rendering
│   └── business/domain/narrative renderers and shared escaping/labels
├── templates/                    output templates
└── tests/                        focused unit/integration suites and synthetic fixtures
```

The intended dependency flow is **scan and parse → normalized models → analysis → artifact rendering**. The principal orchestration is in `skills/onboarding_skill.py` (`scan_phase`, `analyze_phase`, `render_phase`, and `write_phase`). `README.md` describes the conceptual sequence as inventory, AST relationships, architecture, domain, business insights, narrative, and Knowledge Hub (`README.md:423`).

### Architectural layers and responsibilities

- **Interface/composition:** `skills/onboarding_skill.py` calls concrete analyzers and renderers, constructs roughly forty output entries, and writes them. It is an understandable composition root, but it knows many output formats and concrete modules.
- **Inventory and source access:** `analyzers/repository_scan.py`, `scan_files.py`, `scan_dependencies.py`, `scan_tooling.py`, `scan_onboarding.py`, and `scan_io.py` discover repository facts. `ScanContext` provides a per-scan cache; the scanner enforces file/byte limits.
- **Static structure and detection:** `analyzers/ast/` parses supported source, builds symbols/relationships, resolves calls, and applies framework/convention resolvers.
- **Interpretation:** architecture, relevance, domain, workflow, business, and narrative modules transform repository facts into increasingly inferential models.
- **Presentation:** `artifacts/` produces JSON-adjacent data, Markdown, HTML, and diagrams. Some render functions are re-exported from analyzer modules to preserve older import paths.
- **Data contracts:** `models/` defines dataclasses for repository, AST, architecture, domain, business, narrative, and onboarding outputs.

### Dependency relationships, cycles, and hotspots

- **AST import-cycle cluster:** `relationship_resolver.py` imports `frameworks.py`, `call_resolver.py`, and `model_references.py` inside `resolve_relationships`; all three import `Context` or AST helpers back from `relationship_resolver.py`. The deferred imports avoid an eager import failure, but create a cycle in the logical dependency graph and make changes to resolver contracts sensitive (`analyzers/ast/relationship_resolver.py:354,385`; `analyzers/ast/frameworks.py:11`; `analyzers/ast/call_resolver.py:9`; `analyzers/ast/model_references.py:8`).
- **God/overloaded modules:** `artifacts/knowledge_hub.py` is 1,441 lines; `analyzers/ast/frameworks.py` is 1,231 lines; `analyzers/architectural_insights.py` is 625 lines; `skills/onboarding_skill.py` is 497 lines. The first is particularly concentrated: `render_knowledge_hub_html` alone is 925 lines.
- **Architecture inference hotspot:** `architecture_relationships.py` combines convention edges, AST-derived edges, lexical import/reference matching, YAML registrations, and documentation-based relationships in `discover_relationships` (`:125`).
- **Model hotspot:** `RepositoryModel` is the shared carrier for inventory, dependencies, AST symbols, relationships, framework resolution, call edges, and onboarding fields (`models/models.py:36`). This enables reuse but lets many stages share and mutate one large object.
- **Layering leak:** `architecture_analyzer.py` imports diagram and report renderers from `artifacts/`; `domain_discovery.py` similarly imports domain report functions. Analyzer modules consequently own some presentation-facing exports, and artifact code is not strictly downstream.
- **High fan-in modules:** `models.models`, `models.architecture_model`, `models.symbols`, and `analyzers.constants` are widely shared; they are useful common contracts, but changes to them have broad impact.
- **Compatibility aliases:** explicit re-exports and `ruff: noqa: PLC0414` occur in several analyzer modules to preserve previous import paths. This is deliberate compatibility overhead, but it obscures the canonical owner of some render functions.

## 3. Technology Knowledge Distribution

The table reports **whole-word occurrences across tracked files**, case-insensitive except `Go` (case-sensitive to avoid counting the ordinary verb); totals include tests and documentation, not just production logic. `Files Referencing It` names the primary production files containing detection, framework interpretation, route presentation, or language handling. Test and documentation references account for the difference between production paths and the repository-wide file count.

| Technology | Files Referencing It (production logic) | Occurrences / tracked files | Centralized? | Risk Level |
|---|---|---:|---|---|
| Django | `analyzers/analyzers.py`, `analyzers/ast/frameworks.py`, `analyzers/ast/model_references.py`, `analyzers/architectural_insights.py`, `analyzers/architecture_analyzer.py`, `analyzers/architecture_concepts.py`, `analyzers/onboarding_experience.py`, `analyzers/resolution_gaps.py`, `analyzers/route_display.py`, `artifacts/knowledge_hub.py` | 148 / 26 | No; manifest, AST, model-reference, entry-point, and UI knowledge is spread across layers | **High** |
| Flask | `analyzers/analyzers.py`, `analyzers/ast/frameworks.py`, `analyzers/architectural_insights.py`, `analyzers/onboarding_experience.py`, `analyzers/resolution_gaps.py`, `artifacts/knowledge_hub.py` | 65 / 16 | Partly; AST rules are grouped, but route/UI semantics are repeated downstream | **High** |
| FastAPI | `analyzers/analyzers.py`, `analyzers/ast/frameworks.py`, `analyzers/architectural_insights.py`, `analyzers/architecture_analyzer.py`, `analyzers/architecture_concepts.py`, `analyzers/architecture_relationships.py`, `analyzers/architecture_scoring.py`, `analyzers/onboarding_experience.py`, `analyzers/resolution_gaps.py`, `artifacts/knowledge_hub.py`, `artifacts/labels.py` | 145 / 27 | No; detection and route relationships are centralized only within their individual layers | **High** |
| React | `analyzers/analyzers.py`, `analyzers/architecture_analyzer.py`, `analyzers/architecture_concepts.py`, `analyzers/architecture_relationships.py` | 30 / 10 | Partly; inventory and architecture rules are separate | **Medium** |
| Next.js | `analyzers/analyzers.py`, `analyzers/architecture_analyzer.py` | 6 / 5 | Mostly; small rule set, but the architecture layer separately interprets it | **Medium** |
| Vue | `analyzers/analyzers.py`, `analyzers/architecture_concepts.py`, `analyzers/scan_files.py` | 7 / 4 | Partly; language/file recognition and framework interpretation are separate | **Medium** |
| Angular | `analyzers/analyzers.py` | 4 / 2 | Mostly; one production detection mapping, with docs/tests references | **Low** |
| Express | `analyzers/analyzers.py`, `analyzers/architecture_analyzer.py`, `analyzers/architecture_concepts.py` | 9 / 5 | Partly; detection and architecture guidance are separate | **Medium** |
| Spring | `analyzers/analyzers.py`, `analyzers/architecture_analyzer.py`, `analyzers/architecture_concepts.py` | 12 / 6 | Partly; dependency detection and architecture interpretation are separate | **Medium** |
| Laravel | `analyzers/analyzers.py`, `analyzers/architectural_insights.py`, `analyzers/architecture_analyzer.py`, `analyzers/architecture_concepts.py`, `analyzers/architecture_relationships.py`, `analyzers/scan_tooling.py` | 36 / 10 | No; multiple analyzer and architecture modules contain Laravel-specific rules | **High** |
| ASP.NET | None | 0 / 0 | No implementation found | **Low (unsupported)** |
| Go | `analyzers/scan_files.py`, `analyzers/scan_tooling.py` | 5 / 3 | Mostly; language, manager, and build/test recognition live in scan modules | **Low** |
| Rust | `analyzers/scan_files.py`, `analyzers/scan_tooling.py` | 4 / 3 | Mostly; language, manager, and build/test recognition live in scan modules | **Low** |

**Interpretation:** Technology facts do not live in one registry. The main independent rule locations are: manifest/convention detection in `analyzers/analyzers.py`, language and manifest recognition in `scan_files.py` and `scan_tooling.py`, Python framework-resolution rules in `analyzers/ast/frameworks.py`, and framework-specific architecture vocabulary/relationships in `architecture_concepts.py` and `architecture_relationships.py`. Entry-point and output consumers add further framework strings (`architectural_insights.py`, `onboarding_experience.py`, `artifacts/knowledge_hub.py`). This is purposeful layering in part, but it means framework additions need coordinated updates and tests across multiple locations.

## 4. Detection Architecture Review

### Current detection flow

1. `scan_repository` validates the path, creates a per-scan `ScanContext`, indexes files subject to scan limits, and collects languages, docs, dependencies, tooling, entry-point conventions, API specifications, and other inventory (`analyzers/repository_scan.py:53,74`).
2. `GenericAnalyzer` and language analyzers enrich the mutable `RepositoryModel`. `NodeJsAnalyzer`, `PythonAnalyzer`, and `PhpAnalyzer` use manifest/dependency and layout heuristics. Spring/.NET and some framework names are handled in generic conventions (`analyzers/analyzers.py:12,80,143,194,247`).
3. `collect_symbols` selects a parser by file extension, parses source, builds symbols and import relationships, then invokes relationship, model-reference, framework, and call resolvers (`analyzers/ast/resolver.py:17,126`; `relationship_resolver.py:354`).
4. `FrameworkResolverRegistry` evaluates built-in FastAPI, Flask, Django, pytest, and static-registration resolvers. Resolver outputs are normalized `Relationship` records with evidence and framework metadata (`analyzers/ast/frameworks.py:15,368,502,598,758,1107,1112`).
5. Architecture discovery combines AST relationships with directory/class/module concepts, bounded lexical source scans, configuration, CI, and documentation; domain and business analysis then add further heuristics.

### Heuristics, patterns, and evidence

- **Evidence origins:** file extensions and path layout; dependency manifests and lockfiles; repository filenames; Python declarations/imports/AST; OpenAPI/Swagger and Magento API XML; selected configuration, CI, Docker, README, documentation, and source text.
- **Pattern matching:** regex/string rules identify package manifests, language/framework names, module concepts, imports/re-exports, class references, documentation relationships, archetypes, domain keywords, and workflow evidence.
- **Manifest inspection:** `scan_dependencies.py` extracts declarations for npm, Python, Composer, Maven/Gradle, Cargo, and Go modules. `scan_tooling.py` detects languages, package managers, build tools, tests, and suggested commands. Several manifest readers use targeted text/regex parsing rather than complete parsers.
- **Framework identification:** dependency/file heuristics in `analyzers.py` and Python AST resolver detection in `ast/frameworks.py` are distinct signals. Architecture concept rules then decide how already-detected frameworks affect components and relationships.
- **Archetype identification:** `repository_archetype.py` scores bounded README/name/manifest text and a few layout conventions; this is a separate lexical classifier, not a result of a unified detector pipeline.
- **Entry-point identification:** conventional filenames are gathered by `scan_onboarding.py`; Python AST decorators/main guards are inspected in `architectural_insights.py`; architecture entry-point rules are implemented separately in `architecture_structure.py`. Results are subsequently merged/deduplicated.

### Assessment

- **Rules are cleanly separated in some places:** scan helpers are split by concern; analyzers implement a small `supports`/`analyze` protocol; AST parser and resolver protocols exist; the framework resolver registry sorts and deduplicates relationship records.
- **They are not cleanly separated end to end:** a framework’s manifest recognition, AST declarations, conceptual layout, entry-point label, and report/UI rendering can each require separate rules. These are not always duplicate algorithms, but they duplicate framework identity and data-shape knowledge.
- **Duplicated heuristics are material:** framework signals overlap between inventory and AST resolution; route classification appears as string maps/sets in `architectural_insights.py`, `onboarding_experience.py`, and `knowledge_hub.py`; conventional entry points overlap between file-name rules, AST rules, and architecture analysis. Confidence/provenance are not uniformly carried through all of these paths.
- **Classification:** **Hybrid architecture**—rule-based scanners and analyzers, a bounded AST resolver/registry for Python, lexical architecture/domain classifiers, and a multi-stage consumer pipeline. The AST framework component is registry-based, but there is no dynamic plugin discovery or repository-wide detector registry.

## 5. Evidence Flow Analysis

```text
Repository files/manifests/docs
        ↓
scan_repository + ScanContext + file/dependency/tooling/API collectors
        ↓
RepositoryModel
  ├─ languages, frameworks, dependencies, files, directories, patterns
  ├─ Python symbols, imports, relationships, framework resolution, call edges
  └─ onboarding/CI/API inventory
        ↓
ArchitectureModel + RepositoryRelevance + ArchetypeResult
        ↓
DomainDiscovery + ArchitecturalCapabilities + DomainWorkflows
        ↓
BusinessInsights + Narrative + ArchitecturalInsights
        ↓
EvidenceSource inventory / Findings / Knowledge Hub data
        ↓
JSON, Markdown, diagrams, dashboard HTML, Knowledge Hub HTML
```

### Inputs, outputs, and intermediate models

- **Input:** repository root and files on disk. Scan checks root validity and records relative paths; file traversal skips symlinks/ignored directories and stops at configured budgets.
- **Scan output:** `RepositoryModel`, which is both inventory and an aggregate for AST-derived symbols, relationships, call edges, and framework resolution. Dependency records retain source/scope/category; AST `Evidence` retains path, line, column, extract, and detector identity.
- **Architecture output:** `ArchitectureModel` stores components, inferred subsystem/layer groupings, relationships, entry points, integrations, flows, and relevance. `ArchitectureRelationship.evidence` is a list of strings rather than the structured `Evidence` type.
- **Domain/business outputs:** domain, capability, workflow, business insight, and narrative models progressively re-express evidence. Capability and workflow evidence each have their own record shapes (`CapabilityEvidence`, `WorkflowEvidence`); `EvidenceSource` and `ArchitecturalFinding` use another inventory/link/reasoning representation.
- **Presentation output:** `render_phase` converts model objects to a large map of JSON-serializable objects/text, while `build_knowledge_hub` creates a further aggregate. `write_phase` serializes and writes individual artifacts, then calculates artifact metadata and renders the HTML hub.

### Flow risks

- **Redundant transformations and data duplication:** structured AST relationships are converted to architecture relationships with string evidence; capabilities/workflows and findings construct separate evidence records; the Knowledge Hub regroups relationships and findings for JSON and HTML. Similar facts can therefore be copied with different schemas and labels.
- **Broad mutable shared model:** analyzer stages mutate `RepositoryModel` in place, and later stages read both inventory and derived state. Order is consequential; `analyze_phase` depends on scan-enriched `frameworks`, symbols, relationships, and call edges already being populated.
- **Repeated reads and traversals:** `_detect_languages` traverses project files again after initial indexing. AST parsing reads supported source independently of the scan text cache; architecture and domain stages perform additional bounded reads. Cache scope is per scan, not a shared content service across the whole analysis. The cache threshold is set to the 500,000,000 scan-byte limit, but `scan_io.py` accounts with `len(text)` characters rather than actual bytes, so it is not a precise memory bound.
- **Sampling boundary:** architecture relationship discovery examines selected files under a 120-candidate/400 KB source budget and a per-file cap; it is not guaranteed to see every relevant source module (`analyzers/architecture_evidence.py:131,185`; `analyzers/constants.py:37,39`). This is documented, but creates possible differences between full AST inventory and sampled architecture inference.
- **Leaky abstraction:** some analysis modules import artifact renderers; framework identity is passed as strings and generic metadata dictionaries; several stages depend on concrete `RepositoryModel` rather than smaller read-only views.

## 6. SOLID Review

Ratings are qualitative and apply to the actual subsystem boundaries, not to every individual function. **N/A** means the subsystem has no meaningful substitutable implementation hierarchy on which to assess LSP.

| Major subsystem | SRP | OCP | LSP | ISP | DIP |
|---|---|---|---|---|---|
| Scan/inventory | **Acceptable** — `repository_scan` composes many collectors and AST extraction, though helpers are split by concern. | **Good** — `Analyzer` protocol and `DEFAULT_ANALYZERS` allow custom enrichers (`analyzers/analyzers.py:12`; README analyzer-extension section). | **Good** — custom analyzers follow a small structural protocol; scan contracts are tested through injected analyzers. | **Good** — `supports`/`analyze` are a focused interface. | **Acceptable** — scan orchestration imports concrete collectors and calls default AST machinery directly. |
| AST parsing and resolution | **Concerning** — `collect_symbols` orchestrates parse, package/import resolution, and several resolver families; framework rules occupy a 1,231-line module. | **Good/Acceptable** — `ParserRegistry` and `FrameworkResolverRegistry` are explicit extension seams, but defaults and discovery wiring are fixed in the normal scan flow. | **Good** — parser/resolver protocols are substitutable in principle and synthetic framework resolver behavior is tested (`tests/test_framework_extensibility.py:88`). | **Acceptable** — core `FrameworkResolver` is small, but diagnostics/signals are optional ad hoc methods; the parser protocol exposes generic `object` syntax trees. | **Concerning** — resolver packages share `Context` internals and deferred-import cycles; `collect_symbols` chooses concrete default registries. |
| Architecture discovery | **Acceptable** — architecture concerns are split into concepts/components/evidence/flows/scoring, but `discover_relationships` combines several evidence sources. | **Acceptable** — helper decomposition exists, but framework/layout branches and relation rule tables require edits for new conventions. | **N/A** — no replaceable architecture-strategy hierarchy is defined. | **Good** — functions mostly accept the repository/architecture data they need, though the shared model is broad. | **Concerning** — architecture analyzer imports artifact renderers and concrete helpers; rule sources are not behind a common evidence-source interface. |
| Domain, workflow, business, narrative analysis | **Acceptable** — separate models and modules exist, but catalogs and vocabulary-based heuristics are coupled to each analysis stage. | **Acceptable** — workflow catalog/rules permit data-driven extension; domain and business rules remain hand-authored and cross-refer by names. | **N/A** — no corresponding subtype contracts. | **Acceptable** — stage APIs are specific, while some use broad architecture/repository models and generic dictionaries. | **Acceptable** — analyzer modules depend on model contracts, but also concrete renderers and catalogs. |
| Orchestration | **Concerning** — `render_phase` assembles many outputs and performs relationship regrouping; `onboarding_skill.py` imports a large set of concrete components. | **Acceptable** — phase boundaries are testable and outputs can be extended, but adding outputs changes central orchestration. | **N/A** — composition root, not a substitutable service family. | **Concerning** — `AnalysisResult` uses `Any` for several major products and rendering accepts a broad dictionary of mixed data. | **Concerning** — concrete analyzers/renderers are wired directly rather than supplied through narrower interfaces. |
| Artifact rendering | **Concerning** — a 925-line, 203-branch HTML renderer combines page structure, framework-specific display handling, and serialization concerns. | **Acceptable** — separate renderers exist by artifact type, but Knowledge Hub’s large renderer is not composed from independently replaceable sections. | **N/A** — renderers are functions, not a substitutable class hierarchy. | **Acceptable** — renderers are functionally separate; Knowledge Hub accepts a large generic `dict[str, Any]`. | **Acceptable/Concerning** — most renderers consume model/data, but analyzer modules import and re-export some artifact functions. |
| Models/contracts | **Acceptable** — many focused dataclasses exist, but `RepositoryModel` combines inventory and derived AST/graph state. | **Good** — dataclasses allow additive model fields and serialization, but schema changes affect many consumers. | **N/A** — data records do not define behavioral substitutions. | **Concerning** — `RepositoryModel` exposes a large field set to all consumers; generic metadata and framework dictionaries weaken contract precision. | **Good** — models are mostly data-only; this is the cleanest dependency layer. |

## 7. Complexity Hotspots

The ranking below uses measured file size, function length, branch-like AST node count, and nesting depth as **risk indicators**, not as formal cyclomatic-complexity scores.

| Rank | Hotspot and measured size | Why risky / maintainability impact | Suggested remediation |
|---:|---|---|---|
| 1 | `artifacts/knowledge_hub.py:517` — `render_knowledge_hub_html`: **925 LOC**, 203 branch-like nodes, depth 21; file **1,441 LOC** | Presentation, data formatting, conditionals, framework types, and page composition share one function. Small UI or schema changes can create unrelated regressions and are difficult to review locally. | Separate page sections and data-formatting responsibilities; keep HTML escaping and shared labels at existing boundaries. |
| 2 | `analyzers/ast/frameworks.py` — file **1,231 LOC**; largest resolver class `PytestResolver`: **216 LOC / 68 branch-like nodes**; one `resolve` function is **161 LOC / 52** | Multiple framework-specific AST grammars, diagnostics, metadata, detection, and registry behavior are colocated. Adding a framework expands an already high-coupling file. | Keep shared AST utilities and the registry distinct from per-framework rules; preserve a common resolver output/evidence contract. |
| 3 | `analyzers/ast/call_resolver.py:22` — `discover_calls`: **231 LOC**, 114 branch-like nodes, depth 14 | Name binding, re-export, class/method inference, fixture/framework signals, confidence, and edge creation are handled in one traversal-heavy operation. | Isolate resolution stages and make uncertain receiver inference explicit in intermediate results before emitting edges. |
| 4 | `analyzers/architecture_relationships.py:125` — `discover_relationships`: **241 LOC**, 76 branch-like nodes, depth 17; file **365 LOC** | Combines framework convention edges, AST facts, lexical imports/class references, YAML registration, and documentation claims. A change to one evidence family can affect all relationship aggregation. | Separate evidence extraction by source type, retaining one downstream merge/deduplication step. |
| 5 | `analyzers/onboarding_experience.py:56` — `generate_onboarding_experience`: **253 LOC**, 65 branch-like nodes, depth 16 | Produces a consumer-facing experience from many models and route/entry-point categories; schema and display policy are mixed with prioritization. | Split into focused transformations for entry points, recommendations, and display-ready experience data. |
| 6 | `analyzers/business_insights.py:129` — `analyze_business_insights`: **246 LOC**, 48 branch-like nodes, depth 15; file **374 LOC** | Mixes archetype-specific business selection, ranking, prioritization, and technical guidance. Changes to one path can alter the other. | Separate business-application scoring from the non-business technical fallback while keeping shared inputs and output model stable. |
| 7 | `analyzers/scan_dependencies.py:47` — `_collect_dependencies`: **164 LOC**, 56 branch-like nodes, depth 12 | A single function contains parsers and scope semantics for many manifest formats. Regex parsers can drift as formats evolve and fixture coverage can become uneven. | Keep one manifest adapter per format and a shared normalized dependency contract; use targeted parser tests for supported syntax. |
| 8 | `artifacts/knowledge_hub_data.py:93` — `build_knowledge_hub`: **236 LOC**, 41 branch-like nodes, depth 14; file **328 LOC** | Aggregates architecture, domain, business, evidence, and onboarding data into a generic dictionary. It duplicates some filtering and grouping also done during rendering. | Make the hub’s input/output schema explicit and move presentation-only shaping to the renderer or focused builders. |
| 9 | `analyzers/architecture_scoring.py:24` — `rank_components`: **121 LOC**, 47 branch-like nodes, depth 13 | Multiple signals and fallback rules are combined into a ranking; score changes can be hard to attribute or compare. | Make signal contributions explicit and test ranking behavior by evidence source, without implying calibrated probabilities. |
| 10 | `analyzers/domain_discovery.py:105` — `analyze_domains`: **170 LOC**, 33 branch-like nodes, depth 15; file **324 LOC** | Combines archetype gating, documentation selection, keyword domain/capability inference, integrations, and priorities. Heuristic vocabulary and pipeline control are interleaved. | Separate evidence collection from domain/capability scoring and preserve provenance for each match. |

Other large production files that warrant periodic review include `analyzers/architectural_insights.py` (625 LOC), `artifacts/dashboard.py` (552 LOC), `skills/onboarding_skill.py` (497 LOC), and `analyzers/ast/relationship_resolver.py` (401 LOC). These are not automatically defects, but increase the effect of coupled edits.

## 8. Future AST Readiness Assessment

### What supports AST integration

- A parser protocol, extension-based `ParserRegistry`, `ParseResult`, and language-neutral `Symbol`, `Relationship`, and `CallEdge` models already exist (`analyzers/ast/parser.py:30`; `analyzers/ast/registry.py:8`; `models/symbols.py:8`).
- Evidence records can retain stable file/line/column/extract/detector provenance; framework relationships carry confidence, resolver IDs, and explicit unresolved/ambiguous/partial statuses.
- `FrameworkResolverRegistry` provides a demonstrated seam for framework-specific structural rules, and the synthetic resolver test verifies adding a resolver without modifying AST parsing (`tests/test_framework_extensibility.py:88`).
- Architecture discovery already consumes AST relationships alongside lexical/layout evidence, and the architecture model can represent components and typed relationships.
- Call graph indexing and analysis are separate from parser mechanics and provide graph traversal/navigation primitives.

### What hinders it

- **Only Python is wired by default.** `ParserRegistry` defaults to `PythonParser`; `collect_symbols` contains Python-specific package/import resolution and `relationship_resolver.Context` asserts an `ast.Module`. `scan_repository` does not accept or forward a parser registry (`analyzers/ast/registry.py:8`; `analyzers/ast/resolver.py:17`; `relationship_resolver.py:36`; `repository_scan.py:167`).
- **AST contract leaks:** `ParseResult.syntax_tree` is `object`, but downstream framework/call resolvers assume Python `ast` nodes and shared Python `Context` internals. A non-Python adapter would need more than a parser implementation.
- **Different evidence shapes:** AST records preserve structured evidence, while architecture edges store strings and capability/workflow/finding stages use separate evidence dataclasses. Cross-language AST discoveries would require conversion at multiple boundaries.
- **Architecture discovery is partly lexical and sampled:** regex-based imports/class references and a bounded source sample remain in `architecture_relationships.py`/`architecture_evidence.py`; they do not yet provide a general syntax-tree interface for endpoint/service/domain extraction.
- **Framework and language facts are distributed:** parser capability, manifest detection, framework resolver activation, architecture concepts, route labels, and output display are not driven by one typed capability declaration.
- **Current AST supports some endpoints, not a generalized semantic model:** FastAPI, Flask, and Django declarations have bounded resolvers; OpenAPI and Magento API inventories are separate. Service boundaries, domain models, and cross-language dependency graphs are not generally normalized.

### Improvements that most reduce future effort

1. Define a language-neutral, typed evidence/declaration contract with stable source spans, provenance, confidence, and resolution status; ensure downstream stages consume that contract rather than framework-specific dictionaries or Python AST objects.
2. Separate parser selection from analysis orchestration and make parser/resolver dependencies injectable at the repository scan boundary. Preserve the current default behavior.
3. Consolidate route/entry-point identity and framework capability metadata so detectors emit normalized facts once and onboarding, architecture, and artifacts consume those facts.
4. Keep AST-derived relations and lexical/configuration/documentation evidence distinguishable, but merge them through one explicit provenance-aware resolution layer.
5. Add AST adapters incrementally only where a concrete feature and tests justify the language; the existing models support this better than a wholesale multi-language rewrite.

**Readiness:** **Moderate for Python AST expansion; low-to-moderate for multi-language AST.** The data/provenance foundations exist, but the parser contract and downstream resolution are still Python-centric.

## 9. Architectural Risk Register

| Priority | Risk | Impact | Probability | Recommended Action |
|---|---|---|---|---|
| **High** | Framework and route knowledge is repeated across detector, AST, architecture, onboarding, and UI layers. | Inconsistent detection/display; framework additions require coordinated edits and can silently miss a consumer. | **High** as supported framework count grows. | Establish a canonical normalized framework/route fact and inventory all consumers against it before adding more framework-specific branches. |
| **High** | Large, branch-heavy resolver and HTML-rendering functions accumulate changes. | Regressions become hard to isolate; review and test effort increases disproportionately. | **High** given current measured size and active feature surface. | Prioritize the top hotspots by change frequency; split by evidence source or output section while keeping contracts stable. |
| **High** | Python-only AST execution path despite broad language inventory. | AST-derived endpoints, service/domain models, and call graphs are unavailable for most detected languages; future AST work risks overloading Python-specific abstractions. | **High** if roadmap features include multi-language analysis. | Formalize language-neutral evidence and parser injection before adding substantial non-Python semantic analysis. |
| **Medium** | Bounded source sampling can omit relevant architecture evidence. | Architecture maps may be incomplete or inconsistent with the broader symbol inventory on large repositories. | **Medium**; selection is deliberately bounded and prioritized. | Expose sampling coverage/warnings in output and make evidence-source limits visible to consumers. |
| **Medium** | Shared mutable `RepositoryModel` and weakly typed `Any`/dictionary boundaries couple analysis order and output shapes. | A change in stage order or payload shape can break downstream analysis/rendering without a clear type-level signal. | **Medium** as artifact and model count increases. | Tighten stage result schemas, make derived facts immutable where practical, and test compatibility at phase boundaries. |
| **Medium** | Repeated repository walks/reads and a character-counted cache threshold configured to 500,000,000 increase large-repository resource use. | Higher latency/memory use; redundant parse/read costs on monorepos, with cached memory not exactly constrained by the byte budget. | **Medium** for repositories approaching configured scan limits. | Measure representative large repositories, then reuse indexed/cached content where safe and report budget utilization. |
| **Medium** | Evidence is re-expressed as structured AST evidence, architecture strings, workflow/capability evidence, and findings. | Provenance can be lost or transformed inconsistently; reasoning links can drift. | **Medium** as new evidence consumers are added. | Standardize provenance identity and conversion rules; preserve direct vs inferred evidence distinctions. |
| **Low** | No ASP.NET support is present, and Rust/Go support is largely inventory/tooling rather than AST analysis. | Expectations may exceed actual semantic support if users interpret language detection as architecture support. | **Low** absent a product commitment to those ecosystems. | Document capability levels separately: inventory, framework detection, AST, and graph support. |

## 10. Refactoring Roadmap

Effort and risk are qualitative planning estimates, not delivery commitments.

### Phase 1: Quick Wins

| Recommendation | Expected benefit | Estimated effort | Expected risk |
|---|---|---:|---|
| Publish a single inventory of framework/route facts and map each current consumer to its source. | Prevent missed downstream updates and make current duplication visible before adding support. | **Low** | **Low** |
| Surface scan/sample budget utilization and incomplete-evidence warnings in generated outputs. | Users can distinguish “not found” from “not examined,” improving trust in architecture findings. | **Low–Medium** | **Low** |
| Add phase-boundary schema/contract tests for key model and Knowledge Hub payloads. | Catch drift between `RepositoryModel`, aggregate JSON, and renderers earlier. | **Low–Medium** | **Low** |
| Record hotspot metrics and require focused tests for edits to high-branch modules. | Reduce regressions without immediate redesign. | **Low** | **Low** |

### Phase 2: Structural Improvements

| Recommendation | Expected benefit | Estimated effort | Expected risk |
|---|---|---:|---|
| Decompose `render_knowledge_hub_html` by page section and move reusable display formatting to focused helpers. | Makes UI changes local and improves testability/readability. | **Medium–High** | **Medium** |
| Separate AST resolver shared context/registry from per-framework resolver implementations. | Shrinks the resolver hotspot and makes framework rules independently reviewable. | **Medium–High** | **Medium** |
| Split `discover_relationships` by evidence source, retaining one explicit merge/dedup step. | Makes evidence origins and confidence behavior clearer; supports targeted tests. | **Medium** | **Medium** |
| Replace broad orchestration dictionaries/`Any` fields with explicit phase result contracts where they cross boundaries. | Reduces coupling between analysis and output serialization. | **Medium** | **Medium** |
| Define a canonical provenance representation shared by AST relationships and synthesized architecture/workflow evidence. | Reduces lossy string conversions and duplicate evidence transformation. | **Medium–High** | **Medium** |

### Phase 3: Scalability Improvements

| Recommendation | Expected benefit | Estimated effort | Expected risk |
|---|---|---:|---|
| Measure scan/analysis time and peak memory on small, medium, and near-budget repositories. | Replaces qualitative concerns with actionable performance thresholds. | **Medium** | **Low** |
| Reuse the initial file index and avoid unnecessary repeat walks/reads across inventory stages. | Reduces I/O and latency on large repositories. | **Medium** | **Medium** |
| Make content caching and source sampling budgets explicit in analysis result metadata. | Improves predictable resource use and allows callers to reason about coverage. | **Medium** | **Low–Medium** |
| Profile resolver and graph operations on large symbol inventories before optimizing. | Ensures scaling work targets measured costs rather than guessed bottlenecks. | **Medium** | **Low** |

### Phase 4: AST-Ready Architecture

| Recommendation | Expected benefit | Estimated effort | Expected risk |
|---|---|---:|---|
| Specify a language-neutral declaration/evidence contract, separating parser-specific trees from normalized symbols/relationships. | Enables future endpoint, service, domain, and dependency graph analysis without leaking one language’s AST. | **High** | **Medium–High** |
| Inject parser and resolver registries through the scan boundary while retaining the current defaults. | Makes extension points usable by integrations and tests without monkeypatching module globals. | **Medium** | **Medium** |
| Add one non-Python parser only for a clearly scoped feature and validate interoperability through shared graph/evidence APIs. | Tests whether the abstraction generalizes before committing to broad language support. | **High per language** | **High** |
| Normalize endpoint/service/domain facts as evidence-backed declarations consumed by architecture and artifact layers. | Supports architecture/dependency graphs and reduces duplicated framework-specific output logic. | **High** | **Medium–High** |

## Final Verdict

1. **Is a detector plugin architecture justified?**
   **A limited, explicit resolver architecture is justified and partly exists already.** The `FrameworkResolver` protocol and registry support framework-specific rules, and a synthetic resolver test demonstrates extension without changing the parser. A separate dynamic plugin-loading system is **not justified by current evidence**: built-ins are few, statically configured, and no external plugin lifecycle or compatibility requirement is present. First unify detector output and make registry injection available at the scan boundary.

2. **Is an evidence/resolver architecture justified?**
   **Yes, and the code already demonstrates its value, but it needs consolidation rather than replacement.** `Evidence`, normalized `Relationship` records, confidence, resolver IDs, unresolved/ambiguous states, evidence inventories, and reasoning chains are established. The risk is that downstream schemas diverge; make the existing evidence path the canonical boundary and preserve provenance through conversions.

3. **Is the current codebase over-engineered, under-engineered, or appropriately engineered?**
   **Appropriately engineered at the subsystem level, but unevenly structured within hotspots.** The multiple stages and models are supported by actual output scope, distinct evidence sources, and focused tests. The code is not over-engineered overall; it is under-consolidated at framework/evidence boundaries and has several overgrown implementations.

4. **What single architectural improvement would provide the highest long-term ROI?**
   **Establish one typed, provenance-preserving evidence/declaration contract that all detectors and downstream analyzers consume.** It would reduce duplicated framework/route knowledge, clarify direct observation versus inference, support future AST languages incrementally, and prevent each new report or analysis stage from inventing another representation of the same fact.
