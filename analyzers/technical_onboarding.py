"""Evidence-linked technical onboarding topics for non-business repositories."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from analyzers.constants import (
    ONBOARDING_DOCS_LIMIT,
    TECHNICAL_DOC_BYTES,
    TECHNICAL_EVIDENCE_BYTES,
)
from analyzers.repository_relevance import classify_path, relevant_model
from analyzers.safe_io import safe_join, safe_read_bytes
from models.models import RepositoryModel
from models.repository_archetype import RepositoryArchetype as A

_TOPICS: dict[A, list[tuple[str, str]]] = {
    A.AI_AGENT_PLATFORM: [
        ("Core Concepts", r"agent|llm|model"),
        ("Execution Model", r"runtime|execution|loop|agent"),
        ("Skills", r"skill"),
        ("Artifact System", r"artifacts?|outputs?|result"),
        ("Capabilities", r"capabilit|tools?|registry"),
        ("Extension Points", r"plugins?|extensions?|providers?|registry|tools?"),
    ],
    A.DEVELOPER_TOOL: [
        ("Repository Analysis", r"scan|analy[sz]|repository"),
        ("Onboarding Pipeline", r"onboarding|pipeline|skill"),
        ("Generated Artifacts", r"artifacts?|outputs?|render|dashboard"),
        ("Execution Flow", r"entry|(?:^|[_./-])(?:main|cli)(?:[_./-]|$)|skill"),
        ("Customization Points", r"plugins?|extensions?|analy[sz]|templates?"),
    ],
    A.FRAMEWORK: [
        ("Core Abstractions", r"applications?|framework|routing|dependencies"),
        ("Request Lifecycle", r"requests?|routing|middleware|responses?"),
        ("Extension Points", r"plugins?|extensions?|dependencies|middleware"),
    ],
    A.LIBRARY: [
        ("Public APIs", r"api|__init__|client|sessions?"),
        ("Usage Patterns", r"examples?|quickstart|usage|\bimport\s+\w+|\b(?:get|post|put)\s*\("),
        ("Integration Points", r"adapters?|auth|client|integrations?"),
    ],
    A.SDK: [
        ("Public APIs", r"api|client|__init__"),
        ("Usage Patterns", r"examples?|usage|client"),
        ("Integration Points", r"auth|client|transport|integration"),
    ],
    A.CLI_TOOL: [
        ("Commands", r"(?:^|[_./-])(?:cli|main)(?:[_./-]|$)|commands?"),
        ("Execution Flow", r"entry|(?:^|[_./-])(?:main|cli)(?:[_./-]|$)"),
        ("Customization Points", r"config|plugins?|extensions?"),
    ],
    A.INFRASTRUCTURE: [
        ("Configuration", r"config|terraform|deploy"),
        ("Provisioning", r"terraform|modules?|deploy"),
        ("Integration Points", r"providers?|integration|config"),
    ],
    A.DATA_PIPELINE: [
        ("Inputs", r"source|input|ingest"),
        ("Processing", r"pipeline|transform|process"),
        ("Outputs", r"output|sink|export"),
    ],
    A.UNKNOWN: [("Repository Structure", r".")],
}


@dataclass
class TechnicalTopic:
    title: str
    evidence: list[str]


def technical_topics(model: RepositoryModel, archetype: A) -> list[TechnicalTopic]:
    relevant = relevant_model(model)
    paths = sorted(
        {path for path in relevant.directories + [item.path for item in relevant.files if item.kind == "source"]
         if "outputs" not in Path(path).parts},
        key=lambda path: (classify_path(path)[0] != "high", path.count("/"), len(path), path.casefold()),
    )
    documents: list[tuple[str, list[str]]] = []
    if model.root_path:
        for path in relevant.onboarding_docs[:ONBOARDING_DOCS_LIMIT]:
            safe_path = safe_join(Path(model.root_path), path)
            if safe_path is None:
                continue
            content = safe_read_bytes(safe_path, TECHNICAL_DOC_BYTES)
            if content is None:
                raise OSError(f"Could not read onboarding evidence from {path}")
            documents.append((path, content.decode("utf-8", errors="replace").splitlines()))
    topics = []
    for title, pattern in _TOPICS.get(archetype, _TOPICS[A.UNKNOWN]):
        matches = [path for path in paths if re.search(pattern, Path(path).name, re.IGNORECASE)][:3]
        for path, lines in documents:
            match = next((i for i, line in enumerate(lines, 1) if re.search(pattern, line, re.IGNORECASE)), None)
            if match:
                matches.append(f"{path}:{match}")
                break
        if matches:
            topics.append(TechnicalTopic(title, matches))
    return topics


def repository_purpose(model: RepositoryModel, fallback: str) -> str:
    """Prefer a project description over README badges or HTML fragments."""
    for source, text in _purpose_sources(model):
        if source.startswith("README"):
            introduction = re.split(r"(?m)^##\s+", text, maxsplit=1)[0]
            for line in introduction.splitlines():
                line = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", line).replace("**", "").strip()
                if (re.match(r"^[A-Z][\w -]+ is (?:a|an)\b", line)
                        and not re.match(r"^(?:It|This|That|There)\b", line)
                        and len(line) <= 400):
                    return line
        if source == "pyproject.toml":
            match = re.search(r'(?m)^\s*description\s*=\s*["\']([^"\']+)', text)
            if match:
                return match.group(1).strip()
        if source.endswith(".json"):
            import json
            try:
                description = json.loads(text).get("description")
            except json.JSONDecodeError:
                continue
            if isinstance(description, str) and description.strip():
                return description.strip()
    summary = model.readme_summary.strip()
    if summary and not any(marker in summary for marker in ("<", "![", "[![")):
        summary = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", summary)
        if len(summary) > 240:
            summary = re.split(r"(?<=[.!?])\s+", summary, maxsplit=1)[0]
        return summary
    return fallback or f"Explore {model.repository_name} using its repository evidence."


def _purpose_sources(model: RepositoryModel) -> list[tuple[str, str]]:
    sources = []
    if model.root_path:
        root = Path(model.root_path)
        for name in ("README.md", "README.rst", "README", "pyproject.toml", "package.json", "composer.json"):
            path = safe_join(root, name)
            if path is None or not path.is_file():
                continue
            content = safe_read_bytes(path, TECHNICAL_EVIDENCE_BYTES)
            if content is None:
                raise OSError(f"Could not read repository description from {path}")
            sources.append((name, content.decode("utf-8", errors="replace")))
    return sources


def local_import_paths(model: RepositoryModel, source_path: str, source_paths: set[str]) -> list[str]:
    """Return observed local import targets from one source file."""
    symbols = {symbol.id: symbol for symbol in model.symbols if symbol.path in source_paths}
    return sorted({
        symbols[relation.target_id].path
        for relation in model.relationships
        if relation.relationship_type == "IMPORTS"
        and relation.source_id in symbols and symbols[relation.source_id].path == source_path
        and relation.target_id in symbols and symbols[relation.target_id].path != source_path
    })


def technical_plan(
    archetype: A, topics: list[TechnicalTopic],
    public_api_entry_points: list[str] | None = None,
    *, model: RepositoryModel | None = None,
) -> list[dict[str, str]]:
    if archetype == A.AI_AGENT_PLATFORM:
        order = ["Core Concepts", "Execution Model", "Artifact System", "Capabilities", "Extension Points", "Skills"]
        topics = sorted(topics, key=lambda topic: order.index(topic.title) if topic.title in order else len(order))
    plan: list[dict[str, str]] = []
    seen_paths: set[str] = set()
    routes = []
    if model:
        relevant = relevant_model(model)
        source_paths = {
            item.path for item in relevant.files
            if item.kind == "source" and classify_path(item.path)[1] == "application"
            and not Path(item.path).name.startswith("test_")
            and not Path(item.path).name.endswith("_test.py")
        }
        symbols = {symbol.id: symbol for symbol in model.symbols if symbol.path in source_paths}
        routes = [
            relation for relation in model.relationships
            if relation.relationship_type == "HANDLES_ROUTE" and relation.direct_observation
            and relation.source_id in symbols
        ]
        if routes:
            readme = next((path for path in relevant.onboarding_docs
                           if Path(path).name.casefold() in {"readme", "readme.md", "readme.rst"}), None)
            if readme:
                plan.append({"title": "Repository purpose",
                             "detail": f"Read `{readme}` to understand the intended users and use cases."})
                seen_paths.add(readme)
            called = {edge.caller_id for edge in model.call_edges if edge.callee_id in symbols}
            route = sorted(routes, key=lambda item: (
                item.source_id not in called, symbols[item.source_id].path,
                symbols[item.source_id].start_line, item.source_id,
            ))[0]
            handler = symbols[route.source_id]
            metadata = route.framework_metadata
            methods = metadata.get("http_methods")
            method_text = ", ".join(str(item) for item in methods) if isinstance(methods, list) else ""
            route_path = metadata.get("route")
            declaration = " ".join(part for part in (method_text, str(route_path) if route_path else "") if part)
            plan.append({
                "title": "Trace a route handler",
                "detail": (
                    (f"Start with the declared route `{declaration}`. " if declaration else "")
                    + f"Read `{handler.qualified_name}` in `{handler.path}` and follow its request handling."
                ),
            })
            seen_paths.add(handler.path)
            paths = local_import_paths(model, handler.path, source_paths)[:3]
            if paths:
                plan.append({
                    "title": "Inspect local dependencies",
                    "detail": "Review the handler module's local imports in "
                    + ", ".join(f"`{path}`" for path in paths)
                    + "; confirm how they contribute to the request.",
                })
                seen_paths.update(paths)
    for topic in topics:
        if len(plan) >= 5:
            break
        if routes and topic.title == "Repository Structure":
            continue
        evidence = [
            path for path in topic.evidence
            if re.sub(r":\d+$", "", path) not in seen_paths
        ]
        if not evidence:
            continue
        seen_paths.update(re.sub(r":\d+$", "", path) for path in evidence)
        plan.append({
            "title": topic.title,
            "detail": "Start with " + ", ".join(f"`{path}`" for path in evidence)
            + ". Trace an example and confirm your understanding with a maintainer.",
        })
    if not plan:
        plan.append({"title": "Repository purpose",
                     "detail": "Review the available repository evidence and confirm its purpose with a maintainer."})
    missing_public_api = [
        path for path in (public_api_entry_points or [])
        if f"`{path}`" not in plan[0]["detail"]
    ]
    if missing_public_api:
        plan[0]["detail"] += (
            " Read " + ", ".join(f"`{path}`" for path in missing_public_api)
            + " to understand the package's public API and re-exports."
        )
    return plan


def technical_markdown(title: str, purpose: str, topics: list[TechnicalTopic], plan: list[dict[str, str]]) -> str:
    lines = [f"# {title}", "", purpose, "", "Findings are heuristic; confirm responsibilities and runtime behavior with maintainers.", ""]
    for topic in topics:
        lines += [f"## {topic.title}", "", "Starting points: " + ", ".join(f"`{path}`" for path in topic.evidence) + ".", ""]
    if plan:
        lines += ["## Learning sequence", ""]
        for index, step in enumerate(plan, 1):
            lines += [f"## Step {index}: {step['title']}", "", step["detail"], ""]
    return "\n".join(lines)
