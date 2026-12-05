"""Turn repository graph evidence into onboarding-oriented architecture insights."""
from __future__ import annotations

import ast
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypedDict

from analyzers.constants import (
    SIGNIFICANCE_HIGH_THRESHOLD,
    SIGNIFICANCE_MEDIUM_THRESHOLD,
    TOP_K_LARGE,
    TOP_K_WIDE,
)
from analyzers.call_graph import CallGraphAnalysis, CallGraphIndex
from analyzers.repository_relevance import classify_path
from analyzers.route_facts import is_route_entry, iter_route_facts
from models.architecture_model import ArchitectureModel
from models.models import RepositoryModel
from models.repository_archetype import ArchetypeResult, RepositoryArchetype
from models.symbols import Symbol

logger = logging.getLogger(__name__)


class _LearningStepDetails(TypedDict, total=False):
    detail_prefix: str
    detail_items: list[str]
    detail_suffix: str


class LearningStep(_LearningStepDetails):
    title: str
    detail: str


def _is_application_path(path: str) -> bool:
    return classify_path(path)[0] == "high"


@dataclass
class ArchitecturalInsights:
    entry_points: list[dict[str, Any]] = field(default_factory=list)
    hotspots: list[dict[str, Any]] = field(default_factory=list)
    execution_flows: list[dict[str, Any]] = field(default_factory=list)
    learning_path: list[LearningStep] = field(default_factory=list)
    dependency_overview: dict[str, Any] = field(default_factory=dict)


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _call_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    if isinstance(node, ast.Call):
        return _call_name(node.func)
    return ""


def _main_guard(node: ast.AST) -> bool:
    if not isinstance(node, ast.Compare) or len(node.comparators) != 1:
        return False
    left, right = node.left, node.comparators[0]
    return (
        isinstance(left, ast.Name) and left.id == "__name__"
        and isinstance(right, ast.Constant) and right.value == "__main__"
    ) or (
        isinstance(right, ast.Name) and right.id == "__name__"
        and isinstance(left, ast.Constant) and left.value == "__main__"
    )


def _decorator_entry_type(name: str) -> tuple[str, str] | None:
    lowered = name.lower()
    if any(token in lowered for token in ("click.command", "click.group", "typer.command", "typer.callback")):
        framework = "Typer" if "typer" in lowered else "Click"
        return "CLI Command", framework
    if any(token in lowered for token in ("scheduled_job", "cron", "periodic_task")):
        return "Scheduled Job", "Scheduler"
    if any(token in lowered for token in ("shared_task", "celery.task", ".task")):
        return "Background Job", "Celery"
    if lowered == "job" or lowered.endswith(".job") or "rq.job" in lowered:
        return "Background Job", "RQ"
    return None


