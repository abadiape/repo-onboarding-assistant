"""Repository scan."""
# Explicit aliases preserve the original import paths.
# ruff: noqa: PLC0414
from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

from analyzers.analyzers import DEFAULT_ANALYZERS, Analyzer, enrich_repository_model
from analyzers.api_inventory import collect_api_inventory
from analyzers.ast import collect_symbols
from analyzers.scan_dependencies import (
    collect_dependencies,
    collect_locked_dependencies,
)
from analyzers.constants import MAX_FILES, MAX_TOTAL_BYTES
from analyzers.scan_files import EXTENSION_TO_LANGUAGE as EXTENSION_TO_LANGUAGE
from analyzers.scan_files import IGNORED_DIRS as IGNORED_DIRS
from analyzers.scan_files import (
    collect_directories,
    collect_repository_files,
    iter_project_files,
)
from analyzers.scan_io import (
    DEFAULT_CACHE_BYTES,
    ScanContext,
    active_scan_context,
    read_json_cached,
)
from analyzers.scan_onboarding import CI_CD_PATTERNS as CI_CD_PATTERNS
from analyzers.scan_onboarding import IMPORTANT_FILENAMES as IMPORTANT_FILENAMES
from analyzers.scan_onboarding import SETUP_GUIDE_FILENAMES as SETUP_GUIDE_FILENAMES
from analyzers.scan_onboarding import (
    collect_ci_cd_files,
    collect_ci_commands,
    collect_entry_points,
    collect_important_files,
    collect_onboarding_docs,
    detect_patterns,
    extract_documented_setup_commands,
    extract_readme_summary,
)
from analyzers.scan_tooling import (
    build_instructions as make_build_instructions,
    detect_build_tools,
    detect_languages,
    detect_package_managers,
    detect_test_frameworks,
    test_instructions as make_test_instructions,
)
from models.models import RepositoryModel


logger = logging.getLogger(__name__)


def scan_repository(
    repo_path: str | Path,
    analyzers: Sequence[Analyzer] = DEFAULT_ANALYZERS,
    *,
    max_cache_bytes: int = DEFAULT_CACHE_BYTES,
) -> RepositoryModel:
    """Scan a repository directory and return its normalized model.

    Raises:
        FileNotFoundError: if repo_path does not exist.
        NotADirectoryError: if repo_path is not a directory.
    """
    root = Path(repo_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Repository path does not exist: {repo_path}")
    if not root.is_dir():
        raise NotADirectoryError(f"Repository path is not a directory: {repo_path}")

    if max_cache_bytes < 0:
        raise ValueError("max_cache_bytes must be non-negative")
    context = ScanContext(root=root, max_cache_bytes=max_cache_bytes)
    with active_scan_context(context):
        return _scan_with_context(context, analyzers)


def _scan_with_context(
    context: ScanContext, analyzers: Sequence[Analyzer]
) -> RepositoryModel:
    root = context.root
    files_by_name = context.files_by_name
    skipped_symlinks: list[Path] = []
    file_count = 0
    total_bytes = 0
    budget_exceeded = False
    for file_path in iter_project_files(root, skipped_symlinks):
        try:
            file_size = file_path.stat().st_size
        except OSError:
            continue
        if file_count >= MAX_FILES or total_bytes + file_size > MAX_TOTAL_BYTES:
            budget_exceeded = True
            logger.debug("Scan budget reached at %d files, %d bytes", file_count, total_bytes)
            break
        files_by_name.setdefault(file_path.name, []).append(file_path)
        file_count += 1
        total_bytes += file_size

    package_json: dict = {}
    if "package.json" in files_by_name:
        package_json = read_json_cached(files_by_name["package.json"][0])

    languages = detect_languages(root, files_by_name)
    onboarding_docs, setup_guides = collect_onboarding_docs(root, files_by_name)
    documented_setup_commands = extract_documented_setup_commands(
        root, onboarding_docs
    )

    directories = collect_directories(root)
    top_level_directories = [
        path for path in directories if len(Path(path).parts) == 1
    ]

    ci_cd_files = collect_ci_cd_files(root, files_by_name)
    build_instructions = make_build_instructions(root, files_by_name, package_json)
    test_instructions = make_test_instructions(package_json, files_by_name)
    readme_summary = extract_readme_summary(root, files_by_name)
    spec_files = [
        path
        for paths in files_by_name.values()
        for path in paths
        if path.suffix.casefold() in {".json", ".yaml", ".yml"}
    ]
    spec_files.extend(
        path
        for path in skipped_symlinks
        if path.suffix.casefold() in {".json", ".yaml", ".yml"}
    )
    api_inventory = collect_api_inventory(
        root,
        files_by_name.get("webapi.xml", []),
        spec_files=spec_files,
    )
    if budget_exceeded:
        api_inventory["warnings"].append(
            "Repository scan stopped after exceeding its file or byte budget "
            f"({MAX_FILES} files, {MAX_TOTAL_BYTES} bytes)."
        )

    model = RepositoryModel(
        repository_name=root.name,
        metadata={
            "name": root.name,
            "root_path": str(root),
            "readme_summary": readme_summary,
        },
        root_path=str(root),
        readme_summary=readme_summary,
        languages=languages,
        dependencies=collect_dependencies(root, files_by_name),
        locked_dependencies=collect_locked_dependencies(root, files_by_name),
        directories=directories,
        files=collect_repository_files(root, files_by_name, ci_cd_files),
        detected_patterns=detect_patterns(files_by_name, ci_cd_files),
        package_managers=detect_package_managers(files_by_name),
        build_tools=detect_build_tools(files_by_name),
        test_frameworks=detect_test_frameworks(root, files_by_name, package_json),
        important_files=collect_important_files(root, files_by_name),
        onboarding_docs=onboarding_docs,
        setup_guides=setup_guides,
        documented_setup_commands=documented_setup_commands,
        ci_cd_files=ci_cd_files,
        ci_commands=collect_ci_commands(root, ci_cd_files),
        top_level_directories=top_level_directories,
        entry_points=collect_entry_points(root, files_by_name),
        build_instructions=build_instructions,
        test_instructions=test_instructions,
        api_inventory=api_inventory,
    )
    model.symbols, model.relationships = collect_symbols(
        root, model.files, framework_resolution=model.framework_resolution,
        framework_dependencies={
            dependency.name.casefold().replace("_", "-")
            for dependency in (*model.dependencies, *model.locked_dependencies)
        },
        call_edges=model.call_edges,
    )
    return enrich_repository_model(model, analyzers)
