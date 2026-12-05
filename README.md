# Repository Onboarding Assistant

Turn an unfamiliar source repository into actionable onboarding knowledge.

Repository Onboarding Assistant is a repository intelligence and onboarding
platform that analyzes source code, project structure, dependencies, and
architectural evidence to help developers and AI systems understand a codebase
faster.

Beyond listing files and dependencies, it brings findings together in
architecture views, learning paths, execution flows, technical narratives,
business-oriented insights, and an interactive Knowledge Hub.

## Standalone First. AI Enhanced

Repository Onboarding Assistant generates useful onboarding analysis on its
own, without requiring an LLM. Given a local repository, it produces
architectural views, dependency insights, repository narratives, and other
artifacts.

Those artifacts can also provide context to coding assistants and autonomous
agents, helping them navigate and reason about unfamiliar repositories.

- **Standalone mode:** generates onboarding knowledge.
- **AI-agent mode:** provides context to support repository understanding and
  decision making.

The deterministic analysis engine is the foundation; AI agents can build on
its outputs.

## What It Produces

Depending on the repository and the available evidence, outputs may include:

- Repository summaries, technical narratives, and onboarding plans
- Learning paths, recommended files, and first-week guidance
- Architecture maps, entry points, and evidence-backed findings
- Execution flows, call graphs, and source relationships
- Domain discovery and business insights
- Dependency, framework, and API inventories
- An interactive Knowledge Hub and dashboard

## Who Is It For?

### Developers

Understand unfamiliar repositories, find useful starting points, and navigate
their architecture.

### Technical Leads and Architects

Explore system overviews, architectural evidence, and workflow-oriented
documentation derived from source code.

### AI Agents and Coding Assistants

Use structured repository knowledge as context for tools such as Claude,
OpenAI Agents, Copilot, CrewAI, LangGraph, AutoGen, and OpenHands.

## Current Capabilities

**Deep Python analysis** includes static symbol and call discovery, with
framework and test conventions for Django, Flask, FastAPI, and pytest.

**Express and NestJS discovery** adds source-level onboarding evidence:

- Express routes and handlers in TypeScript and ESM JavaScript, including
  literal router prefixes and supported local JavaScript router imports.
- NestJS TypeScript controllers, endpoints, modules, and providers.
- Likely application startup locations, including supported Express and NestJS
  bootstrap patterns.

Discovered routes include available paths, HTTP methods, handlers, and source
locations. They feed the existing onboarding and Knowledge Hub views.

**Broad repository intelligence** covers languages and ecosystems including
JavaScript, TypeScript, PHP, Java, Go, Rust, and .NET. Discovery depth varies by
language and framework.

**Evidence-aware inventories** surface framework and dependency signals,
potential data stores, and API declarations from sources such as OpenAPI and
Swagger. Frameworks can appear even when no supported source relationships are
found; inferred data stores are not proof of the configured database.

The roadmap focuses on expanding semantic analysis beyond Python while
keeping the platform language-agnostic and repository-centric.

## Getting Started

Requirements: Python 3.10 or later and a local repository to analyze.
From the Repository Onboarding Assistant project root:

```bash
python -m pip install -r requirements.txt
python -m skills.onboarding_skill /path/to/repository
```

Open `outputs/knowledge_hub.html` to explore the results. To choose another
output directory:

```bash
python -m skills.onboarding_skill /path/to/repository --output-dir ./my-output
```

Use `--quiet` to suppress progress output or `--verbose` for debug diagnostics.
To generate a diagram for a detected repository-relative area, use
`--module-graph <area>`.
Use `--max-cache-mb <n>` to set the per-scan text-cache limit (default: 50 MiB),
or `--minimal` to write only `summary.md`, `architecture_map.json`,
`domain_map.json`, `knowledge_hub.json`, `knowledge_hub.html`, and
`manifest.json`. Output paths must resolve under the current working directory
unless `--allow-outside` is provided. Generated Markdown, HTML, and JSON
artifacts are scanned for common credential formats; the manifest records the
number of redactions.