def _python_entry_candidates(model: RepositoryModel) -> list[dict[str, Any]]:
    if not model.root_path:
        return []
    root = Path(model.root_path).resolve()
    symbols_by_path: dict[str, list[Symbol]] = {}
    for symbol in model.symbols:
        symbols_by_path.setdefault(symbol.path, []).append(symbol)
    candidates: list[dict[str, Any]] = []

    def add(path: str, symbol: Symbol | None, entry_type: str, framework: str, evidence: str) -> None:
        candidates.append({
            "type": entry_type,
            "symbol": symbol.qualified_name if symbol else Path(path).stem,
            "symbol_id": symbol.id if symbol else None,
            "file": path,
            "framework": framework,
            "evidence": evidence,
        })

    for file in model.files:
        if (
            file.kind != "source" or file.language != "Python"
            or not file.path.endswith(".py") or not _is_application_path(file.path)
        ):
            continue
        path = (root / file.path).resolve()
        try:
            path.relative_to(root)
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError, ValueError) as exc:
            logger.warning("Cannot inspect Python entry points in %s: %s", file.path, exc)
            continue
        try:
            tree = ast.parse(source, filename=file.path)
        except (SyntaxError, ValueError, RecursionError) as exc:
            logger.warning("Cannot parse Python entry points in %s: %s", file.path, exc)
            continue

        symbols = symbols_by_path.get(file.path, [])
        imported_names: dict[str, str] = {}
        imported_modules: set[str] = set()
        typer_app_names: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                imported_modules.add(module.split(".", 1)[0])
                for alias in node.names:
                    imported_names[alias.asname or alias.name] = f"{module}.{alias.name}"
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    binding = alias.asname or alias.name.split(".", 1)[0]
                    imported_names[binding] = alias.name
                    imported_modules.add(alias.name.split(".", 1)[0])
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                value = node.value
                constructor = (
                    imported_names.get(_call_name(value.func), _call_name(value.func))
                    if isinstance(value, ast.Call) else ""
                )
                if constructor.endswith(".Typer"):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    typer_app_names.update(
                        target.id for target in targets if isinstance(target, ast.Name)
                    )

        def find_symbol(name: str, line: int | None = None) -> Symbol | None:
            matches = [
                symbol for symbol in symbols
                if symbol.qualified_name.rsplit(".", 1)[-1] == name
                and (line is None or symbol.start_line == line)
            ]
            return matches[0] if len(matches) == 1 else None

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for decorator in node.decorator_list:
                    decorator_name = _call_name(decorator)
                    decorator_name = imported_names.get(decorator_name, decorator_name)
                    if decorator_name == "command" and "click" in imported_modules:
                        decorator_name = "click.command"
                    elif decorator_name == "group" and "click" in imported_modules:
                        decorator_name = "click.group"
                    elif (
                        decorator_name.rsplit(".", 1)[-1] in {"command", "callback"}
                        and any(decorator_name.startswith(f"{name}.") for name in typer_app_names)
                    ):
                        decorator_name = "typer." + decorator_name.rsplit(".", 1)[-1]
                    entry_type = _decorator_entry_type(decorator_name)
                    if entry_type:
                        add(file.path, find_symbol(node.name, node.lineno), *entry_type, "decorator")
                if any(
                    isinstance(item, ast.Call) and _call_name(item).endswith(".parse_args")
                    for item in ast.walk(node)
                ):
                    add(
                        file.path, find_symbol(node.name, node.lineno),
                        "CLI Command", "argparse", "argument parser",
                    )
            elif isinstance(node, ast.If) and _main_guard(node.test):
                called_names = {
                    _call_name(item.func).rsplit(".", 1)[-1]
                    for item in ast.walk(node) if isinstance(item, ast.Call)
                }
                main_symbol = next(
                    (
                        find_symbol(name) for name in sorted(called_names)
                        if find_symbol(name) is not None
                    ),
                    None,
                )
                add(
                    file.path, main_symbol or next(
                        (symbol for symbol in symbols if symbol.kind == "module"), None
                    ),
                    "Python Script", "Python", "if __name__ == '__main__'",
                )
    return candidates


