"""Self-contained HTML dashboard rendering from onboarding model artifacts."""
from __future__ import annotations

import html
import re

from analyzers.call_graph import CallGraphAnalysis, CallGraphIndex, RankedSymbol
from analyzers.onboarding_analyzer import OnboardingInsights
from analyzers.repository_relevance import aggregate_dependencies, relevant_model
from artifacts.knowledge_hub_data import evidence_scope_counts, format_evidence_scope
from models.architecture_model import ArchitectureModel
from models.models import RepositoryModel


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _inline_markdown(value: str) -> str:
    escaped = _escape(value)

    def render(match: re.Match[str]) -> str:
        token = match.group()
        if token.startswith("`"):
            return f"<code>{token[1:-1]}</code>"
        return f"<strong>{token[2:-2]}</strong>"

    return re.sub(r"`[^`]+`|\*\*[^*\n]+\*\*", render, escaped)


def _framework_label(name: str) -> str:
    labels = {"fastapi": "FastAPI", "pytest": "pytest"}
    return labels.get(name.casefold(), name.replace("_", " ").replace("-", " ").title())


def _relationship_label(relationship_type: str) -> str:
    labels = {
        "BINDS_IMPLEMENTATION": "Implementation binding",
        "CONFIGURES_URLCONF": "URL configuration",
        "DECLARES_ROUTE": "Route declaration",
        "DEPENDS_ON_PROVIDER": "Provider dependency",
        "HANDLES_ROUTE": "Route handler",
        "INCLUDES_ROUTER": "Router inclusion",
        "PARAMETRIZES_TEST": "Parameterized test",
        "REGISTERS": "Component registration",
        "REGISTERS_COMPONENT": "Component registration",
        "USES_FIXTURE": "Fixture use",
    }
    return labels.get(
        relationship_type,
        relationship_type.replace("_", " ").lower().capitalize(),
    )


def _relationship_endpoint(value: str, symbol_names: dict[str, str]) -> str:
    if value in symbol_names:
        return symbol_names[value]
    prefixes = (
        "unresolved:python:",
        "python:function:",
        "python:class:",
        "python:module:",
        "python:route:",
        "python:framework-object:",
    )
    for prefix in prefixes:
        if value.startswith(prefix):
            name = value[len(prefix):]
            return f"Unresolved {name}" if prefix.startswith("unresolved:") else name
    return value


def _render_markdown(markdown: str) -> str:
    """Render the small Markdown subset used by the generated text artifacts."""
    rendered: list[str] = []
    paragraph: list[str] = []
    list_tag: str | None = None
    code_lines: list[str] | None = None

    def close_list() -> None:
        nonlocal list_tag
        if list_tag:
            rendered.append(f"</{list_tag}>")
            list_tag = None

    def flush_paragraph() -> None:
        if paragraph:
            rendered.append("<p>" + " ".join(paragraph) + "</p>")
            paragraph.clear()

    for line in markdown.splitlines():
        if code_lines is not None:
            if line.startswith("```"):
                rendered.append(
                    "<pre><code>" + _escape("\n".join(code_lines)) + "</code></pre>"
                )
                code_lines = None
            else:
                code_lines.append(line)
            continue

        if line.startswith("```"):
            flush_paragraph()
            close_list()
            code_lines = []
            continue
        if not line.strip():
            flush_paragraph()
            close_list()
            continue

        heading = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading:
            flush_paragraph()
            close_list()
            level = len(heading.group(1))
            rendered.append(
                f"<h{level}>{_inline_markdown(heading.group(2))}</h{level}>"
            )
            continue

        unordered = re.match(r"^\s*[-*]\s+(.+)$", line)
        ordered = re.match(r"^\s*\d+[.)]\s+(.+)$", line)
        if unordered or ordered:
            flush_paragraph()
            expected_tag = "ul" if unordered else "ol"
            if list_tag != expected_tag:
                close_list()
                rendered.append(f"<{expected_tag}>")
                list_tag = expected_tag
            item = unordered or ordered
            value = item.group(1)
            if " Evidence:" in value:
                description, evidence = value.split(" Evidence:", 1)
                rendered.append(
                    "<li>" + _inline_markdown(description)
                    + '<details class="summary-evidence"><summary>Supporting evidence</summary><p>'
                    + _inline_markdown(evidence.strip()) + "</p></details></li>"
                )
            else:
                rendered.append(f"<li>{_inline_markdown(value)}</li>")
            continue

        close_list()
        paragraph.append(_inline_markdown(line.strip()))

    flush_paragraph()
    close_list()
    if code_lines is not None:
        rendered.append("<pre><code>" + _escape("\n".join(code_lines)) + "</code></pre>")
    return "\n".join(rendered)


