# repo-onboarding-assistant

Analyze an unfamiliar source code repository and generate onboarding artifacts
that help a new developer get oriented quickly.

Built on top of [LLM Harness Lite](https://github.com/abadiape/llm-harness-lite)
0.2.0 or later and its
Artifact API (`Artifact`, `ArtifactRegistry`, `ArtifactType`, `SkillResult`).
The skill itself is independent from the harness — no harness changes required.

## MVP scope (answers)

- What language(s) does this repository use?
- What framework(s) does it use?
- What is the high-level structure?
- Where should a new developer start?
- What files are most important?
- How is the project built and tested?

The architecture analyzer adds high-level component views and evidence-backed
relationship heuristics. It uses bounded lexical checks, not AST parsing or
call-graph resolution, and distinguishes direct source evidence from
lower-confidence framework/layout conventions. Confidence scores are
heuristics, not probabilities, and conceptual flows are not runtime traces.

## How it works

1. **Repository Scan Capability** (`analyzers/repository_scan.py`) —
   convention-based inspection of filenames and manifest contents builds a
   `RepositoryModel` (see `models/models.py`): repository metadata, languages,
   frameworks, normalized dependencies, directories, file records, detected
   patterns, and onboarding details. Markdown setup guides are scanned for
   shell commands in relevant fenced code blocks, and CI YAML files are
   checked for inline `run` steps. Commands are reported with their source
   and section and are never executed. `analyzers/analyzers.py` then runs the generic
   analyzer and any applicable Node.js, Python, or PHP analyzer to enrich the
   model with framework, dependency-category, structure, and convention facts.
2. **Onboarding Analyzer** (`analyzers/onboarding_analyzer.py`) — heuristic insights on
   top of the model: summary, main technologies, learning path,
   files-to-read-first, project-specific setup guidance, and build/test cheat
   sheet.
3. **Artifact Generation** (`skills/onboarding_skill.py`) — writes artifacts via
   `ArtifactRegistry` and returns a harness `SkillResult`.
4. **System Architecture Analyzer** (`analyzers/architecture_analyzer.py`) — extracts an
   `ArchitectureModel` from the repository model, framework metadata, layout,
   public API exports, source imports/type references, and listed
   docs/configuration, then generates architecture artifacts from that
   representation. Feature boundaries with multiple layers and uniquely
   matched public modules can also become components. Component confidence
   measures evidence strength; significance combines relevance with graph
   connections, references from prominent components, and conceptual-flow
   position. Significance is High at 0.55 or above, Medium at 0.20 or above,
   otherwise Low. These are heuristic scores, as are relationship confidences.
   Layers group only recognized component roles. Inferred edges are not
   presented as source-level call edges.
5. **Domain Discovery** (`analyzers/domain_discovery.py`) — groups project-owned modules
   and evidence from documentation, source paths, and inferred external
   dependencies into business domains, capabilities, and onboarding priorities.
   The findings are heuristic and complement rather than replace architecture
   analysis; business-focused steps lead the generated learning path.
6. **Business Insights** (`analyzers/business_insights.py`) — separates evidence
   confidence, estimated business impact, and onboarding importance; ranks
   critical modules and integrations; and generates a concise executive
   summary and five-day onboarding plan. Human-readable module lists are capped
   at ten; the domain map retains the full inventory. Scores are heuristic,
   not measured revenue or calibrated probabilities. Documentation-only
   mentions remain low impact without corroborating module, source-path, or
   Architecture Discovery integration evidence.

Repository relevance classifies application, infrastructure, vendor, and
generated paths before architecture inference. Vendor and generated trees are
not traversed. Detected custom modules, themes, workspace packages, and
layered business areas are prioritized in the overview and learning path.
Ownership and framework package grouping use conventions and may be incomplete.
Composer/npm lockfile names are grouped and deduplicated for drill-down; they
indicate declared or locked packages, not necessarily installed packages.

## Module Map

| Module | Responsibility |
| --- | --- |
| `skills/onboarding_skill.py` | CLI and orchestration. `run_onboarding` chains `scan_phase` (repository to model), `analyze_phase` (returns an `AnalysisResult` NamedTuple), `render_phase` (artifacts built in memory) and `write_phase` (writes files and returns the registry). |
| `analyzers/safe_io.py` | Guarded file access: `safe_join` rejects absolute paths, `..` segments, symlinked components and paths outside the root; `safe_read_bytes`/`safe_read_text` cap size and return `None` on failure. |
| `analyzers/scan_io.py` | `ScanContext` (per-scan bounded content cache and file index, default 50 MiB), the `ContextVar`-backed `active_scan_context`, and `read_text_cached`/`read_json_cached`, which share cached reads when stored content satisfies a later request. |
| `analyzers/repository_scan.py` | `scan_repository`; enforces the `MAX_FILES`/`MAX_TOTAL_BYTES` budget and records a warning instead of failing. |
| `analyzers/constants.py` | Ignored directories and areas, read limits, and list caps shared across analyzers. |
| `artifacts/labels.py` | `framework_label` and `relationship_label` shared by the dashboard and Knowledge Hub. |
| `artifacts/escaping.py` | `escape_html` and `inline_code` used by the renderers. |

Generated output files (with `module_graph.mmd` produced only when
`--module-graph` is supplied):

`summary.md`, `learning_path.md`, `repository_map.json`,
`repository_knowledge.json`, `repository_symbols.json`, `call_graph.json`,
`call_graph_analysis.json`, `resolution_gap_report.json`,
`model_relationships.json`, `architecture_summary.md`,
`architecture_map.json`, `entry_points.json`, `architectural_hotspots.json`,
`execution_flows.json`, `architectural_flows.json`,
`architectural_capabilities.json`, `architectural_workflows.json`,
`architectural_findings.json`, `onboarding_narrative.json`,
`onboarding_experience.json`, `repository_overview.md`,
`repository_overview.json`, `recommended_files.json`, `ignore_for_now.json`,
`call_flow_report.md`, `business_domains.md`, `business_capabilities.md`,
`onboarding_priorities.md`, `domain_map.json`, `executive_summary.md`,
`critical_modules.md`, `first_week_onboarding.md`, `business_insights.md`,
`business_story.md`, `critical_workflows.md`, `first_week_story.md`,
`repository_story.md`, `business_risk_story.md`, `first_day_briefing.md`,
`system_overview.mmd`, `execution_flow.mmd`, `subsystem_map.mmd`,
`module_graph.mmd`, `dashboard.html`, `knowledge_hub.json`,
`knowledge_hub.html`, and `manifest.json`.

Isolation: every `scan_repository` call creates its own `ScanContext`, so
consecutive or concurrent scans of different roots never share cached text.

## Usage

```bash
pip install -r requirements.txt
python -m skills.onboarding_skill /path/to/repository
python -m skills.onboarding_skill /path/to/repository --output-dir ./my-output
python -m skills.onboarding_skill /path/to/repository --module-graph packages/my-package
python -m skills.onboarding_skill /path/to/repository --minimal
python -m skills.onboarding_skill /path/to/repository --max-cache-mb 50
python -m skills.onboarding_skill /path/to/repository -o /tmp/output --allow-outside
```

Run these commands from the repository root. Use `--quiet` to suppress progress
output or `--verbose` for debug diagnostics on stderr. The scan text cache is
limited to 50 MiB by default; `--max-cache-mb` changes that per-scan limit.
Evicted cache entries are logged at debug level.
Output paths must resolve under the current working directory unless
`--allow-outside` is passed. Generated Markdown, HTML, and JSON artifacts are
checked for common credential formats, and `manifest.json` records the total
number of redactions.

To check that two runs produced the same artifacts, ignore the timestamp in
`manifest.json`:

```bash
diff <(jq 'del(.generated_at)' run_a/manifest.json) <(jq 'del(.generated_at)' run_b/manifest.json)
```

The manifest also records output paths, so compare runs written to
equally named directories or expect path differences.

The optional `--module-graph` argument must match an area in the architecture
map and produces `module_graph.mmd`. Overview and subsystem diagrams are capped
at 15 nodes; the architecture map and dashboard retain the full area list.

`--minimal` writes only `summary.md`, `architecture_map.json`, `domain_map.json`,
`knowledge_hub.json`, `knowledge_hub.html`, and `manifest.json`. On this
repository, those six files were 2.45 MB (about 611,800 estimated tokens),
compared with 10.49 MB (about 2,622,800 estimated tokens) for the default 46
files. Minimal artifact estimates:

| File | Estimated tokens |
|---|---:|
| `summary.md` | 655 |
| `architecture_map.json` | 9,502 |
| `domain_map.json` | 1,232 |
| `knowledge_hub.json` | 495,749 |
| `knowledge_hub.html` | 104,322 |
| `manifest.json` | 359 |

These rough estimates divide UTF-8 bytes by four; actual token counts depend on
the model tokenizer and analyzed repository. When reusing an output directory,
minimal mode removes stale generated artifacts from prior full runs.

Start with `knowledge_hub.html`. It is generated from `knowledge_hub.json`
and opens offline without a server. It includes business and architecture
views, module priorities, a five-day plan, artifact links, and interactive SVG
maps of inferred relationships and workflow associations. These maps are not
runtime traces; confirm findings and priorities with maintainers.
The API Inventory lists operations from local OpenAPI 3.x and Swagger 2.0
JSON/YAML documents and supported Magento route declarations. Specification
direction is unknown, external references are not fetched, and outbound calls
are not yet inventoried.

Output (`outputs/` by default):

- `summary.md` — repository overview in Markdown
- `learning_path.md` — step-by-step suggested onboarding path
- `repository_map.json` — serialized `RepositoryModel`
- `architecture_summary.md` — architecture narrative and recommended reading
- `architecture_map.json` — machine-readable components, subsystems, layers,
  responsibilities, relationships with confidence/evidence, entry points,
  integrations, and data stores; components include confidence, significance,
  relevance, evidence, and locations
- `business_domains.md` — inferred domains, responsibilities, related modules,
  priorities, and evidence
- `business_capabilities.md` — business workflows and inferred external
  integration ownership boundaries
- `onboarding_priorities.md` — suggested one-week business-first learning order
- `domain_map.json` — structured domain, capability, integration, module, and
  business-impact data
- `executive_summary.md` — concise business-value summary and recommended focus
- `critical_modules.md` — top ten modules with domain ownership, impact, and rationale
- `first_week_onboarding.md` — five-day actionable onboarding plan
- `business_insights.md` — prioritized business impacts and recommendations
- `system_overview.mmd` — high-level component relationship diagram
- `execution_flow.mmd` — inferred application execution sequence
- `subsystem_map.mmd` — major components grouped by subsystem
- `knowledge_hub.json` — structured aggregate for the Knowledge Hub
- `knowledge_hub.html` — primary, offline onboarding experience
- `dashboard.html` — standalone onboarding dashboard with rendered Mermaid
  diagrams and source/copy controls
- `manifest.json` — generated automatically through `ArtifactRegistry`

The dashboard uses a pinned Mermaid.js CDN asset for diagram rendering.
Mermaid source remains embedded and available when the renderer cannot load.
Architecture evidence uses at most 120 model-listed files, up to 24 KB per
file and 400 KB total, prioritizing root README/configuration, entry points,
selected public APIs, and documentation, then interleaving other directories.
Lexical matching and sampled evidence are not exhaustive.
Integrations and data stores require runtime dependency, top-level import, or
recognized runtime configuration evidence; optional/development dependencies,
profile-gated Compose services, example and development configuration, and
disabled YAML sections and documentation-only mentions are excluded. These
signals are not proof of an active deployment.

The skill returns:

```python
SkillResult(
    summary="Repository onboarding analysis completed",
    artifacts=[...],  # summary.md, learning_path.md, repository_map.json,
                      # architecture_summary.md, architecture_map.json,
                      # business_domains.md, business_capabilities.md,
                      # onboarding_priorities.md, domain_map.json,
                      # executive_summary.md, critical_modules.md,
                      # first_week_onboarding.md, business_insights.md,
                      # system_overview.mmd, execution_flow.mmd,
                      # subsystem_map.mmd, dashboard.html, knowledge_hub.json,
                      # knowledge_hub.html, manifest.json
)
```

## Detection rules (convention-based, no AST)

| Signal | Language / Framework |
|---|---|
| `pyproject.toml`, `requirements.txt` | Python |
| `package.json` | Node.js / JavaScript |
| `tsconfig.json` | TypeScript |
| `composer.json`, `artisan` | PHP / Laravel |
| `pom.xml`, `build.gradle` | Java (Spring Boot if `spring-boot` found) |
| `*.csproj`, `*.sln` | .NET / C# |
| `go.mod` | Go |
| `Cargo.toml` | Rust |
| `Gemfile` | Ruby |
| `manage.py` / `django` in manifests | Django |
| `react`, `next`, `vue`, `@angular/core`, `express` in `package.json` | React / Next.js / Vue / Angular / Express |

Package managers, build tools, test frameworks, and CI/CD files
(`.github/workflows`, `.gitlab-ci.yml`, `Jenkinsfile`, `Dockerfile`, …)
are detected the same way.

## Project layout

```text
repo-onboarding-assistant/
├── skills/                  # skill instructions, metadata, and entry point
├── analyzers/               # scanning, analysis, domain and business logic
├── models/                  # repository and architecture data models
├── artifacts/               # dashboard and visualization renderers
├── templates/               # reference Markdown skeletons
├── outputs/                 # generated artifacts (default target)
└── tests/                   # pytest suite with synthetic fixture repos
```

## Tests

```bash
pytest tests/ -v
```