def _entry_points(
    model: RepositoryModel,
    architecture: ArchitectureModel,
    archetype: ArchetypeResult | None,
) -> list[dict[str, Any]]:
    symbols = {symbol.id: symbol for symbol in model.symbols}
    entries: list[dict[str, Any]] = []

    def add(
        entry_type: str, symbol: Symbol | None, path: str, framework: str = "",
        evidence: str = "", *, route: str | None = None,
        http_methods: list[str] | None = None, route_syntax: str | None = None,
        source_line: int | None = None, discovery_mechanism: str | None = None,
    ) -> None:
        key = (entry_type, symbol.id if symbol else path, route or "")
        if any(item["_key"] == key for item in entries):
            return
        item: dict[str, Any] = {
            "type": entry_type,
            "symbol": symbol.qualified_name if symbol else Path(path).stem,
            "symbol_id": symbol.id if symbol else None,
            "file": path,
        }
        if framework:
            item["framework"] = framework
        if evidence:
            item["evidence"] = evidence
        if route is not None:
            item["route"] = route
        if route_syntax is not None:
            item["route_syntax"] = route_syntax
        if http_methods:
            item["http_methods"] = http_methods
        if source_line is not None:
            item["source_line"] = source_line
        if discovery_mechanism:
            item["discovery_mechanism"] = discovery_mechanism
        item["_key"] = key
        entries.append(item)

    for fact, relation, symbol in iter_route_facts(model.relationships, symbols):
        if not _is_application_path(fact.source_file):
            continue
        metadata = relation.framework_metadata
        add(
            fact.route_type, symbol, fact.source_file, fact.framework,
            relation.evidence[0].extract if relation.evidence else "framework route relationship",
            route=fact.route_path,
            http_methods=list(fact.http_methods),
            route_syntax=str(metadata["route_syntax"]) if metadata.get("route_syntax") else None,
            source_line=relation.evidence[0].line if relation.evidence else None,
            discovery_mechanism=str(metadata["discovery_mechanism"])
            if metadata.get("discovery_mechanism") else None,
        )

    structured_entries = {
        "IS_CONTROLLER": "NestJS Controller",
        "IS_MODULE": "NestJS Module",
        "IS_PROVIDER": "NestJS Provider",
        "BOOTSTRAPS_APPLICATION": "Application Entry Point",
    }
    for relation in model.relationships:
        entry_type = structured_entries.get(relation.relationship_type)
        if entry_type is None:
            continue
        resolved_symbol = (
            symbols.get(relation.target_id)
            if relation.relationship_type != "BOOTSTRAPS_APPLICATION"
            else symbols.get(relation.source_id)
        )
        if resolved_symbol is None:
            continue
        evidence = relation.evidence[0] if relation.evidence else None
        add(
            entry_type, resolved_symbol, resolved_symbol.path,
            str(relation.framework_metadata.get("framework", "")),
            evidence.extract if evidence else relation.relationship_type,
            source_line=evidence.line if evidence else None,
            discovery_mechanism=str(relation.framework_metadata["discovery_mechanism"])
            if relation.framework_metadata.get("discovery_mechanism") else None,
        )

    for candidate in _python_entry_candidates(model):
        add(
            candidate["type"], symbols.get(candidate["symbol_id"] or ""),
            candidate["file"], candidate["framework"], candidate["evidence"],
        )

    for path in architecture.entry_points:
        if not _is_application_path(path):
            continue
        if any(item["file"] == path for item in entries):
            continue
        path_symbols = [symbol for symbol in model.symbols if symbol.path == path]
        module = next((symbol for symbol in path_symbols if symbol.kind == "module"), None)
        filename = Path(path).name.lower()
        is_cli = filename in {"cli.py", "manage.py", "artisan"}
        entry_type = "CLI Command" if is_cli else "Script"
        framework = (
            next(
                (name for name in model.frameworks if name.lower() in {"django", "laravel"}),
                "",
            )
            if is_cli else ""
        )
        add(
            entry_type, module, path, framework,
            "repository entry-point convention",
        )

    if archetype and archetype.archetype in {
        RepositoryArchetype.LIBRARY, RepositoryArchetype.FRAMEWORK, RepositoryArchetype.SDK,
    }:
        export_targets = {
            relation.target_id for relation in model.relationships
            if relation.relationship_type == "EXPORTS"
        }
        for path in architecture.public_api_entry_points:
            exported = [symbols[item] for item in sorted(export_targets) if item in symbols and symbols[item].path == path]
            if exported:
                for symbol in exported[:TOP_K_WIDE]:
                    add("Public API", symbol, path, evidence="package export relationship")
            else:
                module = next(
                    (symbol for symbol in model.symbols if symbol.path == path and symbol.kind == "module"),
                    None,
                )
                add("Public API", module, path, evidence="public package initializer")

    for item in entries:
        item.pop("_key")
    return sorted(
        entries,
        key=lambda item: (
            0 if is_route_entry(item) else 1,
            item["file"], item["symbol"], item["type"],
        ),
    )