The command runs as a standalone skill using the
[LLM Harness Lite Artifact API](https://github.com/abadiape/llm-harness-lite)
(version 0.2.0 or later). See [skill metadata](skills/skill.yaml) for host
integration. The installable Agent Skill specification is
[skills/SKILL.md](skills/SKILL.md); its output schemas are under
[skills/schemas/](skills/schemas/).

Refresh `skills/skill.yaml` output declarations after changing artifact
registrations with `python -m skills.generate_skill_yaml`. See the
[versioning procedure](skills/references/versioning.md) before preparing a
release.

## Knowledge Hub

The Knowledge Hub is the main human-facing entry point. It brings together:

- A repository guide and suggested learning path
- Architecture, entry points, execution paths, and source evidence
- Available capabilities, workflows, and business insights
- Framework relationships and a searchable API inventory when available
- Visualizations and an explorer for generated artifacts

Entry points, learning-path items, and source evidence are presented as
readable, individually separated entries where available.
Architectural layer cards show two components initially, with additional
components available through an expandable control. With JavaScript enabled,
expanded lists can also be collapsed from the bottom.

The hub works as an offline HTML file. The separate dashboard uses a CDN to
render Mermaid diagrams; its diagram source remains available offline.

## Generated Artifacts

The default output directory is `outputs/`. Useful starting points include:

| Artifact | Purpose |
|---|---|
| `knowledge_hub.html` | Interactive onboarding experience |
| `knowledge_hub.json` | Structured data used by the hub |
| `summary.md` and `learning_path.md` | Repository overview and suggested reading |
| `repository_story.md` and `first_week_onboarding.md` | Repository narrative and onboarding guidance |
| `architecture_map.json` and `architecture_summary.md` | Inferred architecture and supporting evidence |
| `entry_points.json` and `execution_flows.json` | Detected entry points and bounded static execution paths |
| `repository_knowledge.json` and `call_graph.json` | Source relationships and static Python call evidence |
| `domain_map.json` and `business_insights.md` | Domain and business-oriented findings |
| `dashboard.html` and `*.mmd` | Dashboard and architecture diagrams |
| `manifest.json` | Index, generator/version, timestamp, and redaction count |

The Artifact Explorer in the Knowledge Hub describes the full set of outputs.
Business-named reports may instead contain technical guidance for repositories
without a business-application focus.

## How It Works

The assistant inventories a repository, extracts supported source
relationships, and combines that evidence with architecture and domain
discovery. It then generates onboarding guidance, structured data, and
human-readable views.

Repository inspection is read-only and does not execute the analyzed
project's code. Generated artifacts are written to the selected output
directory.

## Scope and Limitations

- Analysis is static and bounded. Dynamic behavior, framework configuration,
  and some relationships may not be discovered.
- Express discovery does not resolve CommonJS imports or dynamic router
  mounts.
- Execution paths and diagrams are investigation leads, not runtime traces.
  Imports and dependencies do not prove execution or deployment.
- Architecture, business domains, priorities, and confidence scores are
  heuristic. Confirm important conclusions with source evidence and
  maintainers.
- API inventory entries are declarations, not proof that an endpoint is
  deployed or used.
- Documented commands are surfaced as evidence, not executed or guaranteed
  to work.

## Development

Install the development dependencies and generate artifacts before running
the tests; call-graph integrity tests require those artifacts:

```bash
python -m pip install -r requirements-dev.txt
python -m skills.onboarding_skill . -o outputs
python -m pytest -q
```

The project is organized into `analyzers/` for repository analysis, `models/`
for structured findings, `artifacts/` for reports and visualizations,
`skills/` for orchestration, and `tests/` for validation. See
[skill instructions](skills/SKILL.md) for invocation by a host.

## Project Vision

The goal is not simply to describe a repository. It is to transform source
code, project structure, architectural conventions, and implementation
evidence into onboarding knowledge that both humans and AI agents can use.
