"""Scan tooling."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from analyzers.detector_registry import DetectorRegistry
from analyzers.scan_files import EXTENSION_TO_LANGUAGE, iter_project_files
from analyzers.scan_io import read_json_cached, read_text_cached


@dataclass(frozen=True)
class ToolingContext:
    root: Path
    files_by_name: dict[str, list[Path]]
    package_json: dict[str, Any]


LANGUAGE_DETECTORS: DetectorRegistry[ToolingContext, str] = DetectorRegistry()


@LANGUAGE_DETECTORS.register
def _detect_python_language(context: ToolingContext) -> list[str]:
    names = context.files_by_name
    return (
        ["Python"]
        if any(
            name in names
            for name in ("pyproject.toml", "requirements.txt", "setup.py", "Pipfile")
        )
        else []
    )


@LANGUAGE_DETECTORS.register
def _detect_javascript_languages(context: ToolingContext) -> list[str]:
    languages = []
    if "package.json" in context.files_by_name:
        languages.append("JavaScript")
    if "tsconfig.json" in context.files_by_name:
        languages.append("TypeScript")
    return languages


@LANGUAGE_DETECTORS.register
def _detect_php_language(context: ToolingContext) -> list[str]:
    return ["PHP"] if "composer.json" in context.files_by_name else []


@LANGUAGE_DETECTORS.register
def _detect_java_language(context: ToolingContext) -> list[str]:
    names = context.files_by_name
    return (
        ["Java"]
        if any(
            name in names for name in ("pom.xml", "build.gradle", "build.gradle.kts")
        )
        else []
    )


@LANGUAGE_DETECTORS.register
def _detect_dotnet_language(context: ToolingContext) -> list[str]:
    if any(name.endswith((".csproj", ".sln")) for name in context.files_by_name):
        return ["C#"]
    return []


@LANGUAGE_DETECTORS.register
def _detect_go_language(context: ToolingContext) -> list[str]:
    return ["Go"] if "go.mod" in context.files_by_name else []


@LANGUAGE_DETECTORS.register
def _detect_rust_language(context: ToolingContext) -> list[str]:
    return ["Rust"] if "Cargo.toml" in context.files_by_name else []


@LANGUAGE_DETECTORS.register
def _detect_ruby_language(context: ToolingContext) -> list[str]:
    return ["Ruby"] if "Gemfile" in context.files_by_name else []


def detect_languages(root: Path, files_by_name: dict[str, list[Path]]) -> list[str]:
    context = ToolingContext(root, files_by_name, {})
    languages = LANGUAGE_DETECTORS.detect(context)

    ext_counts: dict[str, int] = {}
    for file_path in iter_project_files(root):
        lang = EXTENSION_TO_LANGUAGE.get(file_path.suffix.lower())
        if lang:
            ext_counts[lang] = ext_counts.get(lang, 0) + 1

    for lang, count in sorted(ext_counts.items(), key=lambda kv: kv[1], reverse=True):
        if count >= 3 and lang not in languages:
            languages.append(lang)
        if len(languages) >= 6:
            break

    priority = {
        name: index
        for index, name in enumerate(
            (
                "Python",
                "JavaScript",
                "TypeScript",
                "PHP",
                "Java",
                "C#",
                "Go",
                "Rust",
                "Ruby",
            )
        )
    }
    return sorted(
        languages, key=lambda language: (priority.get(language, 99), language)
    )


PACKAGE_MANAGER_DETECTORS: DetectorRegistry[ToolingContext, str] = DetectorRegistry()


@PACKAGE_MANAGER_DETECTORS.register
def _detect_python_package_managers(context: ToolingContext) -> list[str]:
    names = context.files_by_name
    managers = []
    if "pyproject.toml" in names:
        text = read_text_cached(names["pyproject.toml"][0]).lower()
        managers.append(
            "Poetry"
            if "[tool.poetry]" in text or "poetry" in text
            else "pip (pyproject.toml)"
        )
    if "requirements.txt" in names and not any(
        manager.startswith("pip") for manager in managers
    ):
        managers.append("pip")
    if "Pipfile" in names:
        managers.append("Pipenv")
    return managers


@PACKAGE_MANAGER_DETECTORS.register
def _detect_javascript_package_managers(context: ToolingContext) -> list[str]:
    names = context.files_by_name
    return [
        manager
        for marker, manager in (
            ("package.json", "npm"),
            ("yarn.lock", "yarn"),
            ("pnpm-lock.yaml", "pnpm"),
        )
        if marker in names
    ]


@PACKAGE_MANAGER_DETECTORS.register
def _detect_php_package_manager(context: ToolingContext) -> list[str]:
    return ["Composer"] if "composer.json" in context.files_by_name else []


@PACKAGE_MANAGER_DETECTORS.register
def _detect_java_package_managers(context: ToolingContext) -> list[str]:
    names = context.files_by_name
    managers = []
    if "pom.xml" in names:
        managers.append("Maven")
    if "build.gradle" in names or "build.gradle.kts" in names:
        managers.append("Gradle")
    return managers


@PACKAGE_MANAGER_DETECTORS.register
def _detect_dotnet_package_manager(context: ToolingContext) -> list[str]:
    if any(name.endswith(".csproj") for name in context.files_by_name):
        return ["NuGet/dotnet"]
    return []


@PACKAGE_MANAGER_DETECTORS.register
def _detect_go_package_manager(context: ToolingContext) -> list[str]:
    return ["Go modules"] if "go.mod" in context.files_by_name else []


@PACKAGE_MANAGER_DETECTORS.register
def _detect_rust_package_manager(context: ToolingContext) -> list[str]:
    return ["Cargo"] if "Cargo.toml" in context.files_by_name else []


@PACKAGE_MANAGER_DETECTORS.register
def _detect_ruby_package_manager(context: ToolingContext) -> list[str]:
    return ["Bundler"] if "Gemfile" in context.files_by_name else []


def detect_package_managers(files_by_name: dict[str, list[Path]]) -> list[str]:
    context = ToolingContext(Path(), files_by_name, {})
    return PACKAGE_MANAGER_DETECTORS.detect(context)


BUILD_TOOL_DETECTORS: DetectorRegistry[ToolingContext, str] = DetectorRegistry()


@BUILD_TOOL_DETECTORS.register
def _detect_python_build_tools(context: ToolingContext) -> list[str]:
    names = context.files_by_name
    tools = []
    if "pyproject.toml" in names:
        text = read_text_cached(names["pyproject.toml"][0]).lower()
        backends = (
            ("poetry.core.masonry.api", "Poetry"),
            ("hatchling.build", "Hatch"),
            ("setuptools.build_meta", "setuptools"),
            ("flit_core.buildapi", "Flit"),
            ("pdm.backend", "PDM"),
        )
        tools.append(
            next(
                (
                    f"Python build ({label})"
                    for backend, label in backends
                    if backend in text
                ),
                "Python build (pyproject.toml)",
            )
        )
    elif "setup.py" in names:
        tools.append("Python build (setuptools)")
    if "requirements.txt" in names:
        tools.append("pip")
    return tools


@BUILD_TOOL_DETECTORS.register
def _detect_javascript_build_tools(context: ToolingContext) -> list[str]:
    names = context.files_by_name
    tools = []
    if "package.json" in names:
        scripts = context.package_json.get("scripts", {})
        if isinstance(scripts, dict) and "build" in scripts:
            tools.append(f"npm run build (`{scripts['build']}`)")
        else:
            tools.append("npm scripts")
    if "tsconfig.json" in names:
        tools.append("tsc (TypeScript compiler)")
    return tools


@BUILD_TOOL_DETECTORS.register
def _detect_make_build_tool(context: ToolingContext) -> list[str]:
    return ["Make"] if "Makefile" in context.files_by_name else []


@BUILD_TOOL_DETECTORS.register
def _detect_java_build_tools(context: ToolingContext) -> list[str]:
    names = context.files_by_name
    tools = []
    if "pom.xml" in names:
        tools.append("Maven")
    if "build.gradle" in names or "build.gradle.kts" in names:
        tools.append("Gradle")
    return tools


@BUILD_TOOL_DETECTORS.register
def _detect_dotnet_build_tool(context: ToolingContext) -> list[str]:
    if any(name.endswith((".csproj", ".sln")) for name in context.files_by_name):
        return ["dotnet build"]
    return []


@BUILD_TOOL_DETECTORS.register
def _detect_go_build_tool(context: ToolingContext) -> list[str]:
    return ["go build"] if "go.mod" in context.files_by_name else []


@BUILD_TOOL_DETECTORS.register
def _detect_rust_build_tool(context: ToolingContext) -> list[str]:
    return ["cargo build"] if "Cargo.toml" in context.files_by_name else []


@BUILD_TOOL_DETECTORS.register
def _detect_php_build_tool(context: ToolingContext) -> list[str]:
    return ["artisan (Laravel)"] if "artisan" in context.files_by_name else []


def detect_build_tools(files_by_name: dict[str, list[Path]]) -> list[str]:
    package_json = (
        read_json_cached(files_by_name["package.json"][0])
        if "package.json" in files_by_name
        else {}
    )
    context = ToolingContext(Path(), files_by_name, package_json)
    return BUILD_TOOL_DETECTORS.detect(context)


TEST_FRAMEWORK_DETECTORS: DetectorRegistry[ToolingContext, str] = DetectorRegistry()


@TEST_FRAMEWORK_DETECTORS.register
def _detect_python_test_frameworks(context: ToolingContext) -> list[str]:
    names = context.files_by_name
    text = ""
    for name in (
        "pyproject.toml",
        "requirements.txt",
        "requirements-dev.txt",
        "setup.cfg",
    ):
        for path in names.get(name, []):
            text += read_text_cached(path).lower() + "\n"
    frameworks = ["pytest"] if "pytest" in text else []
    has_tests = any(
        name.startswith("test_") and name.endswith(".py") or name.endswith("_test.py")
        for name in names
    ) or "tests" in {path.name for path in context.root.iterdir() if path.is_dir()}
    if has_tests and "pytest" not in frameworks:
        frameworks.append("pytest/unittest (test files found)")
    return frameworks


@TEST_FRAMEWORK_DETECTORS.register
def _detect_javascript_test_frameworks(context: ToolingContext) -> list[str]:
    dependencies: dict[str, Any] = {}
    for section in ("dependencies", "devDependencies"):
        section_dependencies = context.package_json.get(section, {})
        if isinstance(section_dependencies, dict):
            dependencies.update(section_dependencies)
    return [
        label
        for name, label in (
            ("jest", "Jest"),
            ("vitest", "Vitest"),
            ("mocha", "Mocha"),
            ("playwright", "Playwright"),
            ("cypress", "Cypress"),
        )
        if name in dependencies
    ]


@TEST_FRAMEWORK_DETECTORS.register
def _detect_php_test_frameworks(context: ToolingContext) -> list[str]:
    names = context.files_by_name
    frameworks = []
    if "composer.json" in names:
        if "phpunit" in read_text_cached(names["composer.json"][0]).lower():
            frameworks.append("PHPUnit")
    if (
        "phpunit.xml" in names or "phpunit.xml.dist" in names
    ) and "PHPUnit" not in frameworks:
        frameworks.append("PHPUnit")
    return frameworks


@TEST_FRAMEWORK_DETECTORS.register
def _detect_java_test_frameworks(context: ToolingContext) -> list[str]:
    names = context.files_by_name
    for name in ("pom.xml", "build.gradle", "build.gradle.kts"):
        for path in names.get(name, []):
            if "junit" in read_text_cached(path).lower():
                return ["JUnit"]
    return []


@TEST_FRAMEWORK_DETECTORS.register
def _detect_go_test_framework(context: ToolingContext) -> list[str]:
    return ["go test"] if "go.mod" in context.files_by_name else []


@TEST_FRAMEWORK_DETECTORS.register
def _detect_rust_test_framework(context: ToolingContext) -> list[str]:
    return ["cargo test"] if "Cargo.toml" in context.files_by_name else []


@TEST_FRAMEWORK_DETECTORS.register
def _detect_ruby_test_framework(context: ToolingContext) -> list[str]:
    names = context.files_by_name
    if "Gemfile" in names and "rspec" in read_text_cached(names["Gemfile"][0]).lower():
        return ["RSpec"]
    return []


def detect_test_frameworks(
    root: Path, files_by_name: dict[str, list[Path]], package_json: dict
) -> list[str]:
    context = ToolingContext(root, files_by_name, package_json)
    return TEST_FRAMEWORK_DETECTORS.detect(context)


def build_instructions(
    root: Path, files_by_name: dict[str, list[Path]], package_json: dict
) -> list[str]:
    instructions: list[str] = []
    if "requirements.txt" in files_by_name:
        instructions.append("pip install -r requirements.txt")
    if "pyproject.toml" in files_by_name:
        pyproject_text = read_text_cached(files_by_name["pyproject.toml"][0]).lower()
        if "[tool.poetry]" in pyproject_text:
            instructions.append("poetry install")
        else:
            instructions.append("python -m pip install -e .")
    if "package.json" in files_by_name:
        instructions.append("npm install  (or yarn/pnpm if a lockfile is present)")
        scripts = package_json.get("scripts", {})
        if isinstance(scripts, dict) and "build" in scripts:
            instructions.append("npm run build")
    if "composer.json" in files_by_name:
        instructions.append("composer install")
    if "pom.xml" in files_by_name:
        instructions.append("mvn package")
    if "build.gradle" in files_by_name or "build.gradle.kts" in files_by_name:
        instructions.append("./gradlew build")
    if any(n.endswith((".sln", ".csproj")) for n in files_by_name):
        instructions.append("dotnet build")
    if "go.mod" in files_by_name:
        instructions.append("go build ./...")
    if "Cargo.toml" in files_by_name:
        instructions.append("cargo build")
    if "Gemfile" in files_by_name:
        instructions.append("bundle install")
    if (root / "Makefile").is_file():
        instructions.append("make  (see Makefile targets)")
    if (root / "Dockerfile").is_file():
        instructions.append("docker build -t <name> .")
    return instructions


def test_instructions(
    package_json: dict, files_by_name: dict[str, list[Path]]
) -> list[str]:
    instructions: list[str] = []
    scripts = package_json.get("scripts", {})
    if isinstance(scripts, dict) and "test" in scripts:
        instructions.append(f"npm test  (`{scripts['test']}`)")
    if any(
        n in files_by_name for n in ("pytest.ini", "pyproject.toml", "setup.cfg")
    ) or any(n.startswith("test_") for n in files_by_name):
        instructions.append("pytest")
    if "phpunit.xml" in files_by_name or "phpunit.xml.dist" in files_by_name:
        instructions.append("vendor/bin/phpunit")
    if "pom.xml" in files_by_name:
        instructions.append("mvn test")
    if "build.gradle" in files_by_name or "build.gradle.kts" in files_by_name:
        instructions.append("./gradlew test")
    if any(n.endswith(".csproj") for n in files_by_name):
        instructions.append("dotnet test")
    if "go.mod" in files_by_name:
        instructions.append("go test ./...")
    if "Cargo.toml" in files_by_name:
        instructions.append("cargo test")
    return instructions