def _hotspots(
    model: RepositoryModel,
    architecture: ArchitectureModel,
    call_analysis: CallGraphAnalysis,
    graph: CallGraphIndex,
) -> list[dict[str, Any]]:
    symbols = {symbol.id: symbol for symbol in model.symbols}
    fan_in = {
        item["id"]: item["count"] for item in call_analysis["top_fan_in"]
    }
    fan_out = {
        item["id"]: item["count"] for item in call_analysis["top_fan_out"]
    }
    hotspots: list[dict[str, Any]] = []
    for symbol_id in dict.fromkeys([*fan_in, *fan_out]):
        symbol = symbols.get(symbol_id)
        if symbol is None:
            continue
        incoming, outgoing = fan_in.get(symbol_id, 0), fan_out.get(symbol_id, 0)
        upstream = len(graph.upstream_dependencies(symbol_id))
        downstream = len(graph.downstream_dependencies(symbol_id))
        if max(incoming, outgoing) < 2 and max(upstream, downstream) < 3:
            continue
        reasons = []
        if incoming >= 2:
            reasons.append(f"High fan-in: called by {incoming} distinct symbols; likely shared component.")
        if outgoing >= 2:
            reasons.append(f"High fan-out: calls {outgoing} distinct symbols; likely workflow coordinator.")
        if max(upstream, downstream) >= 3:
            reasons.append(
                f"Broad dependency reachability: {upstream} upstream and {downstream} downstream symbols."
            )
        hotspots.append({
            "kind": "symbol",
            "symbol_id": symbol_id,
            "symbol": symbol.qualified_name,
            "file": symbol.path,
            "fan_in": incoming,
            "fan_out": outgoing,
            "upstream_reachability": upstream,
            "downstream_reachability": downstream,
            "centrality_approximation": incoming + outgoing + upstream + downstream,
            "reason": " ".join(reasons),
        })

    for component in architecture.components:
        if (
            component.significance < SIGNIFICANCE_MEDIUM_THRESHOLD
            or not any(_is_application_path(path) for path in component.locations)
        ):
            continue
        hotspots.append({
            "kind": "architectural_component",
            "symbol_id": None,
            "symbol": component.name,
            "file": component.locations[0] if component.locations else "",
            "fan_in": 0,
            "fan_out": 0,
            "significance": component.significance,
            "reason": (
                f"{'High' if component.significance >= SIGNIFICANCE_HIGH_THRESHOLD else 'Medium'} architectural "
                f"significance ({component.significance:.2f}); {component.description}"
            ),
        })
    return hotspots[:TOP_K_LARGE]


def _role(symbol: Symbol) -> str:
    text = f"{symbol.qualified_name} {symbol.path}".lower()
    if any(part in text for part in ("route", "controller", "resolver", "endpoint", "view")):
        return "request handler"
    if any(part in text for part in ("service", "workflow", "usecase", "orchestrat")):
        return "business workflow"
    if any(part in text for part in ("repository", "repositories", "dao", "persistence")):
        return "data access"
    if any(part in text for part in ("model", "entity", "schema", "domain")):
        return "domain logic"
    return "application logic"


def _flow_name(entry: dict[str, Any]) -> str:
    label = entry["symbol"].rsplit(".", 1)[-1]
    words = label.replace("_", " ").replace("-", " ").split()
    return " ".join(word.capitalize() for word in words) or entry["type"]


def _execution_flows(
    entries: list[dict[str, Any]],
    graph: CallGraphIndex,
) -> list[dict[str, Any]]:
    symbols = graph.symbol_index
    flows: list[dict[str, Any]] = []
    for entry in entries:
        start = entry.get("symbol_id")
        if not isinstance(start, str) or start not in symbols:
            continue
        paths: list[list[str]] = []

        def walk(current: str, path: list[str]) -> None:
            if len(paths) >= 3:
                return
            callees = sorted(
                (callee for callee in graph.outgoing_calls(current) if callee not in path),
                key=lambda item: (symbols[item].qualified_name, item),
            )
            if len(path) >= 8 or not callees:
                if len(path) > 1:
                    paths.append(path)
                return
            for callee in callees[:8]:
                walk(callee, [*path, callee])

        walk(start, [start])
        for path_index, path in enumerate(paths, 1):
            steps = [
                {
                    "symbol_id": symbol_id,
                    "symbol": symbols[symbol_id].qualified_name,
                    "file": symbols[symbol_id].path,
                    "role": _role(symbols[symbol_id]),
                }
                for symbol_id in path
            ]
            edges = []
            for source, target in zip(path, path[1:]):
                call_site = next(
                    (
                        edge for edge in graph.outgoing_call_sites(source)
                        if edge.callee_id == target
                    ),
                    None,
                )
                edges.append({
                    "source_id": source,
                    "target_id": target,
                    "file": call_site.file_path if call_site else symbols[source].path,
                    "line": call_site.line_number if call_site else None,
                    "confidence": call_site.confidence if call_site else None,
                    "resolution_type": call_site.resolution_type if call_site else None,
                })
            chain = " → ".join(f"`{step['symbol']}`" for step in steps)
            route_kind = "request" if is_route_entry(entry) else "execution"
            prefix = "A request enters" if route_kind == "request" else "Execution starts"
            flows.append({
                "name": _flow_name(entry) if path_index == 1 else f"{_flow_name(entry)} (path {path_index})",
                "entry_point": entry,
                "steps": steps,
                "edges": edges,
                "narrative": (
                    f"{prefix} through `{entry['symbol']}` and follows resolved calls: {chain}. "
                    "This is static call evidence, not a runtime trace."
                ),
            })
    return flows


