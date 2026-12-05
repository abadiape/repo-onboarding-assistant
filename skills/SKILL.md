---
name: repo-onboarding-assistant
version: 0.1.0
description: >-
  Static, offline repository onboarding. Scans a local source tree and emits
  architecture maps, learning paths, and a portable Knowledge Hub without
  executing code or calling an LLM. Use to orient in an unfamiliar repository,
  map architecture, or bootstrap agent context.
license: MIT
entrypoint: python -m skills.onboarding_skill
harness: llm-harness-lite (>=0.2.0)
requires_python: ">=3.10"
network: none
executes_target_code: false
outputs_default: 46
outputs_minimal: 6
limitations:
  - Static and heuristic; results are not runtime traces or deployment proof.
  - Redaction is best-effort and is not a secret-auditing tool.
  - Detection depth varies by language and framework.
---

# Repository Onboarding Assistant

## When to use

- A developer needs to know where to start in an unfamiliar repository.
- An agent needs structured architecture context before editing code.
- A team wants evidence-backed maps, entry points, or onboarding priorities.

## When NOT to use

- Runtime tracing, profiling, live deployment, or configuration verification.
- Secret auditing; credential redaction is best-effort only.
- Proof that a declared API, dependency, or workflow is deployed or executed.

## Quickstart

```bash
python -m pip install -r requirements.txt
python -m skills.onboarding_skill /path/to/repository -o ./outputs --minimal
```

Open `outputs/knowledge_hub.html` for offline browsing. The standalone
`dashboard.html` uses a pinned Mermaid CDN asset for diagram rendering; its
Mermaid source remains embedded.

## Outputs

Default mode writes 46 files. Minimal mode writes these six:

| File | Purpose |
|---|---|
| `summary.md` | Compact repository overview |
| `architecture_map.json` | Components, relationships, and entry points |
| `domain_map.json` | Domains, capabilities, and priorities |
| `knowledge_hub.json` | Structured aggregate for selective agent queries |
| `knowledge_hub.html` | Offline human-facing Knowledge Hub |
| `manifest.json` | Artifact index, generator/version, timestamp, and redactions |

Full mode adds detailed reports, maps, call-graph data, three Mermaid
diagrams, and `dashboard.html`. `--module-graph PATH` adds an optional
`module_graph.mmd`. `skill.yaml` lists all registered outputs, including this
optional file.

## Token budget

Estimates use UTF-8 bytes divided by four and vary by repository/tokenizer.
For this project snapshot, minimal output is about 625,400 tokens and default
output about 2,685,100 tokens. Even the minimal `knowledge_hub.json` is large;
start with `summary.md`, then read only relevant map fields. Do not paste the
full Knowledge Hub or HTML into an agent context. See
[`examples/agent_usage.md`](../examples/agent_usage.md) for per-file estimates
and a selective-read example.

## Options

| Option | Effect |
|---|---|
| `-o, --output-dir DIR` | Output must resolve under the current directory unless `--allow-outside` is set |
| `--minimal` | Write the six files above and remove stale generated outputs |
| `--max-cache-mb N` | Set the bounded scan text cache; default 50 MiB |
| `--module-graph PATH` | Add a diagram for a detected repository-relative area |
| `-q, --quiet` / `-v, --verbose` | Reduce progress output / show debug diagnostics |

## Safety and limitations

- Reads repository files as data; never executes analyzed code or documented
  commands.
- Uses bounded reads and `safe_join` root checks; vendor/generated trees are
  excluded from traversal.
- Redacts common AWS/GitHub credentials, private-key blocks, `aws_secret`
  assignments, and password assignments from generated Markdown, HTML, and
  JSON. The manifest records the replacement count.
- API entries are declarations, not proof of deployed endpoints. Architecture,
  domain, confidence, and significance values are heuristic.

## References

- [Architecture and evidence semantics](references/architecture.md)
- [API inventory](references/api_inventory.md)
- [Detection coverage](references/detection.md)
- [Safety boundaries](references/safety.md)
- [Version bump procedure](references/versioning.md)
- [JSON Schemas](schemas/)