def _chips(values: list[str], empty_text: str) -> str:
    if not values:
        return f'<p class="empty">{_escape(empty_text)}</p>'
    return '<ul class="chips">' + "".join(
        f"<li>{_escape(value)}</li>" for value in values
    ) + "</ul>"


def _render_dependencies(model: RepositoryModel) -> str:
    dependencies = relevant_model(model).dependencies
    all_dependencies = [*dependencies, *model.locked_dependencies]
    if not all_dependencies:
        return '<p class="empty">No declared dependencies.</p>'
    if len(all_dependencies) > 25 or not dependencies:
        groups = aggregate_dependencies(all_dependencies, model.frameworks)
        return "".join(
            "<details>"
            f"<summary>{_escape(group.name)} — {len(group.packages)} distinct packages "
            f"({_escape(group.origin)})</summary>"
            "<ul>" + "".join(f"<li>{_escape(name)}</li>" for name in group.packages) + "</ul>"
            "</details>"
            for group in groups
        )
    rows = []
    for item in dependencies:
        rows.append(
            "<tr>"
            f"<td>{_escape(item.name)}</td>"
            f"<td>{_escape(item.version or '—')}</td>"
            f"<td>{_escape(item.scope)}</td>"
            f"<td>{_escape(item.source)}</td>"
            f"<td>{_escape(item.category)}</td>"
            "</tr>"
        )
    return (
        '<div class="table-wrap"><table><thead><tr>'
        "<th>Name</th><th>Version</th><th>Scope</th><th>Source</th><th>Category</th>"
        "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


def _render_diagrams(diagrams: dict[str, str]) -> str:
    sections = []
    for name, source in diagrams.items():
        title = name.removesuffix(".mmd").replace("_", " ").title()
        sections.append(
            '<article class="diagram-card">'
            f"<h3>{_escape(title)}</h3>"
            '<p class="diagram-status" role="status" aria-live="polite">'
            "Preparing diagram…</p>"
            '<div class="mermaid">'
            f"{_escape(source)}"
            "</div>"
            '<button class="copy-mermaid" type="button">Copy Mermaid</button>'
            "<details>"
            "<summary>View Source</summary>"
            '<pre class="diagram-source"><code>'
            f"{_escape(source)}"
            "</code></pre>"
            "</details></article>"
        )
    return "\n".join(sections)


def _render_areas(architecture: ArchitectureModel | None) -> str:
    if architecture is None or not architecture.repository_relevance.areas:
        return '<p class="empty">No project-specific module boundaries were inferred.</p>'
    groups: dict[str, list[tuple[str, str]]] = {}
    for area in architecture.repository_relevance.areas:
        groups.setdefault(area.kind, []).append((area.name, area.path))
    return "".join(
        "<details>"
        f"<summary>{_escape(kind.title())} — {len(areas)} areas</summary><ul>"
        + "".join(f"<li>{_escape(name)} — <code>{_escape(path)}</code></li>" for name, path in areas)
        + "</ul></details>"
        for kind, areas in groups.items()
    )


def _render_framework_relationships(model: RepositoryModel) -> str:
    resolution = model.framework_resolution
    frameworks = resolution.get("frameworks", {})
    if not frameworks:
        conventions = resolution.get("detected_conventions", [])
        return (
            '<p class="conventions"><strong>Detected conventions:</strong> '
            + _escape(", ".join(_framework_label(name) for name in conventions)) + ".</p>"
        ) if conventions else ""
    symbol_names = {symbol.id: symbol.qualified_name for symbol in model.symbols}
    cards = []
    for framework, summary in frameworks.items():
        relationships = sorted(
            (
                item for item in model.relationships
                if item.framework_metadata.get("framework") == framework
            ),
            key=lambda item: (
                0 if (
                    item.source_id.startswith("unresolved:")
                    or item.target_id.startswith("unresolved:")
                    or item.framework_metadata.get("resolution_status") in {"unresolved", "ambiguous"}
                    or item.framework_metadata.get("receiver_resolution_status") == "ambiguous"
                ) else 1,
                item.relationship_type, item.source_id, item.target_id,
                item.evidence[0].path if item.evidence else "",
                item.evidence[0].line if item.evidence else 0,
            ),
        )
        examples = []
        for item in relationships[:3]:
            metadata = item.framework_metadata
            route = metadata.get("route")
            methods = metadata.get("http_methods", [])
            route_summary = ""
            if route is not None:
                if isinstance(methods, (list, tuple)):
                    method_names = ", ".join(str(method) for method in methods)
                else:
                    method_names = str(methods) if methods else ""
                route_summary = f"{method_names} {route or '(empty path)'}".strip()
            source = _relationship_endpoint(item.source_id, symbol_names)
            target = _relationship_endpoint(item.target_id, symbol_names)
            location_rows = "".join(
                '<li><code>' + _escape(
                    f"{evidence.path}:{evidence.line}" if evidence.path else "location unavailable"
                ) + '</code>'
                + (f'<p>{_escape(evidence.extract)}</p>' if evidence.extract else "")
                + '</li>'
                for evidence in item.evidence
            ) or "<li>Location unavailable.</li>"
            facts = []
            for key in ("declaration_kind", "receiver", "token", "resolver_id"):
                value = metadata.get(key)
                if value:
                    facts.append(f"{key.replace('_', ' ').capitalize()}: {value}")
            status = str(metadata.get("resolution_status", "resolved"))
            receiver_status = metadata.get("receiver_resolution_status")
            if receiver_status:
                status += f"; receiver {receiver_status}"
            confidence = f"{item.confidence:.0%}"
            examples.append(
                '<li class="relationship-example"><article>'
                f'<h4>{_escape(_relationship_label(item.relationship_type))}</h4>'
                + (f'<p><strong>Route:</strong> <code>{_escape(route_summary)}</code></p>' if route is not None else
                   f'<p><strong>Connection:</strong> {_escape(source)} → {_escape(target)}</p>')
                + f'<details><summary>Source, resolution, and declaration details</summary>'
                + f'<p><strong>Source symbol:</strong> <code>{_escape(item.source_id)}</code></p>'
                + f'<p><strong>Target symbol:</strong> <code>{_escape(item.target_id)}</code></p>'
                + f'<p><strong>Status:</strong> {_escape(status)}; '
                + f'{"observed declaration" if item.direct_observation else "inferred"}; '
                + f'confidence {_escape(confidence)} (heuristic)</p>'
                + ("<ul>" + "".join(f"<li>{_escape(fact)}</li>" for fact in facts) + "</ul>" if facts else "")
                + "<p><strong>Source locations:</strong></p><ul>" + location_rows + "</ul>"
                + "</details></article></li>"
            )
        scope = format_evidence_scope(evidence_scope_counts(relationships)) if relationships else ""
        cards.append(
            '<details class="framework-card"><summary><strong>'
            + _escape(_framework_label(framework)) + "</strong><span>"
            + f'{_escape(summary.get("relationship_count", 0))} relationships'
            + (f" · Evidence scope: {_escape(scope)}" if scope else "")
            + "</span></summary><div class=\"framework-card-content\">"
            + '<details class="framework-diagnostics"><summary>Detection and resolution details</summary><ul>'
            + f'<li>Signals: {_escape(", ".join(summary.get("detection_signals", [])) or "static convention")}</li>'
            + f'<li>Unresolved: {_escape(summary.get("unresolved_count", 0))}</li>'
            + f'<li>Ambiguous: {_escape(summary.get("ambiguous_count", 0))}</li>'
            + f'<li>Partial: {_escape(summary.get("partial_count", 0))}</li></ul></details>'
            + ("<ol class=\"relationship-examples\">" + "".join(examples) + "</ol>" if examples else
               '<p class="empty">Signals detected; no supported declarations found.</p>')
            + "</div></details>"
        )
    if resolution.get("detected_conventions"):
        cards.append(
            '<p class="conventions"><strong>Detected conventions:</strong> '
            + _escape(", ".join(
                _framework_label(name) for name in resolution["detected_conventions"]
            )) + ".</p>"
        )
    relationship_count = sum(summary.get("relationship_count", 0) for summary in frameworks.values())
    return (
        f'<p class="section-intro">{relationship_count} relationships across {len(frameworks)} groups. '
        'Each group shows up to three examples; expand an example for source identifiers, resolution status, and source locations.</p>'
        '<div class="framework-list">' + "".join(cards)
        + '<p><a href="knowledge_hub.html#framework-relationships">Explore framework relationship evidence in the Knowledge Hub</a></p>'
        + "</div>"
    )


def _render_call_ranking(items: list[RankedSymbol]) -> str:
    if not items:
        return '<p class="empty">No resolved connections.</p>'
    return "<ol>" + "".join(
        f"<li><code>{_escape(item['qualified_name'])}</code> "
        f"({_escape(item['path'])}): {item['count']}</li>"
        for item in items
    ) + "</ol>"


def render_dashboard_html(
    model: RepositoryModel,
    insights: OnboardingInsights,
    summary_markdown: str,
    diagrams: dict[str, str],
    architecture: ArchitectureModel | None = None,
    call_graph_analysis: CallGraphAnalysis | None = None,
) -> str:
    """Render a portable dashboard with all content embedded in one HTML file."""
    learning_steps = "".join(
        "<article class=\"step-card\">"
        f'<span class="step-number">{_escape(step["step"])}</span>'
        "<div>"
        f"<h3>{_escape(step['title'])}</h3>"
        f"<p>{_inline_markdown(step['detail'])}</p>"
        "</div></article>"
        for step in insights.learning_path
    )
    total_calls = len(model.call_edges)
    resolved_calls = sum(edge.callee_id is not None for edge in model.call_edges)
    average_confidence = sum(edge.confidence for edge in model.call_edges) / total_calls if total_calls else 0.0
    if call_graph_analysis is None:
        call_graph_analysis = CallGraphIndex(model.symbols, model.call_edges).analyze()
    has_call_graph = bool(call_graph_analysis["total_nodes"] or total_calls)
    graph_content = f"""
      <div id="call-graph">
        <h3>Static Call Discovery</h3>
        <p class="section-intro">Static call discovery helps explore possible connections between local symbols. These calls are not evidence of runtime execution or reachability.</p>
        <p>Fan-in and fan-out count distinct resolved neighbors; unresolved calls have no target.</p>
        <div class="metric-grid" aria-label="Call graph summary">
          <div class="metric-card"><span>Symbols in catalog</span><strong>{call_graph_analysis["total_nodes"]}</strong></div>
          <div class="metric-card"><span>Call sites with a resolved target</span><strong>{resolved_calls} / {total_calls}</strong></div>
          <div class="metric-card"><span>Resolved call rate</span><strong>{call_graph_analysis["resolution_rate"]:.1%}</strong></div>
          <div class="metric-card"><span>Average resolution confidence</span><strong>{average_confidence:.2f}</strong></div>
        </div>
        <details class="call-graph-details">
          <summary>Detailed connectivity and symbol rankings</summary>
          <ul>
          <li>Total nodes: {call_graph_analysis["total_nodes"]}</li>
          <li>Total call edges: {total_calls}</li>
          <li>Resolved call edges: {resolved_calls}</li>
          <li>Unresolved call edges: {total_calls - resolved_calls}</li>
          <li>Resolution rate: {call_graph_analysis["resolution_rate"]:.1%}</li>
          <li>Average resolution confidence: {average_confidence:.2f}</li>
          <li>Isolated symbols: {call_graph_analysis["isolated_symbol_count"]}</li>
          <li>Root symbols: {call_graph_analysis["root_symbol_count"]}</li>
          <li>Leaf symbols: {call_graph_analysis["leaf_symbol_count"]}</li>
          <li>Resolved dependency coverage: {call_graph_analysis["resolved_dependency_coverage"]:.1%}</li>
          <li>Largest weakly connected component coverage: {call_graph_analysis["largest_component_coverage"]:.1%}</li>
          </ul>
          {"<h3>Top Fan-In Symbols</h3>" + _render_call_ranking(call_graph_analysis["top_fan_in"]) if call_graph_analysis["top_fan_in"] else ""}
          {"<h3>Top Fan-Out Symbols</h3>" + _render_call_ranking(call_graph_analysis["top_fan_out"]) if call_graph_analysis["top_fan_out"] else ""}
        </details>
        <p><a href="call_graph_analysis.json">View call graph analysis</a></p>
        <p><a href="resolution_gap_report.json">View resolution gaps</a> ·
        <a href="model_relationships.json">View model field references</a></p>
      </div>
    """ if has_call_graph else ""
    overview = (
        (f'<p class="overview">{_inline_markdown(insights.summary)}</p>' if insights.summary.strip() else "")
        + graph_content
    )
    nonempty_diagrams = {name: source for name, source in diagrams.items() if source.strip()}
    framework_content = _render_framework_relationships(model)
    sections = [
        ("overview", "Overview", "Repository Overview", overview),
        ("summary", "Architecture", "Summary", (
            f'<div class="summary-content">{_render_markdown(summary_markdown)}</div>'
            if summary_markdown.strip() else ""
        )),
        ("components", "Primary Components", "Primary Components", (
            '<p>Project-owned areas are inferred from repository conventions.</p>'
            + _render_areas(architecture)
            if architecture and architecture.repository_relevance.areas else ""
        )),
        ("diagrams", "Diagrams", "Generated Mermaid Diagrams", (
            '<p class="empty">Diagrams render in your browser. Rendering uses a pinned Mermaid.js CDN asset; source remains available if it cannot load.</p>'
            + _render_diagrams(nonempty_diagrams) if nonempty_diagrams else ""
        )),
        ("learning-path", "Learning Path", "Learning Path", learning_steps),
        ("languages", "Languages", "Detected Languages", (
            _chips(model.languages, "") if model.languages else ""
        )),
        ("frameworks", "Frameworks", "Frameworks", (
            _chips(model.frameworks, "") if model.frameworks else ""
        )),
        ("framework-relationships", "Framework Relationships", "Static Framework Relationships", (
            '<p>Bounded source declarations only; not evidence of runtime activation or a call graph.</p>'
            + framework_content if framework_content else ""
        )),
        ("dependencies", "Dependencies", "Dependencies", (
            _render_dependencies(model) if relevant_model(model).dependencies or model.locked_dependencies else ""
        )),
    ]
    navigation = "".join(
        f'<a href="#{anchor}">{_escape(label)}</a>'
        for anchor, label, _, content in sections if content
    ) + ('<a href="#call-graph">Call Graph</a>' if has_call_graph else "")
    navigation_html = f'<nav aria-label="Dashboard sections">{navigation}</nav>' if navigation else ""
    section_html = "".join(
        f'<section id="{anchor}"><h2>{_escape(title)}</h2>{content}</section>'
        for anchor, _, title, content in sections if content
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_escape(model.repository_name)} — Onboarding Dashboard</title>
  <style>
    :root {{ color-scheme: light; --ink: #172b4d; --muted: #536579; --line: #dce5ef; --accent: #2867a5; --wash: #f3f7fb; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; background: var(--wash); color: var(--ink); font: 16px/1.55 system-ui, sans-serif; }}
    header {{ padding: 2.5rem 1.25rem; background: #153b5b; color: white; overflow-wrap: anywhere; }}
    header p {{ margin: .4rem 0 0; color: #d9e8f4; }}
    h1 {{ margin: 0; font-size: clamp(1.8rem, 4vw, 2.8rem); }}
    nav {{ position: sticky; top: 0; z-index: 1; display: flex; flex-wrap: wrap; gap: .4rem; padding: .7rem 1.25rem; background: white; border-bottom: 1px solid var(--line); }}
    nav a {{ color: var(--accent); overflow-wrap: anywhere; text-decoration: none; padding: .3rem .6rem; border-radius: .4rem; }}
    nav a:hover, nav a:focus {{ background: #e7f1fa; }}
    main {{ padding: 1.5rem 1.25rem 4rem; overflow-wrap: anywhere; }}
    section {{ margin: 1.25rem 0; padding: clamp(1rem, 3vw, 1.6rem); background: white; border: 1px solid var(--line); border-radius: .8rem; box-shadow: 0 3px 14px #183a5810; scroll-margin-top: 5rem; }}
    h2 {{ margin: 0 0 1rem; font-size: 1.35rem; }}
    h3 {{ margin: .1rem 0 .35rem; font-size: 1rem; }}
    p {{ margin: .35rem 0 .8rem; }}
    .overview {{ font-size: 1.08rem; }}
    .chips {{ display: flex; flex-wrap: wrap; gap: .55rem; margin: 0; padding: 0; list-style: none; }}
    .chips li {{ padding: .4rem .75rem; background: #eaf3fb; color: #194f7a; border: 1px solid #d5e7f6; border-radius: 999px; }}
    .table-wrap {{ overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; text-align: left; }}
    th, td {{ padding: .65rem .75rem; border-bottom: 1px solid var(--line); vertical-align: top; }}
    th {{ color: var(--muted); font-size: .85rem; }}
    td:first-child {{ font-weight: 650; }}
    .step-card {{ display: flex; gap: .9rem; padding: 1rem 0; border-top: 1px solid var(--line); }}
    .step-number {{ display: grid; flex: 0 0 2rem; height: 2rem; place-items: center; border-radius: 50%; background: var(--accent); color: white; font-weight: 700; }}
    .step-card p {{ margin: 0; color: var(--muted); }}
    .metric-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr)); gap: .75rem; margin: 1rem 0; }}
    .metric-card {{ padding: .8rem; background: var(--wash); border: 1px solid var(--line); border-radius: .6rem; }}
    .metric-card span {{ display: block; color: var(--muted); font-size: .85rem; }}
    .metric-card strong {{ display: block; margin-top: .2rem; font-size: 1.35rem; }}
    .call-graph-details {{ margin-top: 1rem; }}
    .summary-content li {{ margin: .5rem 0; line-height: 1.55; }}
    .summary-evidence {{ margin-top: .35rem; }}
    .summary-evidence summary {{ padding: .3rem 0; font-size: .9rem; }}
    .framework-list {{ display: grid; gap: .75rem; }}
    .framework-card {{ padding: .9rem 1rem; border: 1px solid var(--line); border-radius: .6rem; }}
    .framework-card > summary {{ display: flex; flex-wrap: wrap; align-items: baseline; gap: .3rem .7rem; }}
    .framework-card > summary strong {{ color: var(--ink); }}
    .framework-card > summary span {{ color: var(--muted); font-size: .9rem; font-weight: 400; }}
    .framework-card-content {{ padding-top: .4rem; }}
    .framework-diagnostics {{ margin: .5rem 0; }}
    .framework-diagnostics summary, .relationship-example details summary {{ padding: .45rem 0; }}
    .relationship-examples {{ padding-left: 1.4rem; }}
    .relationship-example {{ margin: .75rem 0; }}
    .relationship-example article {{ padding: .5rem .75rem; background: var(--wash); border-radius: .5rem; }}
    .relationship-example h4 {{ margin: .1rem 0 .4rem; }}
    .relationship-example p {{ margin: .3rem 0; }}
    .relationship-example details {{ margin-top: .4rem; }}
    .relationship-example details ul {{ margin: .2rem 0; }}
    .section-intro {{ color: var(--muted); }}
    .empty {{ color: var(--muted); font-style: italic; }}
    .diagram-card {{ margin: 1rem 0; padding: 1rem; border: 1px solid var(--line); border-radius: .6rem; }}
    .diagram-card h3 {{ margin: 0; }}
    .diagram-status {{ color: var(--muted); font-size: .9rem; }}
    .mermaid {{ overflow-x: auto; }}
    .copy-mermaid {{ margin: .5rem 0; padding: .5rem .75rem; border: 1px solid var(--line); border-radius: .35rem; background: white; color: var(--accent); cursor: pointer; }}
    details {{ border-top: 1px solid var(--line); }}
    summary {{ padding: .85rem 0; color: var(--accent); cursor: pointer; font-weight: 650; }}
    pre {{ overflow-x: auto; margin: 0; padding: 1rem; background: #12263a; color: #e4eff8; border-radius: .5rem; font: .85rem/1.5 ui-monospace, monospace; }}
    code {{ font-family: ui-monospace, monospace; }}
    .summary-content h1, .summary-content h2, .summary-content h3 {{ margin-top: 1.3rem; }}
    .summary-content pre {{ margin: .8rem 0; }}
    @media (max-width: 1200px) {{ nav {{ position: static; }} }}
    @media (max-width: 600px) {{ th, td {{ padding: .5rem; }} }}
  </style>
  <script src="https://cdn.jsdelivr.net/npm/mermaid@11.17.2/dist/mermaid.min.js"
    integrity="sha384-EOXBFmc3gx5mb+vn0vPvvGqACToJD24hhacX5Yx+8NUUQrHIle/Qi5Bg9o3zKwW2"
    crossorigin="anonymous" defer></script>
  <script>
    document.addEventListener("DOMContentLoaded", () => {{
      const statuses = document.querySelectorAll(".diagram-status");
      if (!window.mermaid) {{
        statuses.forEach(status => {{
          status.textContent = "Diagram renderer unavailable. Use View Source to access Mermaid text.";
        }});
      }} else {{
        window.mermaid.initialize({{ startOnLoad: false, securityLevel: "strict" }});
        window.mermaid.run({{ querySelector: ".mermaid" }}).then(() => {{
          statuses.forEach(status => {{ status.textContent = ""; }});
        }}).catch(error => {{
          statuses.forEach(status => {{
            status.textContent = "Diagram rendering failed: " + error.message;
          }});
        }});
      }}

      document.querySelectorAll(".copy-mermaid").forEach(button => {{
        button.addEventListener("click", () => {{
          const card = button.closest(".diagram-card");
          const status = card.querySelector(".diagram-status");
          const source = card.querySelector(".diagram-source code").textContent;
          if (!navigator.clipboard) {{
            status.textContent = "Clipboard unavailable. Open View Source to copy the Mermaid text.";
            return;
          }}
          navigator.clipboard.writeText(source).then(() => {{
            status.textContent = "Mermaid source copied.";
          }}).catch(error => {{
            status.textContent = "Copy failed: " + error.message;
          }});
        }});
      }});
    }});
  </script>
</head>
<body>
  <header>
    <h1>{_escape(model.repository_name)}</h1>
    <p>Repository onboarding dashboard</p>
  </header>
  {navigation_html}
  <main>
    {section_html}
  </main>
</body>
</html>
"""