def _learning_path(
    archetype: ArchetypeResult | None,
    entries: list[dict[str, Any]],
    hotspots: list[dict[str, Any]],
    architecture: ArchitectureModel,
) -> list[LearningStep]:
    archetype_kind = archetype.archetype if archetype else RepositoryArchetype.UNKNOWN
    command_entries = [item for item in entries if item["type"] in {"CLI Command", "Python Script"}]
    routes = [item for item in entries if is_route_entry(item)]
    public_api = [item for item in entries if item["type"] == "Public API"]
    coordinators = [item for item in hotspots if item["fan_out"] > 0]
    services = [
        item for item in architecture.components
        if any(token in f"{item.name} {item.type}".lower() for token in ("service", "domain", "application"))
    ]
    steps: list[LearningStep] = []

    def add(title: str, detail: str) -> None:
        steps.append({"title": title, "detail": detail})

    def add_list(
        title: str, prefix: str, items: list[str], fallback: str, suffix: str,
    ) -> None:
        step: LearningStep = {
            "title": title,
            "detail": f"{prefix} {', '.join(items) or fallback}{suffix}",
        }
        if len(items) > 1:
            step["detail_prefix"] = prefix
            step["detail_items"] = items
            step["detail_suffix"] = suffix
        steps.append(step)

    if archetype_kind == RepositoryArchetype.LIBRARY or archetype_kind == RepositoryArchetype.SDK:
        add_list(
            "Start with the public API", "Read", [f"`{item['file']}`" for item in public_api[:4]],
            "the package initializer and documented exports", ".",
        )
        add("Trace core modules", "Follow exported symbols into the modules that implement them.")
        add("Inspect extension points", "Review registration, provider, or plugin components before changing integrations.")
    elif archetype_kind == RepositoryArchetype.CLI_TOOL or (command_entries and not routes):
        add_list(
            "Start with commands", "Read",
            [f"`{item['symbol']}` ({item['file']})" for item in command_entries[:4]],
            "the command-line entry module", ".",
        )
        add("Trace command execution", "Follow a command through the resolved local call paths and inspect its central workflows.")
        add("Explore supporting modules", "Then inspect core utilities, configuration, and persistence or external integrations.")
    else:
        add_list(
            "Start at request entry points", "Read",
            [f"`{item['symbol']}` ({item['file']})" for item in routes[:4]],
            "the application entry point and framework routing configuration", ".",
        )
        add_list(
            "Trace workflow coordinators", "Follow",
            [f"`{item['symbol']}`" for item in coordinators[:4]],
            "the resolved calls from an entry point", " into their local dependencies.",
        )
        add_list(
            "Explore core services and domain logic", "Start with",
            [f"`{item.name}`" for item in services[:4]],
            "the components connected to the main execution paths", ".",
        )
    add_list(
        "Review persistence and integrations", "Inspect data stores and external dependencies:",
        architecture.data_stores + architecture.external_dependencies, "none were inferred", ".",
    )
    add("Verify the evidence", "Use the referenced source files and tests to confirm inferred responsibilities and runtime behavior.")
    return steps


