"""Shared scan limits and ignore lists."""
from __future__ import annotations

IGNORED_DIRS = {
    ".git", ".hg", ".svn",
    "__pycache__", ".pytest_cache", ".venv", "venv", ".env",
    ".ruff_cache", ".mypy_cache", ".cache", ".tox", ".nox",
    ".next", "dist", "build", "target",
    ".idea", ".vscode",
}

IGNORED_AREAS = {
    "test", "tests", "docs", "examples", "example", "build", "dist",
    "vendor", "node_modules", "outputs", "templates", ".github",
}

CONFIG_FILES = {
    "package.json", "pyproject.toml", "requirements.txt", "requirements-dev.txt",
    "composer.json", "pom.xml", "build.gradle", "build.gradle.kts", "cargo.toml",
    "go.mod", "dockerfile", "docker-compose.yml", "docker-compose.yaml",
    "compose.yml", "compose.yaml",
}

MAX_FILES = 20_000
MAX_TOTAL_BYTES = 500_000_000
MAX_TEXT_BYTES = 12_000
MAX_SPEC_BYTES = 10_000_000

# Text and evidence read limits.
READ_TEXT_LIMIT = 200_000
README_SUMMARY_READ_LIMIT = 20_000
README_SUMMARY_CHARS = 500
TECHNICAL_DOC_BYTES = 12_000
TECHNICAL_EVIDENCE_BYTES = 16_000
EVIDENCE_FILE_BYTES = 32_000
EVIDENCE_TOTAL_CHARS = 200_000
SOURCE_SCAN_TOTAL_BYTES = 400_000
SOURCE_SCAN_FILE_BYTES = 24_000
SOURCE_SCAN_MAX_CANDIDATES = 120
EVIDENCE_MAX_FILES = 80
ARCHETYPE_READ_CHARS = 16_000
ARCHETYPE_EXCERPT_CHARS = 120

# Result-list caps.
TOP_K = 5
TOP_K_SMALL = 3
TOP_K_MEDIUM = 10
TOP_K_WIDE = 12
TOP_K_LARGE = 20
SIGNIFICANCE_HIGH_THRESHOLD = 0.55
SIGNIFICANCE_MEDIUM_THRESHOLD = 0.20
ONBOARDING_DOCS_LIMIT = 12
IMPORTANT_FILES_LIMIT = 30
ENTRY_POINTS_LIMIT = 15
MAX_WARNINGS = 20
DIAGRAM_MAX_GROUPS = 13
TOKEN_PREFIX_CHARS = 5
HEADER_SCAN_LINES = 5
