"""Scan dependencies."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from analyzers.detector_registry import DetectorRegistry
from analyzers.scan_io import read_json_cached, read_text_cached
from models.models import Dependency


def _dependency(
    name: str, version: object, source: str, scope: str
) -> Dependency | None:
    normalized_name = name.strip()
    if not normalized_name:
        return None
    normalized_version = str(version).strip() if version is not None else ""
    return Dependency(
        name=normalized_name,
        version=normalized_version or None,
        source=source,
        scope=scope,
    )


def _parse_requirement(line: str, source: str, scope: str) -> Dependency | None:
    line = line.split("#", 1)[0].strip()
    if not line or line.startswith(("-", "http:", "https:")):
        return None
    match = re.match(r"([A-Za-z0-9][A-Za-z0-9_.-]*)(?:\[[^]]+\])?\s*(.*)", line)
    if not match:
        return None
    version = match.group(2).strip() or None
    return _dependency(match.group(1), version, source, scope)


def _toml_section(text: str, section: str) -> str:
    match = re.search(rf"(?ms)^\[{re.escape(section)}\]\s*(.*?)(?=^\[|\Z)", text)
    return match.group(1) if match else ""


@dataclass(frozen=True)
class DependencyScanContext:
    root: Path
    files_by_name: dict[str, list[Path]]


def _source(context: DependencyScanContext, path: Path) -> str:
    return path.relative_to(context.root).as_posix()


DEPENDENCY_DETECTORS: DetectorRegistry[DependencyScanContext, Dependency] = (
    DetectorRegistry()
)


@DEPENDENCY_DETECTORS.register
def _collect_npm_dependencies(context: DependencyScanContext) -> list[Dependency]:
    found = []
    for path in context.files_by_name.get("package.json", []):
        manifest = read_json_cached(path)
        for section, scope in (
            ("dependencies", "runtime"),
            ("devDependencies", "development"),
            ("peerDependencies", "peer"),
            ("optionalDependencies", "optional"),
        ):
            declarations = manifest.get(section, {})
            if isinstance(declarations, dict):
                for name, version in declarations.items():
                    dependency = _dependency(
                        name, version, _source(context, path), scope
                    )
                    if dependency:
                        found.append(dependency)
    return found


@DEPENDENCY_DETECTORS.register
def _collect_python_dependencies(context: DependencyScanContext) -> list[Dependency]:
    found = []
    for path in context.files_by_name.get("pyproject.toml", []):
        text = read_text_cached(path)
        build_system = _toml_section(text, "build-system")
        for block in re.findall(r"(?ms)^\s*requires\s*=\s*\[(.*?)\]", build_system):
            for declaration in re.findall(r"""['"]([^'"]+)['"]""", block):
                dependency = _parse_requirement(
                    declaration, _source(context, path), "build"
                )
                if dependency:
                    found.append(dependency)

        project = _toml_section(text, "project")
        for block in re.findall(r"(?ms)^\s*dependencies\s*=\s*\[(.*?)\]", project):
            for declaration in re.findall(r"""['"]([^'"]+)['"]""", block):
                dependency = _parse_requirement(
                    declaration, _source(context, path), "runtime"
                )
                if dependency:
                    found.append(dependency)

        optional = _toml_section(text, "project.optional-dependencies")
        for match in re.finditer(
            r"""(?ms)^\s*([A-Za-z0-9_-]+)\s*=\s*\[(.*?)\]""", optional
        ):
            scope = f"optional:{match.group(1)}"
            for declaration in re.findall(r"""['"]([^'"]+)['"]""", match.group(2)):
                dependency = _parse_requirement(
                    declaration, _source(context, path), scope
                )
                if dependency:
                    found.append(dependency)

        for section, scope in (
            ("tool.poetry.dependencies", "runtime"),
            ("tool.poetry.dev-dependencies", "development"),
        ):
            section_text = _toml_section(text, section)
            for line in section_text.splitlines():
                poetry_match = re.match(r"\s*([A-Za-z0-9_.-]+)\s*=\s*(.+)", line)
                if poetry_match and poetry_match.group(1).lower() != "python":
                    version_match = re.search(
                        r"""['"]([^'"]+)['"]""", poetry_match.group(2)
                    )
                    dependency = _dependency(
                        poetry_match.group(1),
                        version_match.group(1)
                        if version_match
                        else poetry_match.group(2),
                        _source(context, path),
                        scope,
                    )
                    if dependency:
                        found.append(dependency)

    for filename in ("requirements.txt", "requirements-dev.txt"):
        for path in context.files_by_name.get(filename, []):
            scope = "development" if filename == "requirements-dev.txt" else "runtime"
            for line in read_text_cached(path).splitlines():
                dependency = _parse_requirement(line, _source(context, path), scope)
                if dependency:
                    found.append(dependency)
    return found


@DEPENDENCY_DETECTORS.register
def _collect_composer_dependencies(context: DependencyScanContext) -> list[Dependency]:
    found = []
    for path in context.files_by_name.get("composer.json", []):
        manifest = read_json_cached(path)
        for section, scope in (("require", "runtime"), ("require-dev", "development")):
            declarations = manifest.get(section, {})
            if isinstance(declarations, dict):
                for name, version in declarations.items():
                    dependency = _dependency(
                        name, version, _source(context, path), scope
                    )
                    if dependency:
                        found.append(dependency)
    return found


@DEPENDENCY_DETECTORS.register
def _collect_maven_dependencies(context: DependencyScanContext) -> list[Dependency]:
    found = []
    for path in context.files_by_name.get("pom.xml", []):
        try:
            document = ET.fromstring(read_text_cached(path))
        except ET.ParseError:
            continue
        for item in document.iter():
            if item.tag.rsplit("}", 1)[-1] != "dependency":
                continue
            values = {
                child.tag.rsplit("}", 1)[-1]: child.text for child in item if child.text
            }
            if values.get("artifactId"):
                name = ":".join(
                    part
                    for part in (values.get("groupId"), values["artifactId"])
                    if part
                )
                scope = "development" if values.get("scope") == "test" else "runtime"
                dependency = _dependency(
                    name, values.get("version"), _source(context, path), scope
                )
                if dependency:
                    found.append(dependency)
    return found


@DEPENDENCY_DETECTORS.register
def _collect_gradle_dependencies(context: DependencyScanContext) -> list[Dependency]:
    found = []
    for filename in ("build.gradle", "build.gradle.kts"):
        for path in context.files_by_name.get(filename, []):
            for match in re.finditer(
                r"""(?m)^\s*(implementation|api|compileOnly|runtimeOnly|"""
                r"""testImplementation|testRuntimeOnly)\s*\(?\s*['"]"""
                r"""([^:'"]+):([^:'"]+):([^'"]+)['"]""",
                read_text_cached(path),
            ):
                scope = (
                    "development" if match.group(1).startswith("test") else "runtime"
                )
                dependency = _dependency(
                    f"{match.group(2)}:{match.group(3)}",
                    match.group(4),
                    _source(context, path),
                    scope,
                )
                if dependency:
                    found.append(dependency)
    return found


@DEPENDENCY_DETECTORS.register
def _collect_cargo_dependencies(context: DependencyScanContext) -> list[Dependency]:
    found = []
    for path in context.files_by_name.get("Cargo.toml", []):
        current_scope = "runtime"
        for line in read_text_cached(path).splitlines():
            section_match = re.match(r"\s*\[([^]]+)\]", line)
            if section_match:
                current_scope = (
                    "development"
                    if "dev-dependencies" in section_match.group(1)
                    else "build"
                    if "build-dependencies" in section_match.group(1)
                    else "runtime"
                    if section_match.group(1) == "dependencies"
                    else ""
                )
                continue
            if not current_scope:
                continue
            declaration = re.match(r"\s*([A-Za-z0-9_-]+)\s*=\s*(.+)", line)
            if declaration:
                version = re.search(
                    r"""version\s*=\s*['"]([^'"]+)['"]""", declaration.group(2)
                )
                if not version:
                    version = re.match(r"""['"]([^'"]+)['"]""", declaration.group(2))
                dependency = _dependency(
                    declaration.group(1),
                    version.group(1) if version else None,
                    _source(context, path),
                    current_scope,
                )
                if dependency:
                    found.append(dependency)
    return found


@DEPENDENCY_DETECTORS.register
def _collect_go_dependencies(context: DependencyScanContext) -> list[Dependency]:
    found = []
    for path in context.files_by_name.get("go.mod", []):
        in_require_block = False
        for line in read_text_cached(path).splitlines():
            stripped = line.strip()
            if stripped.startswith("require ("):
                in_require_block = True
                continue
            if in_require_block and stripped == ")":
                in_require_block = False
                continue
            if stripped.startswith("require "):
                stripped = stripped.removeprefix("require ").strip()
            elif not in_require_block:
                continue
            go_match = re.match(r"(\S+)\s+(\S+)", stripped)
            if go_match:
                dependency = _dependency(
                    go_match.group(1),
                    go_match.group(2),
                    _source(context, path),
                    "runtime",
                )
                if dependency:
                    found.append(dependency)
    return found


def collect_dependencies(
    root: Path, files_by_name: dict[str, list[Path]]
) -> list[Dependency]:
    """Extract declared dependencies from registered static detectors."""
    context = DependencyScanContext(root, files_by_name)
    found = DEPENDENCY_DETECTORS.detect(context)
    unique: dict[tuple[str, str, str, str], Dependency] = {}
    for dependency in found:
        unique[
            (
                dependency.name,
                dependency.version or "",
                dependency.source,
                dependency.scope,
            )
        ] = dependency
    return list(unique.values())


LOCKED_DEPENDENCY_DETECTORS: DetectorRegistry[DependencyScanContext, Dependency] = (
    DetectorRegistry()
)


@LOCKED_DEPENDENCY_DETECTORS.register
def _collect_composer_lock_dependencies(
    context: DependencyScanContext,
) -> list[Dependency]:
    locked = []
    for path in context.files_by_name.get("composer.lock", []):
        source = _source(context, path)
        lock = read_json_cached(path)
        for section in ("packages", "packages-dev"):
            packages = lock.get(section, [])
            if not isinstance(packages, list):
                continue
            for package in packages:
                if isinstance(package, dict) and isinstance(package.get("name"), str):
                    dependency = _dependency(
                        package["name"], package.get("version"), source, "locked"
                    )
                    if dependency:
                        locked.append(dependency)
    return locked


@LOCKED_DEPENDENCY_DETECTORS.register
def _collect_npm_lock_dependencies(
    context: DependencyScanContext,
) -> list[Dependency]:
    locked = []
    for path in context.files_by_name.get("package-lock.json", []):
        source = _source(context, path)
        lock = read_json_cached(path)
        packages = lock.get("packages", {})
        if isinstance(packages, dict) and packages:
            for location, package in packages.items():
                if "node_modules/" not in location or not isinstance(package, dict):
                    continue
                name = location.rsplit("node_modules/", 1)[-1]
                if name:
                    dependency = _dependency(
                        name, package.get("version"), source, "locked"
                    )
                    if dependency:
                        locked.append(dependency)
        elif isinstance(lock.get("dependencies"), dict):
            for name, package in lock["dependencies"].items():
                if isinstance(package, dict):
                    dependency = _dependency(
                        name, package.get("version"), source, "locked"
                    )
                    if dependency:
                        locked.append(dependency)
    return locked


def collect_locked_dependencies(
    root: Path, files_by_name: dict[str, list[Path]]
) -> list[Dependency]:
    context = DependencyScanContext(root, files_by_name)
    locked = {
        (item.source, item.name): item
        for item in LOCKED_DEPENDENCY_DETECTORS.detect(context)
    }
    return list(locked.values())