def analyze_architectural_insights(
    model: RepositoryModel,
    architecture: ArchitectureModel,
    archetype: ArchetypeResult | None = None,
) -> ArchitecturalInsights:
    """Derive human-oriented entry points, hotspots, and call flows."""
    project_symbols = [symbol for symbol in model.symbols if _is_application_path(symbol.path)]
    project_symbol_ids = {symbol.id for symbol in project_symbols}
    project_edges = [
        edge for edge in model.call_edges
        if edge.caller_id in project_symbol_ids and edge.callee_id in project_symbol_ids
    ]
    graph = CallGraphIndex(project_symbols, project_edges)
    analysis = graph.analyze()
    entries = _entry_points(model, architecture, archetype)
    hotspots = _hotspots(model, architecture, analysis, graph)
    flows = _execution_flows(entries, graph)
    return ArchitecturalInsights(
        entry_points=entries,
        hotspots=hotspots,
        execution_flows=flows,
        learning_path=_learning_path(archetype, entries, hotspots, architecture),
        dependency_overview={
            "frameworks": architecture.frameworks or model.frameworks,
            "data_stores": architecture.data_stores,
            "external_dependencies": architecture.external_dependencies,
            "component_count": len(architecture.components),
            "relationship_count": len(architecture.relationships),
            "resolved_call_count": analysis["resolved_edges"],
            "total_call_count": analysis["total_edges"],
            "call_resolution_rate": analysis["resolution_rate"],
            "note": "Dependency and call relationships are static evidence, not proof of active runtime use.",
        },
    )


def render_call_flow_report(insights: ArchitecturalInsights, repository_name: str) -> str:
    lines = [
        f"# Call Flow Report — {repository_name}",
        "",
        "Flows are assembled from resolved static call edges beginning at detected entry points. "
        "Up to three paths per entry point are shown, with traversal depth capped at eight symbols. "
        "They do not prove runtime execution, dispatch, or complete business behavior.",
        "",
    ]
    if not insights.execution_flows:
        lines += ["No resolved multi-symbol call flows were found from the detected entry points.", ""]
    for index, flow in enumerate(insights.execution_flows, 1):
        lines += [
            f"## {index}. {flow['name']}",
            "",
            flow["narrative"],
            "",
            "Steps:",
            "",
        ]
        lines.extend(
            f"{step_index}. **{step['symbol']}** — {step['role']} (`{step['file']}`)."
            for step_index, step in enumerate(flow["steps"], 1)
        )
        lines.append("")
    return "\n".join(lines)


def render_repository_architecture_story(
    model: RepositoryModel,
    architecture: ArchitectureModel,
    archetype: ArchetypeResult | None,
    insights: ArchitecturalInsights,
) -> str:
    kind = archetype.archetype if archetype else RepositoryArchetype.UNKNOWN
    frameworks = architecture.frameworks or model.frameworks
    framework_text = ", ".join(frameworks) if frameworks else "no framework confidently detected"
    has_routes = any(is_route_entry(item) for item in insights.entry_points)
    if kind in {RepositoryArchetype.LIBRARY, RepositoryArchetype.SDK}:
        focus = "its public APIs, core modules, and extension points"
    elif kind == RepositoryArchetype.CLI_TOOL or (
        any(item["type"] == "CLI Command" for item in insights.entry_points) and not has_routes
    ):
        focus = "its commands, execution paths, and supporting utilities"
    elif has_routes:
        focus = "its request handlers, application workflows, and data access"
    else:
        focus = "its primary entry points, core components, and dependency structure"

    lines = [
        "## Architectural Overview",
        "",
        f"`{model.repository_name}` appears to be a {architecture.system_type.lower()} "
        f"organized around {focus}. Detected technologies include {framework_text}.",
        "",
        "### Entry Points",
        "",
    ]
    if insights.entry_points:
        lines.extend(
            f"- **{item['type']}** `{item['symbol']}` in `{item['file']}`"
            + (f" ({item['route']})" if item.get("route") else "")
            for item in insights.entry_points[:8]
        )
    else:
        lines.append("No code-level entry point was confidently identified; begin with the README and package configuration.")
    lines += ["", "### Components to Understand First", ""]
    if insights.hotspots:
        lines.extend(
            f"- **{item['symbol']}** (`{item['file']}`): {item['reason']}"
            for item in insights.hotspots[:6]
        )
    else:
        lines.append("No high-connectivity symbols or architectural components were identified.")
    lines += ["", "### Suggested Learning Path", ""]
    lines.extend(
        f"{index}. **{step['title']}** — {step['detail']}"
        for index, step in enumerate(insights.learning_path, 1)
    )
    lines += [
        "",
        "These priorities are repository-derived hypotheses. Confirm component roles and execution order against source code, tests, and runtime configuration.",
        "",
    ]
    return "\n".join(lines)
