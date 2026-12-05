"""Reject imports of private names between runtime source modules."""

from __future__ import annotations

import ast
from pathlib import Path


def main() -> int:
    project_root = Path(__file__).resolve().parents[1]
    source_roots = tuple(
        project_root / name for name in ("analyzers", "artifacts", "models", "skills")
    )
    violations = []
    for source_root in source_roots:
        for path in sorted(source_root.rglob("*.py")):
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except (OSError, SyntaxError, UnicodeError) as exc:
                print(f"{path}: unable to inspect imports: {exc}")
                return 1
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                private_names = [
                    alias.name for alias in node.names if alias.name.startswith("_")
                ]
                if private_names:
                    names = ", ".join(private_names)
                    violations.append(
                        f"{path.relative_to(project_root)}:{node.lineno}: "
                        f"private import from {node.module or '.'}: {names}"
                    )
    if violations:
        print("\n".join(violations))
        return 1
    print("No private cross-module imports in runtime source modules.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
